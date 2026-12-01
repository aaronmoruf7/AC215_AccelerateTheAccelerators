"""Reproducible fetch → normalize → chunk → embed → index pipeline."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import urllib.request
from html import unescape
from pathlib import Path

from .paths import data_root, database_location, source_inventory_path
from .retrieval import RetrievalService, digest, utc_now


def extract_html(payload: bytes, source: dict) -> list[dict]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(payload, "html.parser")
    if source.get("extractor") == "yc_embedded_json":
        node = soup.find(attrs={"data-page": True})
        if node is None:
            raise ValueError("YC05 adapter: expected data-page JSON attribute is absent")
        try:
            try:
                page = json.loads(node["data-page"])
            except ValueError:
                page = json.loads(unescape(node["data-page"]))
            body = page["props"]["htmlContent"]
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError("YC05 adapter: data-page props.htmlContent schema changed") from exc
        if not isinstance(body, str):
            raise ValueError("YC05 adapter: htmlContent is not text")
        soup = BeautifulSoup(body, "html.parser")
    for element in soup.select(
        "script, style, nav, footer, header, aside, button, form, noscript, svg"
    ):
        element.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    sections = []
    heading = source["title"]
    paragraphs: list[str] = []
    seen_paragraphs: set[str] = set()

    def flush():
        if paragraphs:
            sections.append({"section": heading, "text": "\n\n".join(paragraphs)})
            paragraphs.clear()

    for element in main.find_all(["h1", "h2", "h3", "h4", "p", "li", "pre", "table"]):
        if element.find_parent(["p", "li", "pre", "table"]):
            continue
        value = element.get_text(" ", strip=True)
        if not value:
            continue
        if element.name.startswith("h") or element.select_one(".question-text"):
            flush()
            heading = value
        else:
            if source.get("deduplicate_paragraphs"):
                identity = " ".join(value.split())
                if identity in seen_paragraphs:
                    continue
                seen_paragraphs.add(identity)
            paragraphs.append(value)
    flush()
    if not sections:
        sections = [{"section": source["title"], "text": main.get_text(" ", strip=True)}]
    if source.get("min_section_words"):
        sections = [s for s in sections if len(s["text"].split()) >= source["min_section_words"]]
    window = source.get("transcript_window_seconds")
    if window is not None:
        if (not isinstance(window, list) or len(window) != 2
                or any(type(value) is not int for value in window)
                or not 0 <= window[0] < window[1]):
            raise ValueError("Transcript window needs [start, end] seconds")
        found = False
        for section in sections:
            if section["section"] != "Transcript":
                continue
            selected, current_second = [], None
            for paragraph in section["text"].split("\n\n"):
                match = re.search(r"\[(\d{1,3}):([0-5]\d)\]", paragraph[:160])
                if match:
                    current_second = 60 * int(match[1]) + int(match[2])
                if current_second is not None and window[0] <= current_second < window[1]:
                    selected.append(paragraph)
            section["text"] = "\n\n".join(selected)
            found = found or bool(selected)
        if not found:
            raise ValueError("Configured transcript window returned no timestamped text")
    text = " ".join(section["text"] for section in sections)
    if len(text) < 400 or len(text.split()) < 65:
        raise ValueError(
            f"Substantive text check failed: {len(text)} characters / {len(text.split())} words; title-only or blocked response"
        )
    return sections


def extract_pdf(payload: bytes, source: dict) -> list[dict]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(payload))
    sections = [
        {"page": index + 1, "section": f"Page {index + 1}", "text": page.extract_text() or ""}
        for index, page in enumerate(reader.pages)
    ]
    if len(" ".join(section["text"] for section in sections)) < 1500:
        raise ValueError(
            "PDF extraction returned insufficient substantive text; OCR is not implemented"
        )
    return sections


def collect_sources(
    data_dir: Path | None = None, inventory_path: Path | None = None,
    *, root: Path | str | None = None,
) -> dict:
    """Failures are per source, persisted, and never replaced with fabricated text."""
    import yaml

    data_dir = data_root(data_dir, root=root)
    inventory_path = source_inventory_path(inventory_path, data_dir=data_dir, root=root)
    inventory = yaml.safe_load(inventory_path.read_text())
    sources = inventory["sources"]
    raw_dir, normalized_dir = data_dir / "raw", data_dir / "normalized"
    raw_dir.mkdir(parents=True, exist_ok=True)
    normalized_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "corpus_version": inventory["corpus_version"],
        "collection_started_at": utc_now(),
        "extractor_version": "html-section-pdf-page-v2",
        "sources": [],
    }
    for source in sources:
        source_id = source["source_id"]
        result = {"source_id": source_id, "url": source["url"], "statuses": {}, "error": None}
        stage = "fetched"
        try:
            request = urllib.request.Request(
                source.get("download_url", source["url"]),
                headers={
                    "User-Agent": "AC215-Interviewer-Research/0.1 (educational source collection)",
                    "Accept": "text/html,application/pdf;q=0.9,*/*;q=0.8",
                },
            )
            with urllib.request.urlopen(request, timeout=40) as response:
                payload = response.read(15_000_001)
                if len(payload) > 15_000_000:
                    raise ValueError("Source exceeds the 15 MB collection limit")
                result["http_status"] = response.status
                result["final_url"] = response.url
            suffix = ".pdf" if source.get("extractor") == "pdf" else ".html"
            raw_path = raw_dir / f"{source_id}{suffix}"
            raw_path.write_bytes(payload)
            result["raw_sha256"] = hashlib.sha256(payload).hexdigest()
            result["statuses"]["fetched"] = {"ok": True, "at": utc_now()}
            stage = "parsed"
            sections = (
                extract_pdf(payload, source) if suffix == ".pdf" else extract_html(payload, source)
            )
            normalized = {
                **source,
                "sections": sections,
                "access_date": utc_now(),
                "content_hash": digest("\n".join(section["text"] for section in sections)),
                "original_or_derived": "original",
                "parent_source_ids": [],
                "access_ownership": "public_web",
                "corpus_version": inventory["corpus_version"],
            }
            path = normalized_dir / f"{source_id}.json"
            path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2))
            result["statuses"]["parsed"] = {"ok": True, "at": utc_now()}
            # The brief's historical audit is separate from our automated substantive-text check.
            result["statuses"]["text_verified"] = {
                "ok": True,
                "at": utc_now(),
                "method": "automated_substantive_length_check",
                "human_review": False,
            }
            result["normalized_sha256"] = normalized["content_hash"]
            result["sections"] = len(sections)
            result["characters"] = sum(len(section["text"]) for section in sections)
        except Exception as exc:
            result["error"] = f"{type(exc).__name__}: {exc}"
            result["statuses"][stage] = {
                "ok": False,
                "at": utc_now(),
                "failure_reason": result["error"],
            }
        manifest["sources"].append(result)
        print(
            json.dumps(
                {
                    "source_id": source_id,
                    "status": "failed" if result["error"] else "parsed",
                    "characters": result.get("characters"),
                    "error": result["error"],
                }
            ),
            flush=True,
        )
        (data_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    manifest["collection_finished_at"] = utc_now()
    manifest["successful_sources"] = sum(not source["error"] for source in manifest["sources"])
    (data_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def _sources_ok(manifest: dict | None, tolerate: bool) -> bool:
    """Did collection go well enough to carry on?

    Without --tolerate-source-failures, every registered source must have been
    fetched. With it, one is enough: the failures are already excluded from the
    index and recorded in manifest.json, so the corpus is smaller but honest.
    """
    if manifest is None:
        return True
    succeeded, total = manifest["successful_sources"], len(manifest["sources"])
    if succeeded == total:
        return True
    failed = [row["source_id"] for row in manifest["sources"] if row["error"]]
    print(json.dumps({
        "source_collection": "partial",
        "succeeded": succeeded, "of": total, "failed": failed,
        "indexed": "only the sources that were fetched; nothing stale was reused",
        "tolerated": tolerate,
    }, indent=2), file=sys.stderr)
    return tolerate and succeeded > 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--collect",
        action="store_true",
        help="Fetch the registered original sources before indexing",
    )
    parser.add_argument(
        "--collect-only",
        action="store_true",
        help="Fetch and normalize without creating embeddings",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Explicit offline hash-vector mode; team cards are indexed even without downloaded sources",
    )
    parser.add_argument(
        "--tolerate-source-failures",
        action="store_true",
        help=(
            "Exit 0 when some registered sources could not be re-fetched, as long as at least "
            "one was. Startup uses this: these are live third-party pages, and one of them "
            "changing its markup should not stop the application from running. A source that "
            "failed is still excluded from the index and still recorded as failed in "
            "manifest.json -- a stale snapshot is never counted as current. Leave it off for "
            "collection runs, where a broken adapter is the thing you want to hear about."
        ),
    )
    parser.add_argument("--data-dir", type=Path, default=data_root())
    parser.add_argument("--source-inventory", type=Path)
    parser.add_argument("--database-url")
    args = parser.parse_args()
    args.database_url = database_location(args.database_url, data_dir=args.data_dir)
    manifest = None
    if args.collect or args.collect_only:
        manifest = collect_sources(args.data_dir, args.source_inventory)
    if args.collect_only:
        return 0 if _sources_ok(manifest, args.tolerate_source_failures) else 2
    backend = "hash" if args.demo else os.getenv("EMBEDDING_BACKEND", "sentence_transformers")
    retrieval = RetrievalService(args.database_url, backend, args.data_dir)
    results = {"run_at": utc_now(), "mode": retrieval.info, "source_documents": None, "cards": None}
    snapshot_paths = sorted((args.data_dir / "normalized").glob("*.json"))
    if snapshot_paths:
        # A fresh failed fetch must not silently count a stale snapshot as current ingestion.
        allowed = (
            {row["source_id"] for row in manifest["sources"] if not row["error"]}
            if manifest
            else None
        )
        docs = [
            json.loads(path.read_text())
            for path in snapshot_paths
            if allowed is None or path.stem in allowed
        ]
        if docs:
            results["source_documents"] = retrieval.ingest_documents(
                docs, corpus_version=docs[0].get("corpus_version", "ms2-public-v1")
            )
    elif not args.demo:
        raise RuntimeError("Live ingestion needs actual source snapshots; run with --collect")
    results["cards"] = retrieval.ingest_cards()
    query = "10-minute conversations over Zoom: all founders present, interviewers have read the application"
    examples = retrieval.search(query, "program_guidance", profile_id="yc_public_guidance", top_k=3)
    results["retrieval_example"] = {
        "query": query,
        "scope": "program_guidance",
        "profile_id": "yc_public_guidance",
        "chunks": examples,
    }
    if not examples:
        results["retrieval_example"]["limitation"] = (
            "No actual program guidance retrieved; collect and index source documents first."
        )
    args.data_dir.mkdir(parents=True, exist_ok=True)
    (args.data_dir / "ingestion_report.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False)
    )
    if manifest:
        for row in manifest["sources"]:
            indexed = not row["error"]
            row["statuses"]["indexed"] = {
                "ok": indexed,
                "at": utc_now(),
                "model": retrieval.embedding.model_id,
            }
            checked = any(chunk["source_id"] == row["source_id"] for chunk in examples)
            row["statuses"]["retrieval_checked"] = {
                "ok": checked,
                "at": utc_now(),
                "note": "Returned by documented query" if checked else "Not checked by this query",
            }
        (args.data_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps({k: v for k, v in results.items() if k != "retrieval_example"}, indent=2))
    return 0 if _sources_ok(manifest, args.tolerate_source_failures) else 2


if __name__ == "__main__":
    sys.exit(main())

"""Replay a verified corpus and save complete query-to-context examples; no paid LLM."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from interviewer.corpus_release import ReleaseError, replay_release
from interviewer.retrieval import utc_now

QUERIES = [
    {
        "name": "hardware_delivery",
        "query": "What evidence distinguishes a working hardware prototype from a fulfilled customer delivery?",
        "filters": {"scope": "shared_knowledge", "sectors": ["hardware"],
                    "allowed_source_ids": ["HW01", "HW02"], "top_k": 3},
    },
    {
        "name": "industrial_learning",
        "query": "How can manually doing work for early customers teach a startup what to automate and build?",
        "filters": {"scope": "shared_knowledge", "sectors": ["industrial_software"],
                    "allowed_source_ids": ["YC04", "YC07", "GEN01"], "top_k": 3},
    },
    {
        "name": "program_interview",
        "query": "What happens during the ten minute YC interview, and which founders should attend?",
        "filters": {"scope": "program_guidance", "profile_id": "yc_public_guidance",
                    "allowed_source_ids": ["YC01", "YC02", "YC05"], "top_k": 3},
    },
]


def run_demo(retrieval, *, release_summary: dict | None = None, queries: list[dict] | None = None) -> dict:
    """Query an already replayed release; return evidence without writing files."""
    if not retrieval.corpus_release_id or not retrieval.corpus_release_digest:
        raise ReleaseError("RAG demo requires retrieval pinned to a verified corpus release")
    examples, checks = [], []
    for item in queries if queries is not None else QUERIES:
        filters = {**item["filters"], "corpus_release_id": retrieval.corpus_release_id}
        chunks = retrieval.search(item["query"], **filters)
        originals = [c for c in chunks if c.get("original_or_derived") == "original" and c.get("url")]
        if not chunks or not originals:
            raise ReleaseError(f"Query {item['name']} returned no actual original-source context; no success artifact written")
        if any(c.get("corpus_release_id") != retrieval.corpus_release_id
               or c.get("corpus_release_digest") != retrieval.corpus_release_digest for c in chunks):
            raise ReleaseError("Query returned context outside the verified release")
        examples.append({"name": item["name"], "query": item["query"], "filters": filters, "chunks": chunks})
        checks.append({"name": item["name"], "passed": True, "result_count": len(chunks),
                       "original_source_count": len(originals), "release_isolated": True})
    if not examples:
        raise ReleaseError("A RAG demonstration needs at least one complete query")
    return {
        "schema_version": 1, "run_at": utc_now(), "status": "succeeded", "passed": True,
        "runtime": retrieval.info, "release": release_summary or {
            "corpus_release_id": retrieval.corpus_release_id,
            "corpus_release_digest": retrieval.corpus_release_digest,
        }, "queries": examples, "checks": checks,
        "paid_llm_calls": 0,
        "limitation": "Query-to-context demonstration, not a retrieval-quality benchmark or a generated venture assessment. Hash vectors are a wiring test only when demo_override is true. Original-source allowlists keep these examples distinct from the separately indexed team cards.",
    }


def run_from_release(
    *, release: Path | str, database_url: str, output: Path | str,
    data_dir: Path | str | None = None, demo: bool = False,
    overwrite: bool = False, queries: list[dict] | None = None,
) -> dict:
    output = Path(output)
    if output.exists() and not overwrite:
        raise ReleaseError("Output already exists; choose another path or explicitly pass --overwrite")
    if any(path.is_symlink() for path in (output, *output.parents)):
        raise ReleaseError("Output path cannot contain symlinks")
    base = Path(data_dir) if data_dir else Path(release).absolute().parent.parent
    os.environ.setdefault("SENTENCE_TRANSFORMERS_HOME", str(base / "cache/embeddings"))
    os.environ.setdefault("HF_HOME", str(base / "cache/huggingface"))
    retrieval, ingestion = replay_release(release, database_url=database_url, data_dir=data_dir, demo=demo)
    result = run_demo(retrieval, release_summary=ingestion, queries=queries)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w" if overwrite else "x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--output", type=Path, default=Path("evidence/rag_demo.json"))
    parser.add_argument("--demo", action="store_true", help="Explicit hash-vector wiring test")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing generated evidence file")
    args = parser.parse_args(argv)
    try:
        result = run_from_release(release=args.release, database_url=args.database_url, output=args.output,
                          data_dir=args.data_dir, demo=args.demo, overwrite=args.overwrite)
        print(json.dumps({"status": result["status"], "runtime": result["runtime"],
                          "queries": len(result["queries"]), "paid_llm_calls": 0}, indent=2))
        return 0
    except ReleaseError as exc:
        print(f"RAG demo failed: {exc}")
    except Exception as exc:
        # Database URLs can contain passwords. Do not serialize driver exception messages.
        print(f"RAG demo failed ({type(exc).__name__}); inspect local inputs and backend configuration.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

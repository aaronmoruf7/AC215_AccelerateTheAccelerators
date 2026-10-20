"""Freeze, verify, and replay an exact local public corpus without a web fetch.

The small JSON manifest is shareable metadata. Full source snapshots stay under
data/runtime/corpus-releases/<release_id>, outside source-only handoffs. With no
explicit data_dir, a manifest at <data>/releases/<name>.json resolves <data>.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path, PurePosixPath

import yaml

from .paths import asset_root, data_root
from .retrieval import (
    CHUNKING,
    DEFAULT_EMBEDDING_MODEL,
    DEFAULT_EMBEDDING_REVISION,
    RetrievalService,
    chunk_document,
)


class ReleaseError(ValueError):
    """A corpus release cannot be reconstructed or its identity has changed."""


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _identity(release_id: str) -> None:
    if not isinstance(release_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", release_id):
        raise ReleaseError("Release ID must use letters, digits, dots, underscores or dashes")


def _regular(path: Path) -> bytes:
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ReleaseError(f"Symlink not allowed in corpus release: {path.name}")
    if not path.is_file():
        raise ReleaseError(f"Required local corpus file is missing: {path.name}")
    return path.read_bytes()


def _relative(value: str) -> Path:
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or "\\" in value or not path.parts:
        raise ReleaseError("Unsafe path in corpus manifest")
    return Path(*path.parts)


def _documents(payloads: dict[str, bytes]) -> tuple[dict, list[dict]]:
    """Validate the inventory against snapshots; return data read into memory once."""
    inventory = yaml.safe_load(payloads["inventory/sources.yaml"])
    version = inventory.get("corpus_version")
    if not isinstance(version, str) or not version:
        raise ReleaseError("Source inventory needs an explicit corpus_version")
    sources = inventory.get("sources", [])
    ids = [source["source_id"] for source in sources]
    if not ids or len(ids) != len(set(ids)):
        raise ReleaseError("Inventory must have distinct source IDs")
    documents = []
    expected_normalized = set()
    for source in sources:
        source_id = source["source_id"]
        _identity(source_id)
        name = f"normalized/{source_id}.json"
        expected_normalized.add(name)
        doc = json.loads(payloads[name])
        if doc.get("corpus_version") != version:
            raise ReleaseError("Mixed or missing corpus versions in normalized snapshots")
        if any(doc.get(key) != value for key, value in source.items()):
            raise ReleaseError(f"Snapshot differs from source inventory: {source_id}; recollect explicitly")
        if doc.get("original_or_derived") != "original" or not doc.get("sections"):
            raise ReleaseError(f"Expected an actual normalized original: {source_id}")
        content = "\n".join(section["text"] for section in doc["sections"])
        if _sha(content.encode()) != doc.get("content_hash"):
            raise ReleaseError(f"Normalized content hash mismatch: {source_id}")
        raw_name = f"raw/{source_id}.{'pdf' if source.get('extractor') == 'pdf' else 'html'}"
        if raw_name not in payloads or not payloads[raw_name]:
            raise ReleaseError(f"Original raw snapshot is missing: {source_id}")
        documents.append(doc)
    if {p for p in payloads if p.startswith("normalized/")} != expected_normalized:
        raise ReleaseError("Normalized snapshot set does not match the source inventory")
    for path in sorted(p for p in payloads if p.startswith("cards/")):
        loaded = yaml.safe_load(payloads[path])
        cards = loaded if isinstance(loaded, list) else [loaded]
        for card in cards:
            if card.get("original_or_derived") != "derived":
                raise ReleaseError("Team cards must be labeled derived")
            documents.append({**card, "corpus_version": "team-cards-v1"})
    all_ids = [doc["source_id"] for doc in documents]
    if len(all_ids) != len(set(all_ids)) or len(documents) == len(sources):
        raise ReleaseError("Release needs separately identified team cards and originals")
    for doc in documents:
        if doc.get("scope") not in {"shared_knowledge", "program_guidance"} or doc.get("session_id"):
            raise ReleaseError("Only public documents belong in a corpus release")
        if doc.get("scope") == "program_guidance" and not doc.get("profile_id"):
            raise ReleaseError("Program documents require a profile ID")
        if not chunk_document(doc, words_per_chunk=CHUNKING["words_per_chunk"]):
            raise ReleaseError(f"No selected chunks for source: {doc['source_id']}")
    return inventory, documents


def _descriptors(documents: list[dict]) -> list[dict]:
    result = []
    for doc in sorted(documents, key=lambda item: item["source_id"]):
        chunks = chunk_document(doc, words_per_chunk=CHUNKING["words_per_chunk"])
        result.append({
            "source_id": doc["source_id"], "corpus_version": doc["corpus_version"],
            "original_or_derived": doc["original_or_derived"], "chunks": len(chunks),
            "chunk_digest": _sha(_canonical(chunks)),
        })
    return result


def _summary(manifest: dict) -> dict:
    docs = manifest["spec"]["documents"]
    return {
        "corpus_release_id": manifest["release_id"],
        "corpus_release_digest": manifest["release_digest"],
        "original_documents": sum(d["original_or_derived"] == "original" for d in docs),
        "team_cards": sum(d["original_or_derived"] == "derived" for d in docs),
        "chunks": sum(d["chunks"] for d in docs),
        "chunking": manifest["spec"]["chunking"], "embedding": manifest["spec"]["embedding"],
    }


def _read_manifest(path: Path) -> dict:
    try:
        manifest = json.loads(_regular(path))
        _identity(manifest["release_id"])
        if manifest["schema_version"] != 1:
            raise ReleaseError("Unsupported corpus release schema")
        spec = manifest["spec"]
        if _sha(_canonical(spec)) != manifest["release_digest"]:
            raise ReleaseError("Corpus manifest digest mismatch")
        if spec["chunking"] != CHUNKING:
            raise ReleaseError("Corpus release chunk settings differ from this implementation")
        embedding = spec["embedding"]
        if (not isinstance(embedding["model"], str) or not embedding["model"]
                or not re.fullmatch(r"[a-f0-9]{40}", embedding["revision"])
                or not isinstance(embedding["dimension"], int) or embedding["dimension"] < 1):
            raise ReleaseError("Release must pin an embedding model commit and dimension")
        return manifest
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ReleaseError("Malformed corpus release manifest") from exc


def verify_release(manifest_path: Path | str, *, data_dir: Path | str | None = None) -> dict:
    """Read and verify every file/settings before any database, model or network work."""
    manifest_path = Path(manifest_path).absolute()
    manifest = _read_manifest(manifest_path)
    base = Path(data_dir).expanduser().absolute() if data_dir else manifest_path.parent.parent
    snapshot = base / "runtime/corpus-releases" / manifest["release_id"]
    if not snapshot.is_dir():
        raise ReleaseError("Frozen snapshot is unavailable. Restore its runtime/corpus-releases directory, or collect and freeze a NEW release ID; a manifest alone cannot recreate old web content.")
    payloads = {}
    try:
        for entry in manifest["spec"]["files"]:
            relative = _relative(entry["path"])
            if relative.as_posix() in payloads:
                raise ReleaseError("Duplicate path in corpus manifest")
            payload = _regular(snapshot / relative)
            if len(payload) != entry["bytes"] or _sha(payload) != entry["sha256"]:
                raise ReleaseError(f"Frozen file hash mismatch: {relative}")
            payloads[relative.as_posix()] = payload
        actual = {p.relative_to(snapshot).as_posix() for p in snapshot.rglob("*") if p.is_file() or p.is_symlink()}
        if actual != set(payloads):
            raise ReleaseError("Frozen snapshot file set differs from the manifest")
        inventory, documents = _documents(payloads)
        if inventory["corpus_version"] != manifest["spec"]["corpus_version"]:
            raise ReleaseError("Inventory version differs from the release")
        if _descriptors(documents) != manifest["spec"]["documents"]:
            raise ReleaseError("Selected chunk identity or settings drifted from the release")
    except (KeyError, TypeError, json.JSONDecodeError, yaml.YAMLError) as exc:
        raise ReleaseError("Invalid corpus snapshot structure") from exc
    return {"manifest": manifest, "documents": documents, "summary": _summary(manifest)}


def freeze_release(
    *, release_id: str, data_dir: Path | str | None = None,
    manifest_path: Path | str | None = None, inventory_path: Path | str | None = None,
    cards_dir: Path | str | None = None,
) -> dict:
    """Freeze existing inputs; never fetch or overwrite an existing changed release."""
    _identity(release_id)
    base = data_root(data_dir)
    if inventory_path is None:
        inventory_path = base / "sources.yaml"
        if not inventory_path.exists():
            inventory_path = asset_root() / "data/sources.yaml"
    else:
        inventory_path = Path(inventory_path)
    if cards_dir is None:
        cards_dir = base / "cards"
        if not cards_dir.exists():
            cards_dir = asset_root() / "data/cards"
    else:
        cards_dir = Path(cards_dir)
    if not cards_dir.is_dir():
        raise ReleaseError("Required local cards directory is missing")
    payloads = {"inventory/sources.yaml": _regular(inventory_path)}
    inventory = yaml.safe_load(payloads["inventory/sources.yaml"])
    for source in inventory["sources"]:
        source_id = source["source_id"]
        _identity(source_id)
        for relative in (f"normalized/{source_id}.json",
                         f"raw/{source_id}.{'pdf' if source.get('extractor') == 'pdf' else 'html'}"):
            payloads[relative] = _regular(base / relative)
    if {p.stem for p in (base / "normalized").glob("*.json")} != {s["source_id"] for s in inventory["sources"]}:
        raise ReleaseError("Normalized snapshot set differs from inventory; remove stale snapshots or use a clean data directory")
    for path in sorted(cards_dir.glob("*.yaml")):
        payloads[f"cards/{path.name}"] = _regular(path)
    inventory, documents = _documents(payloads)
    spec = {
        "corpus_version": inventory["corpus_version"], "chunking": dict(CHUNKING),
        "embedding": {"model": DEFAULT_EMBEDDING_MODEL, "revision": DEFAULT_EMBEDDING_REVISION, "dimension": 384},
        "files": [{"path": path, "bytes": len(payload), "sha256": _sha(payload)}
                  for path, payload in sorted(payloads.items())],
        "documents": _descriptors(documents),
    }
    manifest = {"schema_version": 1, "release_id": release_id, "release_digest": _sha(_canonical(spec)), "spec": spec}
    manifest_path = Path(manifest_path) if manifest_path else base / "releases" / f"{release_id}.json"
    snapshot = base / "runtime/corpus-releases" / release_id
    if manifest_path.exists():
        if _read_manifest(manifest_path) != manifest:
            raise ReleaseError("Existing release changed; choose a NEW release ID and manifest path")
        verify_release(manifest_path, data_dir=base)
        return manifest
    if any(part.is_symlink() for path in (snapshot, manifest_path) for part in (path, *path.parents)):
        raise ReleaseError("Symlink not allowed in corpus output path")
    if snapshot.exists():
        raise ReleaseError("Snapshot directory already exists without this manifest; nothing overwritten")
    snapshot.mkdir(parents=True)  # Exclusive: partial writes must never replace an existing release.
    for relative, payload in payloads.items():
        path = snapshot / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as handle:
            handle.write(payload)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    verify_release(manifest_path, data_dir=base)
    return manifest


def replay_release(
    manifest_path: Path | str, *, database_url: str,
    data_dir: Path | str | None = None, demo: bool = False,
) -> tuple[RetrievalService, dict]:
    """Verify frozen bytes, index their release namespace, and pin public searches."""
    verified = verify_release(manifest_path, data_dir=data_dir)
    manifest, spec = verified["manifest"], verified["manifest"]["spec"]
    expected = spec["embedding"]
    if not demo:
        configured = (os.getenv("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL),
                      os.getenv("EMBEDDING_REVISION", DEFAULT_EMBEDDING_REVISION))
        if configured != (expected["model"], expected["revision"]):
            raise ReleaseError("Configured embedding model/revision differs from the frozen release")
    retrieval = RetrievalService(database_url, "hash" if demo else "sentence_transformers", data_dir)
    if not demo and (retrieval.embedding.model_id != f"{expected['model']}@{expected['revision']}"
                     or retrieval.embedding.dimension != expected["dimension"]):
        raise ReleaseError("Loaded embedding model differs from the frozen release")
    ingestions = []
    for version in sorted({d["corpus_version"] for d in verified["documents"]}):
        ingestions.append(retrieval.ingest_documents(
            [d for d in verified["documents"] if d["corpus_version"] == version], version,
            corpus_release_id=manifest["release_id"], corpus_release_digest=manifest["release_digest"],
            words_per_chunk=spec["chunking"]["words_per_chunk"],
        ))
    retrieval.corpus_release_id = manifest["release_id"]
    retrieval.corpus_release_digest = manifest["release_digest"]
    return retrieval, {**verified["summary"], "runtime": retrieval.info, "ingestion": ingestions,
                       "demo_override": demo, "source_fetches": 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("freeze", help="Freeze already-collected local inputs")
    freeze.add_argument("--release-id", required=True)
    freeze.add_argument("--data-dir", type=Path)
    freeze.add_argument("--manifest", type=Path)
    freeze.add_argument("--source-inventory", type=Path)
    freeze.add_argument("--cards-dir", type=Path)
    for command in ("verify", "replay"):
        child = sub.add_parser(command)
        child.add_argument("--release", type=Path, required=True)
        child.add_argument("--data-dir", type=Path)
        if command == "replay":
            child.add_argument("--database-url", required=True)
            child.add_argument("--demo", action="store_true", help="Explicit hash-vector wiring test; not semantic retrieval")
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            result = _summary(freeze_release(release_id=args.release_id, data_dir=args.data_dir,
                                            manifest_path=args.manifest, inventory_path=args.source_inventory,
                                            cards_dir=args.cards_dir))
        elif args.command == "verify":
            result = verify_release(args.release, data_dir=args.data_dir)["summary"]
        else:
            _, result = replay_release(args.release, database_url=args.database_url,
                                       data_dir=args.data_dir, demo=args.demo)
        print(json.dumps(result, indent=2))
        return 0
    except ReleaseError as exc:
        print(f"Corpus release failed: {exc}")
    except Exception as exc:
        # Driver errors can contain connection strings; never echo them into evidence/logs.
        print(f"Corpus release failed ({type(exc).__name__}); inspect local inputs and backend configuration.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

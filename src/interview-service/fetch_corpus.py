"""Stage a frozen corpus release for the deployed interview-service image.

The deployed image is built in two stages. `Dockerfile` builds the service from
tracked source, with no corpus release and no embedding weights -- deliberately,
so a clean clone can `docker compose up --build` and collect both at run time.
`Dockerfile.preview` then layers the frozen release on top, verifies it, warms
the embedding cache at the revision the release pins, and switches the libraries
offline.

Dockerfile.preview's own first line says it expects "a temporary context
containing this file and the verified frozen data/ release tree". Assembling
that context was the one step nobody had automated. `data/` is gitignored -- the
source inventory records the material's redistribution rights as unassessed,
with a note that public access does not establish them -- and `.dockerignore`
excludes it too, so the context was put together by hand and nothing recorded
how. The image in the registry worked; a rebuild from a clean checkout produced
one that started and then exited:

    ReleaseError: Required local corpus file is missing: ms2-local-v2.json

That made every change to this component undeployable and made that single
image a point of failure -- issue #50. The recipe was never missing. A published
home for the bytes was.

This is the same gap `api-service/fetch_model.py` closes for the model, and the
same shape of answer: keep the payload in an artifact store, name a version,
fetch it at build time, verify it before building anything around it.

What this does *not* do is collect anything from the web. A release is frozen
once by `corpus_release.freeze_release`; after that it is immutable bytes and
this script only moves them. If the bytes are lost, no manifest can recreate
them -- which is precisely why they belong in the bucket.

Usage:
    uv run python fetch_corpus.py --dest .preview-context/data
    python3 fetch_corpus.py --dest preview/data --skip-download --shallow
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_RELEASE = "ms2-local-v2"
DEFAULT_BUCKET = "ac215-accelerator-data"
PREFIX = "corpus-releases"


class CorpusFetchError(RuntimeError):
    """The release could not be staged, or could not be trusted once staged."""


def _release_uri(bucket: str, release: str) -> str:
    return f"gs://{bucket}/{PREFIX}/{release}/data"


def _download(uri: str, dest: Path) -> None:
    """Mirror the release out of the bucket with gcloud.

    gcloud rather than google-cloud-storage: it is how the rest of this repo
    reaches the bucket, it is already present wherever a build runs (Cloud
    Build, a laptop with the SDK), and it needs no dependency in a service that
    does not otherwise talk to GCS at runtime.
    """
    if shutil.which("gcloud") is None:
        raise CorpusFetchError(
            "gcloud is not on PATH, so the corpus release cannot be fetched.\n"
            "Install the Google Cloud SDK and run `gcloud auth login`, or pass\n"
            "--skip-download if the release is already staged at --dest."
        )
    dest.mkdir(parents=True, exist_ok=True)
    # No --delete-unmatched-destination-objects: the destination holds a tracked
    # corpus/.keep, and deleting it would leave the working tree dirty after
    # every build. build.sh clears the previous release itself, which is the
    # only thing that needs clearing.
    result = subprocess.run(
        ["gcloud", "storage", "rsync", "-r", uri, str(dest)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        tail = (result.stderr or result.stdout).strip().splitlines()
        raise CorpusFetchError(
            f"Could not fetch {uri}\n"
            + "\n".join(tail[-4:])
            + "\n\nIf the release is missing from the bucket, it has to be uploaded from a\n"
            "machine that still has it -- a manifest alone cannot recreate the snapshot."
        )


def _manifest_path(dest: Path, release: str) -> Path:
    path = dest / "releases" / f"{release}.json"
    if not path.is_file():
        raise CorpusFetchError(
            f"No manifest at {path} after the download.\n"
            f"The bucket may not hold release '{release}'."
        )
    return path


def _verify_shallow(dest: Path, release: str) -> dict:
    """Check the bytes against the manifest using nothing but the standard library.

    This exists for Cloud Build, which cannot run the full verifier: that
    imports the retrieval module, which pulls in torch and
    sentence-transformers. Installing those just to check file hashes would add
    minutes and gigabytes to every build.

    What this catches is a truncated, corrupted, partial or substituted
    download -- the failure modes of moving 6MB across a network. What it does
    not catch is semantic drift in the chunk selection, and it does not need
    to: the service runs the full `verify_release` at start-up, which is
    exactly where the original missing-corpus error came from. A bad release
    therefore fails the container's own boot check rather than slipping into
    service.
    """
    manifest = json.loads(_manifest_path(dest, release).read_text())
    spec = manifest["spec"]
    if hashlib.sha256(
        json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest() != manifest["release_digest"]:
        raise CorpusFetchError("Corpus manifest digest does not match its own spec")

    snapshot = dest / "runtime" / "corpus-releases" / release
    if not snapshot.is_dir():
        raise CorpusFetchError(f"No snapshot directory at {snapshot}")

    expected = {}
    for entry in spec["files"]:
        path = snapshot / entry["path"]
        if not path.is_file():
            raise CorpusFetchError(f"Missing file from the release: {entry['path']}")
        payload = path.read_bytes()
        if len(payload) != entry["bytes"]:
            raise CorpusFetchError(
                f"{entry['path']}: expected {entry['bytes']} bytes, found {len(payload)}"
            )
        if hashlib.sha256(payload).hexdigest() != entry["sha256"]:
            raise CorpusFetchError(f"{entry['path']}: sha256 mismatch")
        expected[entry["path"]] = True

    actual = {p.relative_to(snapshot).as_posix() for p in snapshot.rglob("*") if p.is_file()}
    if actual != set(expected):
        extra = sorted(actual - set(expected))
        missing = sorted(set(expected) - actual)
        raise CorpusFetchError(
            "Snapshot file set differs from the manifest"
            + (f"; unexpected: {extra}" if extra else "")
            + (f"; absent: {missing}" if missing else "")
        )
    return {
        "manifest": manifest,
        "summary": {
            "corpus_release_id": manifest["release_id"],
            "corpus_release_digest": manifest["release_digest"],
            "files_checked": len(expected),
            "verification": "shallow",
        },
    }


def _verify(dest: Path, release: str) -> dict:
    """Verify the staged release with the service's own checker, not a copy of it.

    `verify_release` checks every file's size and sha256 against the manifest,
    checks that the file set matches exactly (no extras), checks the inventory
    version agrees, and re-derives the chunk descriptors to confirm the
    selection and chunk settings have not drifted. Re-implementing any of that
    here would mean a build could pass a check the service then fails.
    """
    sys.path.insert(0, str(Path(__file__).parent / "src"))
    try:
        from interviewer.corpus_release import ReleaseError, verify_release
    except ImportError as exc:  # pragma: no cover - environment, not logic
        raise CorpusFetchError(
            "Could not import the corpus verifier. Run this through `uv run` from\n"
            "src/interview-service so the service's own dependencies are present."
        ) from exc

    manifest = _manifest_path(dest, release)
    try:
        return verify_release(manifest, data_dir=dest)
    except ReleaseError as exc:
        raise CorpusFetchError(
            f"The staged corpus release does not verify: {exc}\n"
            "Refusing to build an image around a corpus whose identity has changed."
        ) from exc


def _record(dest: Path, release: str, uri: str, summary: dict) -> Path:
    """Leave provenance in the image, so a running container can say what it holds."""
    record = {
        "release_id": release,
        "release_digest": summary["corpus_release_digest"],
        "origin": uri,
        "staged_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        # Which check ran is part of the provenance: "shallow" means the bytes
        # matched the manifest but the chunk selection was not re-derived here.
        # The container re-derives it at start-up either way.
        "verification": summary.get("verification", "full"),
    }
    for key in ("original_documents", "team_cards", "chunks", "files_checked"):
        if key in summary:
            record[key] = summary[key]
    path = dest / "corpus_source.json"
    path.write_text(json.dumps(record, indent=2) + "\n")
    return path


def fetch(
    release: str, dest: Path, bucket: str, *, skip_download: bool = False, shallow: bool = False
) -> dict:
    uri = _release_uri(bucket, release)
    if skip_download:
        print(f"skipping download; verifying what is already at {dest}")
    else:
        print(f"fetching {uri}")
        _download(uri, dest)

    summary = (_verify_shallow if shallow else _verify)(dest, release)["summary"]
    # corpus_source.json is written after verification, and is not part of the
    # manifest's file set -- it goes next to releases/ and runtime/, never inside
    # the snapshot directory the verifier checks for extra files.
    _record(dest, release, uri, summary)
    if shallow:
        print(f"corpus: {summary['corpus_release_id']} ({summary['files_checked']} files, hashes match)")
    else:
        print(
            f"corpus: {summary['corpus_release_id']} "
            f"({summary['original_documents']} documents, {summary['team_cards']} cards, "
            f"{summary['chunks']} chunks)"
        )
    print(f"digest: {summary['corpus_release_digest']}")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage a frozen corpus release for an image build.")
    parser.add_argument("--release", default=DEFAULT_RELEASE, help=f"release id (default: {DEFAULT_RELEASE})")
    parser.add_argument("--dest", type=Path, required=True, help="directory to stage into")
    parser.add_argument("--bucket", default=DEFAULT_BUCKET, help=f"GCS bucket (default: {DEFAULT_BUCKET})")
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="verify an already-staged release instead of downloading it",
    )
    parser.add_argument(
        "--shallow",
        action="store_true",
        help="check hashes with the standard library only, for builders without the service's deps",
    )
    args = parser.parse_args(argv)
    try:
        fetch(
            args.release,
            args.dest.absolute(),
            args.bucket,
            skip_download=args.skip_download,
            shallow=args.shallow,
        )
    except CorpusFetchError as exc:
        print(f"\nerror: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

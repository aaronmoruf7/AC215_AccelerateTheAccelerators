"""Tests for staging a frozen corpus release into the image build context.

Nothing here reaches the network or the bucket. What is worth testing is the
gate -- what gets refused -- and the shallow verifier, which is the one piece
of checking logic that is *not* shared with the service and so could drift
away from it.

The releases built here are tiny but genuinely well-formed: the manifest digest
is computed the same way `corpus_release.py` computes it, so a test that passes
verification passes for the real reason.
"""

import hashlib
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import fetch_corpus  # noqa: E402

RELEASE = "ms2-test-v1"


def _digest(spec: dict) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _write_release(root: Path, files: dict[str, bytes], *, release: str = RELEASE) -> Path:
    """Lay out a release the way the container expects to find one."""
    snapshot = root / "runtime" / "corpus-releases" / release
    entries = []
    for name, payload in files.items():
        path = snapshot / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        entries.append(
            {"path": name, "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
        )
    spec = {
        "corpus_version": "test-v1",
        "chunking": {"algorithm": "section-word-v1", "words_per_chunk": 220},
        "embedding": {"model": "m", "revision": "a" * 40, "dimension": 384},
        "files": sorted(entries, key=lambda e: e["path"]),
        "documents": [],
    }
    manifest = {
        "schema_version": 1,
        "release_id": release,
        "release_digest": _digest(spec),
        "spec": spec,
    }
    manifest_path = root / "releases" / f"{release}.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest))
    return manifest_path


@pytest.fixture
def staged(tmp_path):
    root = tmp_path / "corpus"
    _write_release(root, {"inventory/sources.yaml": b"corpus_version: test-v1\n", "normalized/A.json": b'{"a":1}'})
    return root


def test_a_good_release_verifies(staged):
    summary = fetch_corpus.fetch(RELEASE, staged, "irrelevant", skip_download=True, shallow=True)
    assert summary["corpus_release_id"] == RELEASE
    assert summary["files_checked"] == 2
    assert summary["verification"] == "shallow"


def test_a_truncated_file_is_refused(staged):
    target = staged / "runtime" / "corpus-releases" / RELEASE / "normalized" / "A.json"
    target.write_bytes(b'{"a":')
    with pytest.raises(fetch_corpus.CorpusFetchError, match="bytes"):
        fetch_corpus.fetch(RELEASE, staged, "irrelevant", skip_download=True, shallow=True)


def test_a_same_length_substitution_is_refused(staged):
    """The byte count is the cheap check; the hash is the one that matters."""
    target = staged / "runtime" / "corpus-releases" / RELEASE / "normalized" / "A.json"
    target.write_bytes(b'{"a":2}')
    with pytest.raises(fetch_corpus.CorpusFetchError, match="sha256"):
        fetch_corpus.fetch(RELEASE, staged, "irrelevant", skip_download=True, shallow=True)


def test_an_extra_file_is_refused(staged):
    """An unlisted file in the snapshot means the release is not what it says."""
    (staged / "runtime" / "corpus-releases" / RELEASE / "normalized" / "B.json").write_bytes(b"{}")
    with pytest.raises(fetch_corpus.CorpusFetchError, match="unexpected"):
        fetch_corpus.fetch(RELEASE, staged, "irrelevant", skip_download=True, shallow=True)


def test_a_missing_file_is_refused(staged):
    (staged / "runtime" / "corpus-releases" / RELEASE / "normalized" / "A.json").unlink()
    with pytest.raises(fetch_corpus.CorpusFetchError, match="Missing file"):
        fetch_corpus.fetch(RELEASE, staged, "irrelevant", skip_download=True, shallow=True)


def test_a_tampered_manifest_is_refused(staged):
    """Editing a file list without recomputing the digest must not pass."""
    path = staged / "releases" / f"{RELEASE}.json"
    manifest = json.loads(path.read_text())
    manifest["spec"]["files"][0]["sha256"] = "0" * 64
    path.write_text(json.dumps(manifest))
    with pytest.raises(fetch_corpus.CorpusFetchError, match="digest does not match"):
        fetch_corpus.fetch(RELEASE, staged, "irrelevant", skip_download=True, shallow=True)


def test_a_missing_manifest_names_the_release(staged):
    with pytest.raises(fetch_corpus.CorpusFetchError, match="ms2-nonexistent"):
        fetch_corpus.fetch("ms2-nonexistent", staged, "irrelevant", skip_download=True, shallow=True)


def test_a_missing_snapshot_directory_is_refused(tmp_path):
    """A manifest alone cannot recreate the snapshot, and must not look like it did."""
    root = tmp_path / "corpus"
    _write_release(root, {"normalized/A.json": b"{}"})
    import shutil

    shutil.rmtree(root / "runtime")
    with pytest.raises(fetch_corpus.CorpusFetchError, match="No snapshot directory"):
        fetch_corpus.fetch(RELEASE, root, "irrelevant", skip_download=True, shallow=True)


def test_it_records_where_the_corpus_came_from(staged):
    fetch_corpus.fetch(RELEASE, staged, "some-bucket", skip_download=True, shallow=True)
    record = json.loads((staged / "corpus_source.json").read_text())
    assert record["release_id"] == RELEASE
    assert record["origin"] == "gs://some-bucket/corpus-releases/ms2-test-v1/data"
    assert record["verification"] == "shallow"
    assert len(record["release_digest"]) == 64
    assert record["staged_at"].endswith("+00:00")


def test_the_provenance_file_is_not_inside_the_verified_snapshot(staged):
    """It must sit beside the snapshot, or it would itself be an unlisted extra file."""
    fetch_corpus.fetch(RELEASE, staged, "b", skip_download=True, shallow=True)
    snapshot = staged / "runtime" / "corpus-releases" / RELEASE
    assert not (snapshot / "corpus_source.json").exists()
    # And a second run over the same directory still verifies.
    fetch_corpus.fetch(RELEASE, staged, "b", skip_download=True, shallow=True)


def test_the_release_uri_matches_what_the_build_uploads(staged):
    """The path is a contract with the bucket; pin it so a rename is visible."""
    assert (
        fetch_corpus._release_uri("ac215-accelerator-data", "ms2-local-v2")
        == "gs://ac215-accelerator-data/corpus-releases/ms2-local-v2/data"
    )


def test_the_default_release_is_the_one_the_cluster_runs():
    """If these drift, a build silently produces an image the manifest does not expect."""
    manifest_env = (HERE.parents[1] / "k8s" / "20-interview-service.yaml").read_text()
    assert f"/app/data/releases/{fetch_corpus.DEFAULT_RELEASE}.json" in manifest_env


def test_the_shallow_digest_matches_the_services_own_canonical_form(staged):
    """The shallow checker recomputes the manifest digest itself, so it must agree.

    If `corpus_release._canonical` ever changes shape, this fails rather than
    the shallow check quietly accepting manifests the service rejects.
    """
    sys.path.insert(0, str(HERE / "src"))
    from interviewer.corpus_release import _canonical, _sha

    manifest = json.loads((staged / "releases" / f"{RELEASE}.json").read_text())
    assert _sha(_canonical(manifest["spec"])) == manifest["release_digest"]

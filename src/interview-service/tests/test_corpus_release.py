import hashlib
import importlib.util
import json
import shutil
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

from interviewer import corpus_release as releases
from interviewer.retrieval import RetrievalService


@pytest.fixture
def dataset(tmp_path):
    base = tmp_path / "data"
    for name in ("raw", "normalized", "cards"):
        (base / name).mkdir(parents=True)
    sources = [
        {"source_id": "HW01", "title": "Hardware", "url": "https://example.org/hardware",
         "scope": "shared_knowledge", "sectors": ["hardware"]},
        {"source_id": "YC04", "title": "Learning", "url": "https://example.org/learning",
         "scope": "shared_knowledge", "sectors": ["general"]},
        {"source_id": "YC05", "title": "Interview", "url": "https://example.org/interview",
         "scope": "program_guidance", "profile_id": "yc_public_guidance"},
    ]
    (base / "sources.yaml").write_text(yaml.safe_dump({"corpus_version": "test-public-v1", "sources": sources}))
    for source in sources:
        text = "Prototype delivery customer learning manual work ten minute founders interview. " * 12
        doc = {**source, "corpus_version": "test-public-v1", "original_or_derived": "original",
               "content_hash": hashlib.sha256(text.encode()).hexdigest(),
               "sections": [{"section": "Overview", "text": text}]}
        (base / "normalized" / f"{source['source_id']}.json").write_text(json.dumps(doc))
        (base / "raw" / f"{source['source_id']}.html").write_text(f"<article>{text}</article>")
    card = {"source_id": "CARD_TEST", "scope": "shared_knowledge", "original_or_derived": "derived",
            "text": "Prototype learning customer evidence", "title": "Team card"}
    (base / "cards/cards.yaml").write_text(yaml.safe_dump([card]))
    return base


def freeze(base, name="fixture-v1"):
    manifest = releases.freeze_release(release_id=name, data_dir=base)
    return base / "releases" / f"{name}.json", manifest


def test_freeze_is_deterministic_and_snapshot_independent_of_working_inputs(dataset):
    path, first = freeze(dataset)
    assert releases.freeze_release(release_id="fixture-v1", data_dir=dataset) == first
    result = releases.verify_release(path)
    assert result["summary"]["original_documents"] == 3
    assert result["summary"]["team_cards"] == 1
    assert "Prototype delivery" not in path.read_text()
    (dataset / "raw/HW01.html").write_text("Website changed")
    (dataset / "cards/cards.yaml").write_text("Working cards changed")
    assert releases.verify_release(path) == result


def test_resource_migration_preserves_frozen_layout_bytes_and_digest(dataset, monkeypatch):
    path, original = freeze(dataset)
    root = dataset.parent
    resources = root / "resources/corpus"
    resources.mkdir(parents=True)
    shutil.move(str(dataset / "sources.yaml"), resources / "sources.yaml")
    shutil.move(str(dataset / "cards"), resources / "cards")
    # The new canonical inputs must beat stale copies in default root/data.
    (dataset / "sources.yaml").write_text("stale inventory")
    (dataset / "cards").mkdir()
    (dataset / "cards/stale.yaml").write_text("stale cards")
    monkeypatch.setenv("INTERVIEWER_ROOT", str(root / "wrong-root"))
    monkeypatch.delenv("INTERVIEWER_DATA_DIR", raising=False)
    assert releases.freeze_release(release_id="fixture-v1", root=root) == original
    new = releases.freeze_release(release_id="fixture-v2", root=root)
    assert new["release_digest"] == original["release_digest"]
    assert new["spec"] == original["spec"]
    assert "inventory/sources.yaml" in {entry["path"] for entry in new["spec"]["files"]}
    assert releases.verify_release(path)["manifest"] == original
    service, summary = releases.replay_release(path, database_url="sqlite:///:memory:",
                                               demo=True, root=root)
    assert summary["chunks"] == len([chunk for document in releases.verify_release(path)["documents"]
                                    for chunk in releases.chunk_document(document)])
    assert service.root == root
    assert service.search("prototype", "shared_knowledge")


def test_explicit_freeze_inputs_override_canonical_resources(dataset):
    _, original = freeze(dataset)
    root = dataset.parent
    resources = root / "resources/corpus"
    (resources / "cards").mkdir(parents=True)
    (resources / "sources.yaml").write_text("different canonical inventory")
    (resources / "cards/operational.yaml").write_text("different canonical cards")
    result = releases.freeze_release(
        release_id="fixture-v1", root=root, inventory_path=dataset / "sources.yaml",
        cards_dir=dataset / "cards",
    )
    assert result == original


@pytest.mark.parametrize("relative", ["raw/HW01.html", "normalized/HW01.json", "cards/cards.yaml", "inventory/sources.yaml"])
def test_tamper_fails_before_model_or_database_construction(dataset, monkeypatch, relative):
    path, _ = freeze(dataset)
    snapshot = dataset / "runtime/corpus-releases/fixture-v1" / relative
    snapshot.write_bytes(snapshot.read_bytes() + b"tampered")
    calls = []
    monkeypatch.setattr(releases, "RetrievalService", lambda *a, **k: calls.append(True))
    with pytest.raises(releases.ReleaseError, match="hash mismatch"):
        releases.replay_release(path, database_url="sqlite:///:memory:", demo=True)
    assert not calls


def test_missing_snapshot_and_missing_file_are_explicit(dataset):
    path, _ = freeze(dataset)
    (dataset / "runtime/corpus-releases/fixture-v1/raw/HW01.html").unlink()
    with pytest.raises(releases.ReleaseError, match="missing"):
        releases.verify_release(path)
    shutil.rmtree(dataset / "runtime/corpus-releases")
    with pytest.raises(releases.ReleaseError, match="manifest alone"):
        releases.verify_release(path)


def test_changed_card_cannot_overwrite_existing_release(dataset):
    path, original = freeze(dataset)
    unchanged_bytes = path.read_bytes()
    cards = yaml.safe_load((dataset / "cards/cards.yaml").read_text())
    cards[0]["text"] += " A changed team rule."
    (dataset / "cards/cards.yaml").write_text(yaml.safe_dump(cards))
    with pytest.raises(releases.ReleaseError, match="NEW release ID"):
        releases.freeze_release(release_id="fixture-v1", data_dir=dataset)
    assert path.read_bytes() == unchanged_bytes
    assert releases.verify_release(path)["manifest"] == original
    other_path, other = freeze(dataset, "fixture-v2")
    assert other["release_digest"] != original["release_digest"]
    assert releases.verify_release(other_path)["manifest"] == other


def test_mixed_versions_and_changed_inventory_fail_before_freeze(dataset):
    path = dataset / "normalized/HW01.json"
    doc = json.loads(path.read_text())
    doc["corpus_version"] = "another-release"
    path.write_text(json.dumps(doc))
    with pytest.raises(releases.ReleaseError, match="Mixed"):
        freeze(dataset)
    assert not (dataset / "runtime").exists()
    doc["corpus_version"] = "test-public-v1"
    doc["title"] = "Stale metadata"
    path.write_text(json.dumps(doc))
    with pytest.raises(releases.ReleaseError, match="inventory"):
        freeze(dataset)


@pytest.mark.parametrize("option", ["inventory_path", "cards_dir"])
def test_explicit_missing_inputs_do_not_fall_back_to_project_assets(dataset, option):
    with pytest.raises(releases.ReleaseError, match="missing"):
        releases.freeze_release(release_id="fixture-v1", data_dir=dataset,
                                **{option: dataset / "explicit-path-does-not-exist"})
    assert not (dataset / "runtime").exists()


def test_manifest_and_chunk_setting_drift_fail(dataset, monkeypatch):
    path, manifest = freeze(dataset)
    changed = deepcopy(manifest)
    changed["spec"]["chunking"]["words_per_chunk"] = 300
    path.write_text(json.dumps(changed))
    with pytest.raises(releases.ReleaseError, match="manifest digest"):
        releases.verify_release(path)
    changed["release_digest"] = releases._sha(releases._canonical(changed["spec"]))
    path.write_text(json.dumps(changed))
    with pytest.raises(releases.ReleaseError, match="chunk settings"):
        releases.verify_release(path)
    path.write_text(json.dumps(manifest))
    real_chunker = releases.chunk_document

    def changed_chunker(*args, **kwargs):
        result = real_chunker(*args, **kwargs)
        result[0]["section"] = "Different extraction behavior"
        return result

    monkeypatch.setattr(releases, "chunk_document", changed_chunker)
    with pytest.raises(releases.ReleaseError, match="chunk identity"):
        releases.verify_release(path)


def test_release_relocates_with_manifest_and_snapshot_tree(dataset, tmp_path):
    path, _ = freeze(dataset)
    copied = tmp_path / "relocated"
    shutil.copytree(dataset, copied)
    assert releases.verify_release(copied / "releases/fixture-v1.json") == releases.verify_release(path)


def test_embedding_override_fails_before_constructing_service(dataset, monkeypatch):
    path, _ = freeze(dataset)
    monkeypatch.setenv("EMBEDDING_REVISION", "0" * 40)
    calls = []
    monkeypatch.setattr(releases, "RetrievalService", lambda *a, **k: calls.append(True))
    with pytest.raises(releases.ReleaseError, match="embedding model/revision"):
        releases.replay_release(path, database_url="sqlite:///:memory:")
    assert not calls


def test_release_queries_do_not_mix_legacy_other_releases_or_private_writes(dataset):
    path_a, manifest_a = freeze(dataset, "release-a")
    path_b, manifest_b = freeze(dataset, "release-b")
    assert manifest_a["release_digest"] == manifest_b["release_digest"]
    url = f"sqlite:///{dataset / 'runtime/index.sqlite'}"
    service_a, summary = releases.replay_release(path_a, database_url=url, demo=True)
    service_b, _ = releases.replay_release(path_b, database_url=url, demo=True)
    first_a = service_a.search("prototype", "shared_knowledge", top_k=1)
    first_b = service_b.search("prototype", "shared_knowledge", top_k=1)
    assert first_a[0]["chunk_id"] != first_b[0]["chunk_id"]
    assert first_a[0]["corpus_release_id"] == "release-a"
    assert summary["runtime"]["corpus_release_digest"] == manifest_a["release_digest"]
    legacy = RetrievalService(url, "hash", dataset)
    assert legacy.search("prototype", "shared_knowledge") == []
    legacy.ingest_documents([{"source_id": "HW01", "scope": "shared_knowledge", "text": "prototype"}])
    assert len(legacy.search("prototype", "shared_knowledge")) == 1
    assert service_a.search("prototype", "shared_knowledge", top_k=1) == first_a
    assert service_a.search("prototype", "shared_knowledge", top_k=1, corpus_release_id="release-b") == first_b
    assert service_a.search("prototype", "shared_knowledge", corpus_release_id="missing") == []
    service_a.ingest_private("alice", "Alice prototype secret")
    service_a.ingest_private("bob", "Bob prototype secret")
    assert len(service_a.search("prototype", "venture_private", session_id="alice")) == 1
    assert "Alice" in service_a.search("prototype", "venture_private", session_id="alice")[0]["text"]
    with pytest.raises(ValueError, match="do not apply"):
        service_a.search("prototype", "venture_private", session_id="alice", corpus_release_id="release-a")
    with pytest.raises(ValueError, match="different content"):
        service_a.ingest_documents([], corpus_release_id="release-a", corpus_release_digest="f" * 64)
    assert service_a.search("prototype", "shared_knowledge", top_k=1) == first_a
    rows_before = service_a._db.execute("SELECT COUNT(*) FROM retrieval_chunks").fetchone()[0]
    replayed, _ = releases.replay_release(path_a, database_url=url, demo=True)
    assert replayed.search("prototype", "shared_knowledge", top_k=1) == first_a
    assert service_b.search("prototype", "shared_knowledge", top_k=1) == first_b
    assert len(legacy.search("prototype", "shared_knowledge")) == 1
    assert "Alice" in replayed.search("prototype", "venture_private", session_id="alice")[0]["text"]
    assert "Bob" in replayed.search("prototype", "venture_private", session_id="bob")[0]["text"]
    assert replayed._db.execute("SELECT COUNT(*) FROM retrieval_chunks").fetchone()[0] == rows_before


def test_symlink_snapshot_and_manifest_path_traversal_rejected(dataset, tmp_path):
    path, manifest = freeze(dataset)
    target = dataset / "runtime/corpus-releases/fixture-v1/raw/HW01.html"
    target.unlink()
    outside = tmp_path / "outside.html"
    outside.write_text("outside")
    target.symlink_to(outside)
    with pytest.raises(releases.ReleaseError, match="Symlink"):
        releases.verify_release(path)
    manifest["spec"]["files"][0]["path"] = "../../outside.html"
    manifest["release_digest"] = releases._sha(releases._canonical(manifest["spec"]))
    path.write_text(json.dumps(manifest))
    with pytest.raises(releases.ReleaseError, match="Unsafe path"):
        releases.verify_release(path)


@pytest.fixture
def rag_demo():
    spec = importlib.util.spec_from_file_location("rag_demo_review", Path(__file__).parents[1] / "scripts/rag_demo.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rag_demo_full_queries_and_no_database_secret_in_artifact(dataset, tmp_path, rag_demo, monkeypatch):
    path, _ = freeze(dataset)
    service, summary = releases.replay_release(path, database_url="sqlite:///:memory:", demo=True)
    secret_url = "postgresql://private-user:private-password@private-host/private-db"
    monkeypatch.setattr(rag_demo, "replay_release", lambda *a, **k: (service, summary))
    output = tmp_path / "rag.json"
    result = rag_demo.run_from_release(release=path, database_url=secret_url, output=output, demo=True)
    assert result["passed"] and len(result["queries"]) == 3
    assert all(q["chunks"] and q["filters"]["corpus_release_id"] == "fixture-v1" for q in result["queries"])
    assert all(c["text"] and c["url"] and c["content_hash"] for q in result["queries"] for c in q["chunks"])
    assert result["paid_llm_calls"] == 0
    assert "private-password" not in output.read_text() and "private-host" not in output.read_text()
    assert secret_url not in json.dumps(result)
    with pytest.raises(releases.ReleaseError, match="already exists"):
        rag_demo.run_from_release(release=path, database_url=secret_url, output=output, demo=True)


def test_rag_demo_rejects_empty_context_and_sanitizes_driver_errors(dataset, tmp_path, rag_demo, monkeypatch, capsys):
    path, _ = freeze(dataset)
    service, _ = releases.replay_release(path, database_url="sqlite:///:memory:", demo=True)
    with pytest.raises(releases.ReleaseError, match="no actual original"):
        rag_demo.run_demo(service, queries=[{"name": "empty", "query": "prototype", "filters": {
            "scope": "shared_knowledge", "allowed_source_ids": ["not-in-release"], "top_k": 3}}])
    secret = "postgresql://user:secretpassword@host/db"

    def fail(*args, **kwargs):
        raise RuntimeError(secret)

    monkeypatch.setattr(rag_demo, "replay_release", fail)
    output = tmp_path / "failure.json"
    assert rag_demo.main(["--release", str(path), "--database-url", secret, "--output", str(output)]) == 2
    assert "secretpassword" not in capsys.readouterr().out
    assert not output.exists()

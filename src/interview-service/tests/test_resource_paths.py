import io
import json

import pytest
import yaml

from interviewer.ingest import collect_sources
from interviewer.paths import corpus_cards_path, source_inventory_path
from interviewer.retrieval import RetrievalService


def write_inputs(base, label):
    base.mkdir(parents=True, exist_ok=True)
    (base / "sources.yaml").write_text(yaml.safe_dump({
        "corpus_version": label,
        "sources": [{"source_id": label, "title": label,
                     "url": f"https://example.org/{label}", "scope": "shared_knowledge"}],
    }))
    (base / "cards").mkdir()
    (base / "cards/operational.yaml").write_text(yaml.safe_dump([{
        "source_id": f"CARD_{label}", "title": label, "scope": "shared_knowledge",
        "text": f"Customer prototype evidence from {label}", "original_or_derived": "derived",
    }]))
    return base


@pytest.mark.parametrize("use_environment", [False, True])
def test_resource_precedence_external_and_explicit_compatibility(tmp_path, monkeypatch, use_environment):
    root = tmp_path / "component"
    canonical = write_inputs(root / "resources/corpus", "canonical")
    legacy = write_inputs(root / "data", "legacy")
    external = write_inputs(tmp_path / "external", "external")
    override = write_inputs(tmp_path / "override", "override")
    monkeypatch.delenv("INTERVIEWER_DATA_DIR", raising=False)
    monkeypatch.setenv("INTERVIEWER_ROOT", str(root if use_environment else tmp_path / "wrong"))
    monkeypatch.chdir(tmp_path)
    options = {} if use_environment else {"root": root}
    assert source_inventory_path(**options) == canonical / "sources.yaml"
    assert corpus_cards_path(data_dir=legacy, **options) == canonical / "cards"
    if use_environment:
        monkeypatch.setenv("INTERVIEWER_DATA_DIR", str(external))
        external_options = options
    else:
        external_options = {**options, "data_dir": external}
    assert source_inventory_path(**external_options) == external / "sources.yaml"
    assert corpus_cards_path(**external_options) == external / "cards"
    assert source_inventory_path(override / "sources.yaml", **external_options) == override / "sources.yaml"
    assert corpus_cards_path(override / "cards", **external_options) == override / "cards"
    # A separate writable directory can omit bundled inputs and use canonical assets.
    assert corpus_cards_path(data_dir=tmp_path / "empty", **options) == canonical / "cards"
    assert source_inventory_path(data_dir=tmp_path / "empty", **options) == canonical / "sources.yaml"


def test_legacy_root_without_resources_still_indexes_cards(tmp_path, monkeypatch):
    root = tmp_path / "legacy-component"
    legacy = write_inputs(root / "data", "legacy")
    monkeypatch.delenv("INTERVIEWER_DATA_DIR", raising=False)
    assert source_inventory_path(root=root) == legacy / "sources.yaml"
    service = RetrievalService("sqlite:///:memory:", root=root)
    assert service.ingest_cards()["documents"] == 1
    assert service.search("customer prototype", "shared_knowledge")[0]["source_id"] == "CARD_legacy"


def test_retrieval_external_cards_and_explicit_override_are_used(tmp_path):
    root = tmp_path / "component"
    write_inputs(root / "resources/corpus", "canonical")
    external = write_inputs(tmp_path / "external", "external")
    override = write_inputs(tmp_path / "override", "override")
    service = RetrievalService("sqlite:///:memory:", data_dir=external, root=root)
    service.ingest_cards()
    assert service.search("customer prototype", "shared_knowledge")[0]["source_id"] == "CARD_external"
    service.ingest_cards(override / "cards")
    assert {chunk["source_id"] for chunk in service.search("customer prototype", "shared_knowledge")} == {
        "CARD_external", "CARD_override",
    }
    with pytest.raises(FileNotFoundError, match="Explicit cards"):
        service.ingest_cards(tmp_path / "missing")


@pytest.mark.parametrize("selection", ["canonical", "external", "explicit"])
def test_collection_uses_selected_inventory_and_separate_output(tmp_path, monkeypatch, selection):
    root = tmp_path / "component"
    canonical = write_inputs(root / "resources/corpus", "canonical")
    write_inputs(root / "data", "stale")
    external = write_inputs(tmp_path / "external", "external")
    override = write_inputs(tmp_path / "override", "explicit")
    monkeypatch.setenv("INTERVIEWER_ROOT", str(tmp_path / "wrong-root"))
    monkeypatch.delenv("INTERVIEWER_DATA_DIR", raising=False)
    requested = []

    def response(request, **kwargs):
        requested.append(request.full_url)
        body = "A customer prototype reveals repeated workflow needs and customer evidence. " * 30
        stream = io.BytesIO(f"<main><h1>Evidence</h1><p>{body}</p></main>".encode())
        stream.status, stream.url = 200, request.full_url
        return stream

    monkeypatch.setattr("interviewer.ingest.urllib.request.urlopen", response)
    writable = root / "data" if selection == "canonical" else external
    inventory = override / "sources.yaml" if selection == "explicit" else None
    manifest = collect_sources(writable, inventory, root=root)
    assert manifest["successful_sources"] == 1
    assert requested == [f"https://example.org/{selection}"]
    document = json.loads((writable / f"normalized/{selection}.json").read_text())
    assert document["corpus_version"] == selection
    assert (writable / f"raw/{selection}.html").is_file()
    assert not (canonical / "normalized").exists()
    with pytest.raises(FileNotFoundError):
        collect_sources(writable, tmp_path / "missing.yaml", root=root)
    assert len(requested) == 1

import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import pytest

from interviewer.contrast_demo import (
    APPLICATION,
    BRANCHES,
    ContrastDemoError,
    run_contrast_demo,
)
from interviewer.models import CreateSession


def test_actual_followups_distinguish_adequacy_from_support(controller):
    result = run_contrast_demo(controller)
    assert result["passed"] and all(result["checks"].values())
    assert result["paid_llm_calls"] == 0
    branches = {row["id"]: row for row in result["branches"]}
    compared = result["compared_target_id"]
    for name in ("positive", "adverse"):
        row = branches[name]
        saved = controller.store.get(row["session_id"])
        assert row["next_question"] == saved["pending_question"]
        assert row["target_disposition"] == "closed_for_now"
        assert row["coverage"] == "addressed" and not row["remaining_gaps"]
        assert row["next_question"]["inquiry_target_id"] != compared
    ambiguous = branches["ambiguous"]
    assert ambiguous["target_disposition"] == "active"
    assert ambiguous["coverage"] == "partial" and ambiguous["remaining_gaps"]
    assert ambiguous["next_question"]["inquiry_target_id"] == compared
    assert ambiguous["next_question"]["text"] != branches["positive"]["next_question"]["text"]
    assert ambiguous["assessment"]["evidence_supplied"] == "assertion_only"
    for name, status in (("positive", "supported"), ("adverse", "challenged")):
        condition = next(c for c in branches[name]["condition_findings"]
                         if c["canonical_key"] == "repeatable_delivery")
        assert condition["status"] == status


def test_branches_copy_complete_baseline_ids_and_history_without_repreparing(controller):
    result = run_contrast_demo(controller)
    source_id = result["baseline"]["session_id"]
    source_history = controller.store.history(source_id)
    source_before = deepcopy(source_history)
    source = source_history[-1]
    assert source["application"] == APPLICATION
    assert source["revision"] == result["baseline"]["revision"]
    assert not any(turn["role"] == "founder" for turn in source["transcript"])
    for row in result["branches"]:
        history = controller.store.history(row["session_id"])
        assert [state["revision"] for state in history] == list(range(row["after_revision"] + 1))
        common = history[source["revision"]]
        assert common["venture"] == source["venture"]
        assert common["plan"] == source["plan"]
        assert common["decisions"] == source["decisions"]
        assert common["transcript"] == source["transcript"]
        assert common["pending_question"] == source["pending_question"]
        assert common["snapshot_hashes"] == source["snapshot_hashes"]
        assert common["max_turns"] == source["max_turns"]
        assert common["clock_mode"] == source["clock_mode"] == "untimed"
        assert common["model_calls"] == source["model_calls"]
        assert common["demo_lineage"]["source_session_id"] == source_id
        assert common["evaluations"]["pre_interview"]["session_id"] == row["session_id"]
        assert common["evaluations"]["pre_interview"]["questions"] == source["evaluations"]["pre_interview"]["questions"]
        assert row["baseline_fingerprint"] == result["baseline"]["baseline_fingerprint"]
        graph = controller.graph(row["session_id"], result["baseline"]["prepared_revision"])
        assert graph["session_id"] == row["session_id"]
        assert graph["as_of_revision"] == result["baseline"]["prepared_revision"]
        assert controller.explain(row["session_id"], "question", row["next_question"]["question_id"])
    assert controller.store.history(source_id) == source_before


def test_correction_is_a_two_answer_sequence_with_real_supersession(controller):
    result = run_contrast_demo(controller)
    branch = next(row for row in result["branches"] if row["id"] == "correction")
    assert branch["kind"] == "correction_sequence"
    assert branch["preceding_answers"] == [BRANCHES[0]["answer"]]
    assert branch["before_revision"] > branch["baseline_revision"]
    history = controller.store.history(branch["session_id"])
    before = history[branch["before_revision"]]
    after = history[branch["after_revision"]]
    target_id = result["compared_target_id"]
    assert next(t for t in before["plan"]["targets"] if t["target_id"] == target_id)["disposition"] == "closed_for_now"
    assert next(t for t in after["plan"]["targets"] if t["target_id"] == target_id)["disposition"] == "active"
    original = next(c for c in before["venture"]["claims"] if c["source_type"] == "interview")
    assert original in after["venture"]["claims"]
    correction = next(c for c in after["venture"]["claims"] if original["claim_id"] in c["supersedes"])
    assert correction["quote"] == branch["answer"]
    answers = [t["text"] for t in after["transcript"] if t["role"] == "founder"]
    assert answers == branch["preceding_answers"] + [branch["answer"]]
    assert branch["next_question"]["inquiry_target_id"] == target_id


def test_private_indices_and_unrelated_user_session_remain_isolated(controller):
    unrelated = controller.create(CreateSession(
        application="Our industrial workflow contains confidential unrelated company material ZXQ-9281.",
        clock_mode="untimed",
    ))
    original_history = controller.store.history(unrelated["session_id"])
    public_before = controller.retrieval.search("reusable connector effort", scope="shared_knowledge", top_k=50)
    result = run_contrast_demo(controller)
    assert controller.store.history(unrelated["session_id"]) == original_history
    assert controller.retrieval.search("reusable connector effort", scope="shared_knowledge", top_k=50) == public_before
    assert "ZXQ-9281" not in json.dumps(result)
    owners = [result["baseline"]["session_id"], *(row["session_id"] for row in result["branches"])]
    chunk_sets = []
    for owner in owners:
        state = controller.store.get(owner)
        chunks = controller.retrieval.search("connector engineering calendar bespoke", scope="venture_private", session_id=owner, top_k=50)
        assert chunks and {chunk["session_id"] for chunk in chunks} == {owner}
        expected_sources = {"application"} | {t["turn_id"] for t in state["transcript"] if t["role"] == "founder"}
        assert {chunk["source_id"] for chunk in chunks} == expected_sources
        assert all("ZXQ-9281" not in chunk["text"] for chunk in chunks)
        chunk_sets.append({chunk["chunk_id"] for chunk in chunks})
    assert sum(map(len, chunk_sets)) == len(set().union(*chunk_sets))


def test_live_rejected_before_mutation_and_custom_provider_never_called(controller, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("The demonstration must not call the caller's provider or mutate live storage")

    original_create = controller.store.create
    monkeypatch.setattr(controller.store, "create", forbidden)
    controller.mode = "live"
    with pytest.raises(ContrastDemoError, match="only in demo"):
        run_contrast_demo(controller)
    controller.mode = "demo"
    monkeypatch.setattr(controller.store, "create", original_create)
    controller.provider_factory = forbidden
    result = run_contrast_demo(controller)
    assert result["checks"]["scripted_provider_only"]


def test_rejects_private_context_before_cloning_branches(controller, monkeypatch):
    monkeypatch.setattr(controller.retrieval, "search", lambda *args, **kwargs: [{
        "chunk_id": "private_chunk_wrong_owner", "source_id": "private_source",
        "scope": "venture_private", "session_id": "another_owner", "text": "Private text.",
    }])
    creates = []
    original_create = controller.store.create

    def tracked_create(state):
        creates.append(state["session_id"])
        return original_create(state)

    monkeypatch.setattr(controller.store, "create", tracked_create)
    with pytest.raises(ContrastDemoError, match="cannot clone retrieved private"):
        run_contrast_demo(controller)
    assert len(creates) == 1


@pytest.fixture
def script():
    spec = importlib.util.spec_from_file_location("contrast_demo_script_test", Path(__file__).parents[1] / "scripts/contrast_demo.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_script_reuses_retrieval_and_refuses_overwrite_or_symlinks(script, controller, tmp_path):
    output = tmp_path / "demo.json"
    result = script.run(output, retrieval=controller.retrieval, database_url=f"sqlite:///{tmp_path}/branches.sqlite")
    assert result["passed"] and json.loads(output.read_text())["demo_id"] == result["demo_id"]
    before = output.read_bytes()
    with pytest.raises(ContrastDemoError, match="already exists"):
        script.run(output, retrieval=controller.retrieval)
    assert output.read_bytes() == before
    link = tmp_path / "link.json"
    link.symlink_to(output)
    with pytest.raises(ContrastDemoError, match="symlink"):
        script.run(link, retrieval=controller.retrieval, overwrite=True)


def test_script_release_uses_real_embeddings_unless_explicit_demo(script, controller, tmp_path, monkeypatch):
    options = []

    def build(**kwargs):
        options.append(kwargs)
        return controller

    monkeypatch.setattr(script, "build_controller", build)
    monkeypatch.setattr(script, "run_contrast_demo", lambda ctl: {"passed": True})
    release = tmp_path / "data/releases/test.json"
    script.run(tmp_path / "real.json", release=release)
    script.run(tmp_path / "hash.json", release=release, demo=True)
    assert options[0]["embedding_backend"] == "sentence_transformers"
    assert options[1]["embedding_backend"] == "hash"
    assert all(option["mode"] == "demo" for option in options)
    assert options[0]["data_dir"] == tmp_path / "data"


def test_script_sanitizes_backend_credentials(script, monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise RuntimeError("postgresql://user:secret-needle@private-host/database")

    monkeypatch.setattr(script, "run", fail)
    assert script.main([]) == 2
    output = capsys.readouterr().out
    assert "secret-needle" not in output and "private-host" not in output

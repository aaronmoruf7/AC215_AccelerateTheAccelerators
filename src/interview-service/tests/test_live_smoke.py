"""Smoke-verification tests use scripted/fake controllers, never a paid API."""

import importlib.util
import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def smoke():
    path = Path(__file__).parents[1] / "scripts/live_smoke.py"
    specification = importlib.util.spec_from_file_location("live_smoke_test_module", path)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


class FakeLiveController:
    """Wrap only the local scripted fixture; project explicitly fake live metadata.

    This tests the verifier's branches and schema handling. It is not evidence
    of live execution and is never used by the runnable smoke script itself.
    """

    def __init__(self, scripted, mutate=None):
        self.scripted = scripted
        self.store = scripted.store
        self.mode = "live"
        self.config = SimpleNamespace(
            runtime={
                "provider": "google_vertex",
                "updater_model": "fake-gemini",
                "planner_model": "fake-gemini",
            }
        )
        self.retrieval = SimpleNamespace(
            info={
                "engine": "fake_test_only",
                "mode": "sentence_transformers",
                "embedding_model": "fake-embedding@revision",
                "dimension": 384,
            }
        )
        self.events = []
        self.mutate = mutate

    def project(self, value, operation):
        state = deepcopy(value)
        state["mode"] = "live"
        state["runtime_snapshot"].update(self.config.runtime)
        state["retrieval_snapshot"] = deepcopy(self.retrieval.info)
        for call in state["model_calls"]:
            call.update(provider="google_vertex", mode="live", model="fake-gemini")
        for key in ("pre_interview", "post_interview"):
            if state["evaluations"].get(key):
                state["evaluations"][key]["mode"] = "live"
        if state.get("report"):
            state["report"].update(
                mode="live",
                evaluations=deepcopy(state["evaluations"]),
                model_calls=deepcopy(state["model_calls"]),
            )
        state["lookups"].append(
            {
                "route": "retrieve_program",
                "query": "Synthetic verifier fixture",
                "chunks": [
                    {
                        "chunk_id": "fixture-original",
                        "source_id": "FIXTURE_SOURCE",
                        "scope": "program_guidance",
                        "original_or_derived": "original",
                        "text": "Synthetic source text for this test only.",
                        "url": "https://example.com/synthetic-test-fixture",
                        "test_fixture": True,
                    }
                ],
            }
        )
        if self.mutate:
            self.mutate(state, operation)
        return state

    def create(self, request):
        self.events.append("create")
        return self.project(self.scripted.create(request), "create")

    def start(self, sid, revision):
        self.events.append("start")
        return self.project(self.scripted.start(sid, revision), "start")

    def answer(self, sid, request):
        self.events.append("answer")
        return self.project(self.scripted.answer(sid, request), "answer")

    def finish(self, sid, revision):
        self.events.append("finish")
        return self.project(self.scripted.finish(sid, revision), "finish")

    def get(self, sid):
        self.events.append("get")
        return self.project(self.scripted.get(sid), "get")

    def graph(self, *args, **kwargs):
        return self.scripted.graph(*args, **kwargs)

    def evolution(self, *args, **kwargs):
        return self.scripted.evolution(*args, **kwargs)

    def explain(self, *args, **kwargs):
        return self.scripted.explain(*args, **kwargs)

    def evaluations(self, *args, **kwargs):
        return self.scripted.evaluations(*args, **kwargs)


def test_complete_smoke_explicitly_finishes_and_verifies_saved_evaluations(smoke, controller):
    fake = FakeLiveController(controller)
    artifact = smoke.run_live_smoke(fake)
    assert artifact["passed"], {
        key: value for key, value in artifact["checks"].items() if not value
    }
    assert fake.events == ["create", "start", "answer", "finish", "get"]
    assert artifact["session"]["status"] == "finished"
    assert all(isinstance(value, bool) for value in artifact["checks"].values())
    assert artifact["public_original_chunk_ids"] == ["fixture-original"]
    assert artifact["session"]["report"]["evaluations"]["post_interview"]
    assert artifact["read_verification"]["passed"]
    assert all(artifact["read_verification"]["checks"].values())
    interaction = artifact["interaction"]
    assert interaction["answer_alignment"] == "not_evaluated"
    assert interaction["synthetic_answer"] == smoke.ANSWER
    assert interaction["opening_question"]["inquiry_target_id"] == interaction["opening_target"]["target_id"]
    assert interaction["resolution_contract"] == interaction["opening_target"]["resolution_contract"]
    assert interaction["reported_responsiveness"] == ["addressed"]
    assert interaction["recorded_assessments"][0]["question_id"] == interaction["opening_question"]["question_id"]


def test_scripted_demo_cannot_be_reported_as_successful_live_verification(smoke, controller):
    artifact = smoke.run_live_smoke(controller)
    assert artifact["passed"] is False
    assert artifact["checks"]["live_mode"] is False
    assert artifact["checks"]["real_embeddings"] is False
    assert artifact["checks"]["configured_live_models_used"] is False
    assert artifact["session"]["status"] == "finished"


@pytest.mark.parametrize("failure_stage", ["create", "answer"])
def test_failed_stage_is_preserved_and_never_force_finished(smoke, controller, failure_stage):
    def fail(state, operation):
        if operation == failure_stage:
            state.update(status="error", error="Synthetic failure", recovery_stage="update")
            state["model_calls"].append({"stage": "update", "status": "failed", "mode": "live"})

    fake = FakeLiveController(controller, fail)
    artifact = smoke.run_live_smoke(fake)
    assert artifact["passed"] is False
    assert artifact["session"]["status"] == "error"
    assert "finish" not in fake.events
    assert artifact["checks"]["no_failed_calls"] is False


def test_early_finish_without_answer_cannot_pass(smoke, controller):
    def early_finish(state, operation):
        if operation == "create":
            state["status"] = "finished"

    fake = FakeLiveController(controller, early_finish)
    artifact = smoke.run_live_smoke(fake)
    assert artifact["passed"] is False
    assert artifact["checks"]["finished"] is True
    assert artifact["checks"]["synthetic_answer_recorded"] is False
    assert fake.events == ["create"]


@pytest.mark.parametrize(
    "broken,check",
    [
        ("provider", "configured_live_models_used"),
        ("model", "configured_live_models_used"),
        ("public_source", "public_original_retrieved"),
        ("derived_source", "public_original_retrieved"),
        ("report", "report_present"),
        ("post", "pre_post_evaluations_valid"),
        ("comparison", "comparison_matches_snapshots"),
        ("baseline", "pre_evaluation_frozen"),
        ("unassessed", "no_unassessed_answers"),
        ("failed_call", "no_failed_calls"),
        ("rejected_proposal", "no_failed_calls"),
        ("pending_proposal", "no_failed_calls"),
    ],
)
def test_missing_or_misleading_success_evidence_fails(smoke, controller, broken, check):
    def break_evidence(state, operation):
        if operation not in {"finish", "get"}:
            return
        if broken == "provider":
            state["model_calls"][0]["provider"] = "scripted_demo"
        elif broken == "model":
            state["model_calls"][0]["model"] = "wrong-model"
        elif broken == "public_source":
            state["lookups"] = []
        elif broken == "derived_source":
            for lookup in state["lookups"]:
                for chunk in lookup.get("chunks", []):
                    chunk["original_or_derived"] = "derived"
        elif broken == "report":
            state["report"] = None
        elif broken == "post":
            state["evaluations"]["post_interview"] = None
        elif broken == "comparison":
            state["evaluations"]["comparison"]["summary"] = "Incorrect fabricated comparison"
        elif broken == "baseline":
            state["evaluations"]["pre_interview"]["summary"]["established"].append(
                "Later interpretation inserted into baseline"
            )
        elif broken == "unassessed":
            state["transcript"].append(
                {"turn_id": "unassessed", "role": "founder", "text": "Unassessed text"}
            )
        elif broken == "failed_call":
            state["model_calls"].append({"stage": "plan", "status": "failed", "mode": "live"})
        elif broken in {"rejected_proposal", "pending_proposal"}:
            state["model_calls"][0]["proposal_status"] = (
                "rejected" if broken == "rejected_proposal" else "pending_validation"
            )

    artifact = smoke.run_live_smoke(FakeLiveController(controller, break_evidence))
    assert artifact["passed"] is False
    assert artifact["checks"][check] is False


@pytest.mark.parametrize(
    "provider,missing",
    [
        ("openai", "OPENAI_API_KEY"),
        ("google_vertex", "GOOGLE_CLOUD_PROJECT"),
        ("google_vertex", "DATABASE_URL"),
    ],
)
def test_cli_missing_prerequisites_fail_before_controller_or_any_model_call(
    smoke, monkeypatch, tmp_path, capsys, provider, missing
):
    runtime = {
        "provider": provider,
        "google_project_id": None if missing == "GOOGLE_CLOUD_PROJECT" else "fixture-project",
    }
    monkeypatch.setattr(smoke, "Configuration", lambda: SimpleNamespace(runtime=runtime))
    monkeypatch.delenv(missing, raising=False)
    if missing != "DATABASE_URL":
        monkeypatch.setenv("DATABASE_URL", "sqlite:///unused-test.sqlite")

    def forbidden(**_):
        raise AssertionError("Preflight must not build a controller")

    monkeypatch.setattr(smoke, "build_controller", forbidden)
    output = tmp_path / "blocked.json"
    assert smoke.main(["--output", str(output)]) == 2
    assert missing in capsys.readouterr().out
    assert not output.exists()


def test_cli_passes_release_data_directory_and_writes_explicit_artifact(
    smoke, controller, monkeypatch, tmp_path
):
    fake = FakeLiveController(controller)
    monkeypatch.setattr(
        smoke,
        "Configuration",
        lambda: SimpleNamespace(
            runtime={"provider": "google_vertex", "google_project_id": "fixture-project"}
        ),
    )
    monkeypatch.setenv("DATABASE_URL", "sqlite:///unused-test.sqlite")
    options = []
    monkeypatch.setattr(smoke, "build_controller", lambda **kwargs: options.append(kwargs) or fake)
    release, data, output = (
        tmp_path / "release.json",
        tmp_path / "data",
        tmp_path / "nested" / "smoke.json",
    )
    assert (
        smoke.main(["--output", str(output), "--release", str(release), "--data-dir", str(data)])
        == 0
    )
    assert options == [
        {
            "mode": "live",
            "embedding_backend": "sentence_transformers",
            "database_url": "sqlite:///unused-test.sqlite",
            "data_dir": data,
            "corpus_release": release,
        }
    ]
    artifact = json.loads(output.read_text())
    assert artifact["passed"] and artifact["session"]["status"] == "finished"


def test_cli_setup_failure_is_nonzero_and_does_not_expose_exception_secrets(
    smoke, monkeypatch, tmp_path
):
    monkeypatch.setattr(
        smoke,
        "Configuration",
        lambda: SimpleNamespace(
            runtime={"provider": "google_vertex", "google_project_id": "fixture-project"}
        ),
    )
    monkeypatch.setenv("DATABASE_URL", "sqlite:///unused-test.sqlite")

    def fail(**_):
        raise RuntimeError("secret-connection-password")

    monkeypatch.setattr(smoke, "build_controller", fail)
    output = tmp_path / "failed.json"
    assert smoke.main(["--output", str(output)]) == 1
    artifact = json.loads(output.read_text())
    assert artifact["passed"] is False
    assert artifact["failure"] == {"stage": "setup", "error_type": "RuntimeError"}
    assert "secret-connection-password" not in output.read_text()


@pytest.mark.parametrize("overwrite", [False, True])
def test_cli_never_writes_through_output_symlink(smoke, monkeypatch, tmp_path, overwrite):
    target = tmp_path / "existing.json"
    target.write_text("Previous evidence")
    link = tmp_path / "linked.json"
    link.symlink_to(target)
    monkeypatch.setattr(smoke, "Configuration", lambda: pytest.fail("No setup before output validation"))
    assert smoke.main(["--output", str(link), *(["--overwrite"] if overwrite else [])]) == 2
    assert target.read_text() == "Previous evidence"


def test_cli_existing_output_requires_explicit_overwrite_before_any_setup(smoke, monkeypatch, tmp_path):
    output = tmp_path / "previous.json"
    output.write_text("Previous successful run")
    monkeypatch.setattr(smoke, "Configuration", lambda: pytest.fail("No setup before output validation"))
    assert smoke.main(["--output", str(output)]) == 2
    assert output.read_text() == "Previous successful run"


def test_cli_explicit_overwrite_replaces_an_ordinary_file(smoke, controller, monkeypatch, tmp_path):
    fake = FakeLiveController(controller)
    output = tmp_path / "previous.json"
    output.write_text("Previous run")
    monkeypatch.setattr(smoke, "Configuration", lambda: fake.config)
    fake.config.runtime["google_project_id"] = "fixture-project"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///unused-test.sqlite")
    monkeypatch.setattr(smoke, "build_controller", lambda **_: fake)
    assert smoke.main(["--output", str(output), "--overwrite"]) == 0
    assert json.loads(output.read_text())["read_verification"]["passed"]


@pytest.mark.parametrize("broken,check", [
    ("history", "history_complete_and_session_scoped"),
    ("graph", "historical_graph_unchanged"),
    ("evolution", "evolution_uses_exact_boundaries"),
    ("explanation", "explanations_use_saved_evidence"),
    ("read_mutates_state", "reads_preserved_revision_and_model_calls"),
])
def test_saved_view_verification_rejects_misleading_or_mutating_reads(smoke, controller, broken, check):
    fake = FakeLiveController(controller)
    if broken == "history":
        fake.store = SimpleNamespace(
            get=controller.store.get,
            history=lambda sid: controller.store.history(sid)[1:]
            if controller.store.get(sid)["status"] == "finished" else controller.store.history(sid),
        )
    elif broken == "graph":
        def graph(sid, **kwargs):
            result = controller.graph(sid, **kwargs)
            if controller.store.get(sid)["status"] == "finished" and kwargs["revision"] < result["current_revision"]:
                result["nodes"].append({"id": "invented-future-node"})
            return result
        fake.graph = graph
    elif broken == "evolution":
        def evolution(*args, **kwargs):
            result = controller.evolution(*args, **kwargs)
            result["changes"]["baseline_revision"] = 999
            return result
        fake.evolution = evolution
    elif broken == "explanation":
        def explain(sid, kind, *args):
            result = controller.explain(sid, kind, *args)
            if kind == "answer":
                result["claims"].append({"claim_id": "invented", "quote": "Not in archived evidence"})
            return result
        fake.explain = explain
    else:
        def evolution(sid, **kwargs):
            result = controller.evolution(sid, **kwargs)
            state = controller.store.get(sid)
            revision = state["revision"]
            state["revision"] += 1
            state["model_calls"].append({"stage": "unexpected_read_side_effect", "test_fixture": True})
            controller.store.save(state, revision)
            return result
        fake.evolution = evolution
    artifact = smoke.run_live_smoke(fake)
    assert artifact["passed"] is False
    assert artifact["read_verification"]["checks"][check] is False
    assert artifact["checks"]["saved_views_read_only_and_historically_consistent"] is False

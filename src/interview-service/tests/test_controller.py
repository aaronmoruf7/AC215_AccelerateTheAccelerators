from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from interviewer.api import create_app
from interviewer.configuration import digest
from interviewer.controller import InterviewController, project_criteria
from interviewer.models import AnswerRequest, CreateSession, PlanBundle, StatePatch
from interviewer.providers import DemoProvider
from interviewer.state import InvalidProposal, apply_bundle, select_candidate
from interviewer.storage import StorageConflict

APPLICATION = "We build industrial quotation software for machine shops. Calendar deployment fell from six weeks with two staff to two weeks with six staff."


def ready(controller, **kwargs):
    state = controller.create(
        CreateSession(application=APPLICATION, sector="industrial software", **kwargs)
    )
    assert state["status"] == "ready", state["error"]
    assert state["turn_count"] == 0
    return state


def start(controller, **kwargs):
    state = ready(controller, **kwargs)
    state = controller.start(state["session_id"], state["revision"])
    assert state["status"] == "active"
    return state


def answer(controller, state, text, message="test-message-0001", skip=False):
    result = controller.answer(
        state["session_id"],
        AnswerRequest(
            expected_revision=state["revision"], client_message_id=message, answer=text, skip=skip
        ),
    )
    assert result["status"] != "error", result["error"]
    return result


@pytest.mark.parametrize(
    "text,disposition,status",
    [
        (
            "We reused the same connector on three comparable projects. Logged work fell from 80 hours to 20 hours.",
            "closed_for_now",
            "supported",
        ),
        (
            "Every installation remains bespoke and no components have transferred to another customer.",
            "closed_for_now",
            "challenged",
        ),
        (
            "We do not know the effort and cannot supply a concrete reuse example.",
            "parked",
            "unknown",
        ),
    ],
)
def test_three_evidence_branches(controller, text, disposition, status):
    state = start(controller)
    target_id = state["pending_question"]["inquiry_target_id"]
    state = answer(controller, state, text)
    target = next(t for t in state["plan"]["targets"] if t["target_id"] == target_id)
    condition = next(
        c for c in state["venture"]["conditions"] if c["canonical_key"] == "repeatable_delivery"
    )
    assert target["disposition"] == disposition
    assert condition["status"] == status
    assert state["pending_question"]["inquiry_target_id"] != target_id
    assert state["venture"]["claims"][-1]["quote"] == text


def test_correction_preserves_claim_and_reopens(controller):
    state = start(controller)
    target_id = state["pending_question"]["inquiry_target_id"]
    state = answer(
        controller,
        state,
        "We reused the same connector; logged effort fell from 80 hours to 20 hours.",
    )
    original = deepcopy(state["venture"]["claims"][-1])
    state = answer(
        controller,
        state,
        "Correction: the connector was rebuilt for each customer, not reused.",
        "test-message-0002",
    )
    assert original in state["venture"]["claims"]
    assert original["claim_id"] in state["venture"]["claims"][-1]["supersedes"]
    target = next(t for t in state["plan"]["targets"] if t["target_id"] == target_id)
    assert target["disposition"] == "active"
    assert any(t["from"] == "closed_for_now" and t["to"] == "active" for t in state["transitions"])


def test_no_labor_hours_inferred_from_staff_and_calendar(controller):
    state = start(controller)
    state = answer(
        controller,
        state,
        "Delivery took six weeks with two staff before, and two weeks with six staff now.",
    )
    c = next(
        c for c in state["venture"]["conditions"] if c["canonical_key"] == "repeatable_delivery"
    )
    assert c["status"] == "unknown"
    assert not any("hours" in claim["statement"] for claim in state["venture"]["claims"])
    assert state["plan"]["targets"][0]["disposition"] == "active"


def test_hypothetical_reuse_and_unmeasured_hours_do_not_close_at_preparation(controller):
    state = controller.create(
        CreateSession(
            application="We build industrial quotation software. The first deployment took six weeks with two staff; the second took two weeks with six staff. We have not measured total engineering hours. We think reusable process mappings could eventually improve delivery, but this remains a hypothesis.",
            sector="Industrial software",
        )
    )
    assert state["status"] == "ready", state["error"]
    evidence = next(
        t
        for t in state["plan"]["targets"]
        if "Comparable deployments" in t["case_specific_question"]
    )
    assert evidence["disposition"] == "active"
    assert state["prepared_question"]["inquiry_target_id"] == evidence["target_id"]


def test_skip_parks_without_repeating(controller):
    state = start(controller)
    target_id = state["pending_question"]["inquiry_target_id"]
    state = answer(controller, state, "", skip=True)
    target = next(t for t in state["plan"]["targets"] if t["target_id"] == target_id)
    assert target["disposition"] == "parked"
    assert state["pending_question"]["inquiry_target_id"] != target_id


def test_retries_and_stale_requests_do_not_duplicate_answers(controller):
    initial = start(controller)
    request = AnswerRequest(
        expected_revision=initial["revision"],
        client_message_id="idempotent-message",
        answer="We do not know yet.",
    )
    state = controller.answer(initial["session_id"], request)
    repeated = controller.answer(initial["session_id"], request)
    assert state["revision"] == repeated["revision"]
    assert state["turn_count"] == repeated["turn_count"]
    assert len([t for t in state["transcript"] if t["role"] == "founder"]) == 1
    with pytest.raises(StorageConflict):
        controller.answer(
            initial["session_id"], request.model_copy(update={"answer": "Changed text"})
        )
    with pytest.raises(StorageConflict):
        controller.answer(
            initial["session_id"],
            request.model_copy(update={"client_message_id": "new-message-xxxx"}),
        )


def test_clock_starts_on_start_and_expired_pending_answer_is_kept(controller):
    state = ready(controller)
    controller.clock.advance(800)
    state = controller.start(state["session_id"], state["revision"])
    assert controller.timing(state)["elapsed_seconds"] == 0
    controller.clock.advance(605)
    reopened = InterviewController(
        controller.store,
        controller.retrieval,
        controller.config,
        controller.provider_factory,
        clock=controller.clock,
    )
    state = reopened.get(state["session_id"])
    assert state["timing"]["remaining_seconds"] == 0
    state = answer(
        reopened, state, "Every installation remains bespoke and no components have transferred."
    )
    assert state["status"] == "finished"
    assert state["stop_reason"] == "elapsed_target"
    assert state["turn_count"] == 1
    assert state["report"]["timing"]["overrun_seconds"] == 5
    assert state["assessment"] is not None
    assert len(state["model_calls"]) == 3  # initialize, plan, update; no expired planner call


def test_planner_latency_cannot_release_late_question(controller):
    state = start(controller)

    class SlowPlanner(DemoProvider):
        def plan(self, s, passages):
            result = super().plan(s, passages)
            controller.clock.advance(601)
            return result

    controller.provider_factory = lambda mode, runtime: SlowPlanner(runtime)
    state = answer(controller, state, "We do not know the effort yet.")
    assert state["status"] == "finished"
    assert state["turn_count"] == 1
    assert state["stop_reason"] == "elapsed_target"


def test_untimed_and_turn_cap_are_independent(controller):
    state = start(controller, clock_mode="untimed")
    controller.clock.advance(3600)
    state = answer(controller, state, "We do not know yet.")
    assert state["status"] == "active"
    state["max_turns"] = state["turn_count"]
    controller._save(state)
    state = answer(controller, state, "We cannot provide that today.", "test-message-0002")
    assert state["status"] == "finished"
    assert state["stop_reason"] == "turn_limit"
    assert any(t["coverage"] == "unexplored" for t in state["plan"]["targets"])


def test_provider_failure_preserves_completed_update_stage(controller):
    state = start(controller)

    class FailingPlanner(DemoProvider):
        def plan(self, s, passages):
            raise RuntimeError("Synthetic provider outage")

    controller.provider_factory = lambda mode, runtime: FailingPlanner(runtime)
    state = controller.answer(
        state["session_id"],
        AnswerRequest(
            expected_revision=state["revision"],
            client_message_id="failure-retry-test",
            answer="We do not know the effort.",
        ),
    )
    assert state["status"] == "error"
    assert state["recovery_stage"] == "plan"
    claims = deepcopy(state["venture"]["claims"])
    assert len(state["assessments"]) == 1
    controller.provider_factory = lambda mode, runtime: DemoProvider(runtime)
    state = controller.retry(state["session_id"], state["revision"])
    assert state["status"] == "active"
    assert state["venture"]["claims"] == claims
    assert len(state["assessments"]) == 1


def test_snapshot_pinning_and_profile_projection_preserve_facts(controller):
    state = start(controller)
    prior_hash = state["snapshot_hashes"]["profile_snapshot"]
    profile = controller.config.profiles["yc_public_guidance"]
    old_name = profile["name"]
    profile["name"] = "Changed for future sessions"
    assert controller.get(state["session_id"])["profile_snapshot"]["name"] == old_name
    assert ready(controller)["profile_snapshot"]["name"] == "Changed for future sessions"
    canonical_hash = digest(state["venture"])
    generic = project_criteria(state, controller.config.profiles["generic_accelerator_demo"])
    assert all(c["criterion_id"].startswith("generic_") for c in generic)
    assert digest(state["venture"]) == canonical_hash
    assert state["snapshot_hashes"]["profile_snapshot"] == prior_hash


def test_profile_priority_changes_selection_with_same_candidates(controller):
    state = start(controller)
    candidates = deepcopy(state["decisions"][-1]["candidates"])
    for c in candidates:
        c.update(
            mandate_relevance=2,
            discrimination=2,
            answerability=2,
            burden=1,
            repeat_justification="Fixed candidate comparison",
        )
    first = select_candidate(candidates, state, None)
    desired = next(c for c in candidates if c["inquiry_target_id"] != first["inquiry_target_id"])
    priorities = state["profile_snapshot"]["question_priority_policy"]["criterion_order"]
    chosen = desired["criterion_ids"][0]
    state["profile_snapshot"]["question_priority_policy"]["criterion_order"] = [chosen] + [
        x for x in priorities if x != chosen
    ]
    second = select_candidate(candidates, state, None)
    assert first["candidate_id"] != second["candidate_id"]


def test_guidance_cannot_become_company_evidence(controller):
    state = ready(controller)
    from interviewer.models import ContextNode, GraphEdge

    bundle = PlanBundle(
        context_nodes=[
            ContextNode(
                node_id="new:badnode",
                kind="concept",
                text="General guidance",
                source_chunk_ids=[],
                basis="model_inference",
                applicability="general",
                qualification="inference",
            )
        ],
        context_edges=[
            GraphEdge(
                edge_id="new:badedge",
                relation="supports",
                source_id="new:badnode",
                target_id=state["venture"]["conditions"][0]["condition_id"],
            )
        ],
    )
    with pytest.raises(InvalidProposal, match="guidance cannot support"):
        apply_bundle(state, bundle, planner=True)


def test_claim_mutation_and_invented_quote_rejected(controller):
    state = ready(controller)
    from interviewer.models import Claim, UpdateBundle

    claim = deepcopy(state["venture"]["claims"][0])
    claim["statement"] = "rewritten"
    with pytest.raises(InvalidProposal, match="immutable"):
        apply_bundle(state, UpdateBundle(patch=StatePatch(claims=[Claim(**claim)])))
    claim.update(claim_id="new:fake", quote="This exact quote was never supplied.")
    with pytest.raises(InvalidProposal, match="exact passage"):
        apply_bundle(state, UpdateBundle(patch=StatePatch(claims=[Claim(**claim)])))


def test_incomplete_contract_cannot_close_and_stale_contract_cannot_ask(controller):
    state = start(controller)
    from interviewer.models import InquiryTarget, UpdateBundle

    target = deepcopy(state["plan"]["targets"][0])
    target.update(
        disposition="closed_for_now",
        disposition_reason="adequately_characterized",
        coverage="addressed",
    )
    with pytest.raises(InvalidProposal, match="cannot satisfy"):
        apply_bundle(state, UpdateBundle(patch=StatePatch(targets=[InquiryTarget(**target)])))
    candidate = deepcopy(state["pending_question"])
    candidate = {k: v for k, v in candidate.items()
                 if k not in {"question_id", "released_at", "decision_id"}}
    candidate["contract_version"] = 99
    with pytest.raises(InvalidProposal, match="stale contract"):
        select_candidate([candidate], state, None)


def test_new_entity_ids_and_projection_changes_are_validated(controller):
    from interviewer.models import Condition, UpdateBundle

    state = ready(controller)
    fake = Condition(
        condition_id="not-server-assigned",
        proposition="A proposed condition",
        canonical_key="new_condition",
    )
    with pytest.raises(InvalidProposal, match="server-assigned"):
        apply_bundle(state, UpdateBundle(patch=StatePatch(conditions=[fake])))
    condition = deepcopy(state["venture"]["conditions"][0])
    condition["interpretation"] = "Changed interpretation without updating the criterion map"
    with pytest.raises(InvalidProposal, match="criterion-map"):
        apply_bundle(state, UpdateBundle(patch=StatePatch(conditions=[Condition(**condition)])))


def test_live_missing_credentials_does_not_fall_back(controller, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    controller.mode = "live"
    state = controller.create(CreateSession(application=APPLICATION))
    assert state["status"] == "error"
    assert state["mode"] == "live"
    assert state["venture"]["claims"] == []
    assert state["model_calls"] == []


def test_fresh_checkout_demo_starts_without_original_snapshots(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/fresh.sqlite")
    monkeypatch.setenv("INTERVIEW_MODE", "demo")
    monkeypatch.setenv("EMBEDDING_BACKEND", "hash")
    # Configuration and cards still come from the installed source tree; no original snapshots are required.
    with TestClient(create_app(data_dir=tmp_path, include_ui=False)) as client:
        health = client.get("/api/health").json()
        assert health["source_snapshots_present"] is False
        state = client.post("/api/sessions", json={"application": APPLICATION}).json()
        assert state["status"] == "ready", state.get("error")


def test_api_prepare_start_answer_finish_trace_and_session_isolation(controller):
    with TestClient(create_app(controller, include_ui=False)) as client:
        assert client.get("/api/health").json()["mode"] == "demo"
        response = client.post("/api/sessions", json={"application": APPLICATION})
        assert response.status_code == 201
        state = response.json()
        sid = state["session_id"]
        state = client.post(
            f"/api/sessions/{sid}/start", json={"expected_revision": state["revision"]}
        ).json()
        assert state["turn_count"] == 1
        state = client.post(
            f"/api/sessions/{sid}/answers",
            json={
                "expected_revision": state["revision"],
                "client_message_id": "api-test-message",
                "answer": "We do not know the effort.",
            },
        ).json()
        assert state["status"] == "active", state["error"]
        state = client.post(
            f"/api/sessions/{sid}/finish", json={"expected_revision": state["revision"]}
        ).json()
        again = client.post(f"/api/sessions/{sid}/finish", json={"expected_revision": 0}).json()
        assert state["revision"] == again["revision"]
        assert state["report"]["stop_reason"] == "explicit_user_request"
        trace = client.get(f"/api/sessions/{sid}/trace").json()
        assert len(trace["revisions"]) >= 5
        assert client.get("/api/sessions/missing").status_code == 404
        another = client.post(
            "/api/sessions",
            json={
                "application": "A different company makes experimental lab equipment for research teams."
            },
        ).json()
        assert all(c["quote"] != APPLICATION for c in another["venture"]["claims"])


class RecordingRetrieval:
    """A core adapter deliberately accepting only the established filter contract."""

    def __init__(self, info=None):
        if info is not None:
            self.info = info
        self.calls = []

    def search(self, query, *, scope, profile_id, allowed_source_ids, session_id, sectors, top_k):
        self.calls.append({"query": query, "scope": scope, "session_id": session_id})
        return []


def retrieval_state(controller, snapshot, route="retrieve_domain"):
    state = ready(controller)
    state["retrieval_snapshot"] = snapshot
    state["knowledge_needs"] = [{
        "route": route, "query": "What evidence distinguishes reusable delivery?",
        "reason": "Check a reusable delivery evidence framework.",
        "target_ids": [], "condition_ids": [],
    }]
    return state


@pytest.mark.parametrize("route", ["retrieve_domain", "retrieve_program"])
@pytest.mark.parametrize("saved,current", [
    ({"corpus_release_id": "a", "corpus_release_digest": "hash-a"},
     {"corpus_release_id": "b", "corpus_release_digest": "hash-b"}),
    ({"corpus_release_id": "a", "corpus_release_digest": "hash-a"},
     {"corpus_release_id": "a", "corpus_release_digest": "different-hash"}),
    ({}, {"corpus_release_id": "a", "corpus_release_digest": "hash-a"}),
    ({"corpus_release_id": "a", "corpus_release_digest": "hash-a"}, {}),
    ({"corpus_release_id": "a", "corpus_release_digest": "hash-a"}, None),
])
def test_public_retrieval_rejects_changed_release_before_search(controller, route, saved, current):
    state = retrieval_state(controller, saved, route)
    before = deepcopy(state)
    retrieval = RecordingRetrieval(current)
    controller.retrieval = retrieval
    with pytest.raises(ValueError, match="Restore the original release"):
        controller._retrieve(state)
    assert retrieval.calls == []
    assert state == before


@pytest.mark.parametrize("snapshot,current", [
    ({"corpus_release_id": "a", "corpus_release_digest": "hash-a"},
     {"corpus_release_id": "a", "corpus_release_digest": "hash-a"}),
    ({}, {}),
    ({}, None),
])
def test_public_retrieval_accepts_pinned_or_legacy_adapter_without_new_kwargs(controller, snapshot, current):
    state = retrieval_state(controller, snapshot)
    retrieval = RecordingRetrieval(current)
    controller.retrieval = retrieval
    assert controller._retrieve(state) == []
    assert len(retrieval.calls) == 1
    lookup = state["lookups"][-1]
    for key in ("corpus_release_id", "corpus_release_digest"):
        if key in snapshot:
            assert lookup[key] == snapshot[key]
        else:
            assert key not in lookup
        assert key not in lookup["filters"]


def test_private_retrieval_does_not_require_public_corpus_release_match(controller):
    state = retrieval_state(
        controller, {"corpus_release_id": "a", "corpus_release_digest": "hash-a"},
        "retrieve_venture",
    )
    retrieval = RecordingRetrieval({"corpus_release_id": "b", "corpus_release_digest": "hash-b"})
    controller.retrieval = retrieval
    assert controller._retrieve(state) == []
    assert retrieval.calls == [{
        "query": state["knowledge_needs"][0]["query"],
        "scope": "venture_private", "session_id": state["session_id"],
    }]
    assert "corpus_release_id" not in state["lookups"][-1]

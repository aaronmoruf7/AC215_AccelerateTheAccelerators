"""Independent projection checks for edge provenance and correction lineage."""

from copy import deepcopy

from interviewer.models import (
    AnswerAssessment,
    AnswerRequest,
    Claim,
    Condition,
    ContextNode,
    CreateSession,
    CriterionAssessment,
    GraphEdge,
    InquiryTarget,
    PlanBundle,
    StatePatch,
    UpdateBundle,
)
from interviewer.providers import DemoProvider
from interviewer.state import apply_bundle

APPLICATION = (
    "We develop prototype sensors for factories. Initial estimate: 20 units. "
    "Corrected estimate: 40 units. Final correction: 60 units."
)


def test_explanation_preserves_sources_cited_by_relevant_graph_edges(controller):
    state = controller.create(CreateSession(application=APPLICATION))
    target_id = state["plan"]["targets"][0]["target_id"]
    chunk = {
        "chunk_id": "chunk_review_edge_provenance",
        "source_id": "REVIEW_FIXTURE",
        "scope": "shared_knowledge",
        "text": "Synthetic context passage used only to verify edge citation projection.",
        "title": "Synthetic edge-citation fixture",
    }
    state["lookups"].append({"route": "retrieve_domain", "chunks": [chunk]})
    state, _ = apply_bundle(
        state,
        PlanBundle(
            context_nodes=[ContextNode(
                node_id="new:review_context",
                kind="evidence_standard",
                text="A team inference about which distinction to investigate.",
                source_chunk_ids=[],
                basis="model_inference",
                applicability="This target only",
                qualification="The source is cited by the relationship to this target.",
            )],
            context_edges=[GraphEdge(
                edge_id="new:review_edge",
                relation="informs_target",
                source_id="new:review_context",
                target_id=target_id,
                basis="source_backed_generalization",
                source_refs=[chunk["chunk_id"]],
            )],
        ),
        planner=True,
    )
    controller._save(state)

    result = controller.explain(state["session_id"], "target", target_id)
    assert any(n["text"].startswith("A team inference") for n in result["context_nodes"])
    assert chunk["chunk_id"] in {c["chunk_id"] for c in result["context"]}


def test_explanation_keeps_full_transitive_correction_lineage(controller):
    state = controller.create(CreateSession(application=APPLICATION))
    target = deepcopy(state["plan"]["targets"][0])
    condition = deepcopy(next(
        c for c in state["venture"]["conditions"]
        if c["condition_id"] == target["condition_ids"][0]
    ))
    lineage = []
    for index, quote in enumerate([
        "Initial estimate: 20 units.",
        "Corrected estimate: 40 units.",
        "Final correction: 60 units.",
    ]):
        state, accepted = apply_bundle(
            state,
            UpdateBundle(patch=StatePatch(claims=[Claim(
                claim_id=f"new:review_correction_{index}",
                statement=quote,
                quote=quote,
                source_id="application",
                source_type="application",
                condition_ids=[condition["condition_id"]],
                supersedes=lineage[-1:],
            )])),
        )
        lineage.append(accepted["patch"]["claims"][0]["claim_id"])
        controller._save(state)

    # A current view can link only the newest claim while the immutable ledger
    # retains the original and intermediate corrections.
    condition["claim_ids"] = lineage[-1:]
    target["relevant_claim_ids"] = lineage[-1:]
    target["change_reason"] = "Use the latest corrected characterization and retain its lineage."
    mappings = deepcopy(state["criterion_map"])
    for mapping in mappings:
        if target["target_id"] in mapping["target_ids"]:
            mapping["claim_ids"] = lineage[-1:]
    state, _ = apply_bundle(
        state,
        UpdateBundle(patch=StatePatch(
            conditions=[Condition(**condition)], targets=[InquiryTarget(**target)],
            criterion_map=[CriterionAssessment(**mapping) for mapping in mappings],
        )),
    )
    controller._save(state)

    result = controller.explain(state["session_id"], "target", target["target_id"])
    displayed_ids = {claim["claim_id"] for claim in result["claims"]}
    assert set(lineage) <= displayed_ids
    assert all(set(claim["supersedes"]) <= displayed_ids for claim in result["claims"])


def test_answer_without_extracted_claims_keeps_exact_input_separate(controller):
    state = controller.create(CreateSession(application=APPLICATION))
    state = controller.start(state["session_id"], state["revision"])

    class NoExtractableFacts(DemoProvider):
        def update(self, session, event):
            return UpdateBundle(
                patch=StatePatch(),
                assessment=AnswerAssessment(
                    question_id=event["question_id"], turn_id=event["turn_id"],
                    target_ids=[session["pending_question"]["inquiry_target_id"]],
                    responsiveness="not_answered", specificity="not_applicable",
                    evidence_supplied="not_applicable", consistency="insufficient_context",
                    claim_ids=[], missing_details=["No business evidence was supplied."],
                    uncertainty="No extractable business fact in this response.",
                ),
            )

    controller.provider_factory = lambda mode, runtime: NoExtractableFacts(runtime)
    answer_text = "Sorry, I was distracted. Please repeat the question."
    state = controller.answer(state["session_id"], AnswerRequest(
        expected_revision=state["revision"], client_message_id="review-zero-claims-answer",
        answer=answer_text,
    ))
    result = controller.explain(state["session_id"], "answer", state["assessment"]["turn_id"])
    assert result["assessment"]["claim_ids"] == []
    assert result["answer"]["text"] == answer_text
    assert result["answer"]["turn_id"] == result["assessment"]["turn_id"]
    assert all(c["quote"] != answer_text for c in result["claims"])


def test_retry_does_not_reinterpret_saved_answer_explanation(controller):
    state = controller.create(CreateSession(application=APPLICATION))
    state = controller.start(state["session_id"], state["revision"])

    class FailingPlanner(DemoProvider):
        def plan(self, session, passages):
            raise RuntimeError("Synthetic planner outage")

    controller.provider_factory = lambda mode, runtime: FailingPlanner(runtime)
    state = controller.answer(state["session_id"], AnswerRequest(
        expected_revision=state["revision"], client_message_id="review-retry-answer",
        answer="We cannot provide the requested information during this interview.",
    ))
    assert state["status"] == "error" and state["recovery_stage"] == "plan"
    turn_id = state["assessment"]["turn_id"]
    before = controller.explain(state["session_id"], "answer", turn_id)
    controller.provider_factory = lambda mode, runtime: DemoProvider(runtime)
    state = controller.retry(state["session_id"], state["revision"])
    assert state["status"] != "error", state["error"]
    after = controller.explain(state["session_id"], "answer", turn_id)
    assert before.pop("current_revision") < after.pop("current_revision")
    assert before == after

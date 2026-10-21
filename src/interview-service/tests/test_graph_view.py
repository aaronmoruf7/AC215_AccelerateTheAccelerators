"""Saved graph projection checks; no provider, browser, or live API is needed."""

from copy import deepcopy

import pytest

from interviewer.graph_view import build_graph
from interviewer.models import AnswerRequest, CreateSession


def snapshot():
    return {
        "session_id": "session-1",
        "revision": 2,
        "status": "ready",
        "mode": "demo",
        "turn_count": 0,
        "created_at": "2026-10-19T10:00:00Z",
        "updated_at": "2026-10-19T10:01:00Z",
        "profile_snapshot": {
            "criteria": [{"criterion_id": "criterion-1", "definition": "Evidence of progress."}]
        },
        "criterion_map": [],
        "venture": {
            "claims": [
                {
                    "claim_id": "claim-1",
                    "statement": "One reusable component is reported.",
                    "quote": "We reused one component.",
                    "source_id": "application",
                    "source_type": "application",
                    "provenance": "founder_reported_unverified",
                    "condition_ids": ["condition-1"],
                    "supersedes": [],
                },
                {
                    "claim_id": "proposal",
                    "statement": "We build software.",
                    "quote": "We build software.",
                    "source_id": "application",
                    "source_type": "application",
                    "condition_ids": [],
                    "supersedes": [],
                },
            ],
            "conditions": [
                {
                    "condition_id": "condition-1",
                    "proposition": "Reusable assets transfer.",
                    "status": "supported",
                    "claim_ids": ["claim-1"],
                }
            ],
            "hypotheses": [
                {
                    "hypothesis_id": "hypothesis-1",
                    "mechanism": "Reuse reduces delivery effort.",
                    "condition_ids": ["condition-1"],
                    "supporting_claim_ids": ["claim-1"],
                    "challenging_claim_ids": [],
                    "status": "conditional",
                }
            ],
        },
        "plan": {
            "targets": [
                {
                    "target_id": "target-1",
                    "case_specific_question": "Does reuse explain delivery effort?",
                    "condition_ids": ["condition-1"],
                    "hypothesis_ids": ["hypothesis-1"],
                    "criterion_ids": ["criterion-1"],
                    "relevant_claim_ids": ["claim-1"],
                    "disposition": "active",
                    "resolution_contract": {
                        "contract_version": 1,
                        "information_requirements": [
                            {
                                "requirement_id": "requirement-1",
                                "information_need": "Describe comparable projects.",
                                "condition_ids": ["condition-1"],
                                "linked_claim_ids": ["claim-1"],
                                "coverage": "partial",
                            }
                        ],
                    },
                }
            ]
        },
        "assessments": [],
        "transcript": [],
        "pending_question": None,
        "decisions": [],
        "context_graph": {
            "nodes": [
                {
                    "node_id": "context-1",
                    "kind": "evidence_standard",
                    "text": "Compare staffing and work scope.",
                    "basis": "source_backed_generalization",
                    "source_chunk_ids": ["chunk-1"],
                    "qualification": "General guidance only.",
                }
            ],
            "edges": [
                {
                    "edge_id": "context-edge-1",
                    "source_id": "context-1",
                    "target_id": "target-1",
                    "relation": "informs_target",
                    "basis": "model_inference",
                    "source_refs": ["chunk-1"],
                    "qualification": "This suggests a question, not a company fact.",
                }
            ],
        },
        "lookups": [
            {
                "route": "retrieve_domain",
                "query": "Compare deployment effort",
                "target_ids": ["target-1"],
                "condition_ids": ["condition-1"],
                "revision": 1,
                "filters": {"scope": "shared_knowledge"},
                "chunks": [
                    {
                        "chunk_id": "chunk-1",
                        "source_id": "SOURCE-1",
                        "scope": "shared_knowledge",
                        "title": "Actual retrieved passage",
                        "text": "Record work scope and staffing.",
                    }
                ],
            }
        ],
    }


def ids(graph, kind=None):
    return {node["id"] for node in graph["nodes"] if kind is None or node["kind"] == kind}


def test_graph_uses_exact_saved_revision_and_never_later_claims_or_lookups():
    early = snapshot()
    later = deepcopy(early)
    later["revision"] = 8
    later["venture"]["claims"].append(
        {
            "claim_id": "future-claim",
            "statement": "Later claim",
            "quote": "Later exact quote",
            "source_id": "answer-later",
            "source_type": "interview",
            "condition_ids": [],
            "supersedes": [],
        }
    )
    later["lookups"].append(
        {
            "route": "retrieve_domain",
            "chunks": [
                {"chunk_id": "future-source", "text": "Later source", "scope": "shared_knowledge"}
            ],
        }
    )
    graph = build_graph([early, later], later, revision=2)
    assert graph["as_of_revision"] == 2 and graph["current_revision"] == 8
    assert "future-claim" not in ids(graph)
    assert "future-source" not in ids(graph)
    assert graph["lookups"] == early["lookups"]
    assert [row["revision"] for row in graph["revisions"]] == [2, 8]


@pytest.mark.parametrize("revision", [0, 1, 3, 99, "2", True])
def test_exact_missing_revision_is_rejected_without_nearest_snapshot_fallback(revision):
    state = snapshot()
    with pytest.raises(ValueError, match="exact requested"):
        build_graph([state], state, revision=revision)


def test_future_history_is_capped_but_foreign_session_history_is_rejected():
    state = snapshot()
    future = deepcopy(state)
    future["revision"] = 7
    graph = build_graph([state, future], state)
    assert [row["revision"] for row in graph["revisions"]] == [2]
    future["session_id"] = "foreign-session"
    with pytest.raises(ValueError, match="another session"):
        build_graph([state, future], state)


def test_neutral_condition_links_do_not_infer_support_from_condition_status():
    state = snapshot()
    graph = build_graph([state], state)
    links = [
        edge
        for edge in graph["edges"]
        if edge["source"] == "claim-1" and edge["target"] == "condition-1"
    ]
    assert len(links) == 1
    assert links[0]["relation"] == "related_evidence"
    assert links[0]["basis"] == "recorded_reference"
    assert any(
        edge["relation"] == "supports" and edge["target"] == "hypothesis-1"
        for edge in graph["edges"]
    )


def add_assessment(state, claim_id="claim-1", relation="supports", turn_id="answer-1"):
    state["assessments"].append(
        {
            "turn_id": turn_id,
            "question_id": "question-1",
            "condition_relevance": [
                {
                    "condition_id": "condition-1",
                    "claim_ids": [claim_id],
                    "relation": relation,
                    "explanation": "Recorded explicit interpretation.",
                }
            ],
        }
    )


def test_specific_saved_assessment_link_preserves_direction_and_attribution():
    state = snapshot()
    add_assessment(state)
    graph = build_graph([], state)
    links = [
        edge
        for edge in graph["edges"]
        if edge["source"] == "claim-1" and edge["target"] == "condition-1"
    ]
    assert len(links) == 1 and links[0]["relation"] == "supports"
    assert links[0]["active"] is True
    assert links[0]["record"]["turn_id"] == "answer-1"
    assert links[0]["qualification"] == "Recorded explicit interpretation."


def add_correction(state, identity, previous, quote):
    state["venture"]["claims"].append(
        {
            "claim_id": identity,
            "statement": quote,
            "quote": quote,
            "source_id": f"answer-{identity}",
            "source_type": "interview",
            "condition_ids": ["condition-1"],
            "supersedes": [previous],
            "provenance": "founder_reported_unverified",
        }
    )


def test_correction_lineage_marks_old_support_inactive_and_does_not_transfer_direction():
    state = snapshot()
    add_assessment(state)
    add_correction(state, "claim-2", "claim-1", "Correction: it was partially rebuilt.")
    add_correction(state, "claim-3", "claim-2", "Correction: it was wholly rebuilt.")
    graph = build_graph([], state, target_id="target-1")
    claims = {node["id"]: node for node in graph["nodes"] if node["kind"] == "claim"}
    assert {"claim-1", "claim-2", "claim-3"} <= set(claims)
    assert claims["claim-1"]["status"] == "superseded"
    assert claims["claim-1"]["active"] is False
    assert claims["claim-1"]["record"]["superseded_by"] == ["claim-2", "claim-3"]
    assert claims["claim-3"]["record"]["quote"] == "Correction: it was wholly rebuilt."
    assert claims["claim-3"]["active"] is True
    old_support = [
        edge
        for edge in graph["edges"]
        if edge["source"] == "claim-1" and edge["relation"] == "supports"
    ]
    assert old_support and all(
        not edge["active"] and not edge["record"]["active"] for edge in old_support
    )
    assert not any(
        edge["source"] == "claim-3" and edge["relation"] == "supports" for edge in graph["edges"]
    )
    assert any(
        edge["source"] == "claim-3"
        and edge["target"] == "claim-2"
        and edge["relation"] == "supersedes"
        and edge["active"]
        for edge in graph["edges"]
    )


def test_old_answer_interpretation_is_inactive_when_condition_is_now_unknown():
    state = snapshot()
    add_assessment(state)
    state["venture"]["conditions"][0]["status"] = "unknown"
    graph = build_graph([], state)
    assert all(
        not edge["active"]
        for edge in graph["edges"]
        if edge["relation"] == "supports" and edge["target"] == "condition-1"
    )
    assert any(
        edge["relation"] == "related_evidence" and edge["target"] == "condition-1"
        for edge in graph["edges"]
    )


def test_actual_context_edges_and_citations_are_preserved_without_company_proof():
    state = snapshot()
    graph = build_graph([], state)
    saved = next(edge for edge in graph["edges"] if edge["id"] == "context-edge-1")
    assert saved["relation"] == "informs_target"
    assert saved["basis"] == "model_inference"
    assert saved["source_refs"] == ["chunk-1"]
    assert saved["record"]["qualification"] == state["context_graph"]["edges"][0]["qualification"]
    assert (
        next(node for node in graph["nodes"] if node["id"] == "chunk-1")["record"]["text"]
        == "Record work scope and staffing."
    )
    assert not any(
        edge["source"] in {"chunk-1", "context-1"}
        and edge["relation"] in {"supports", "challenges"}
        for edge in graph["edges"]
    )
    assert graph["lookups"] == state["lookups"]


def test_corrupt_context_support_edge_is_rejected_instead_of_turned_into_venture_evidence():
    state = snapshot()
    state["context_graph"]["edges"][0].update(relation="supports", target_id="condition-1")
    with pytest.raises(ValueError, match="context cannot prove"):
        build_graph([], state)


def test_private_retrieval_remains_context_even_when_grouped_with_venture():
    state = snapshot()
    state["lookups"][0]["chunks"][0]["scope"] = "venture_private"
    graph = build_graph([], state)
    source = next(node for node in graph["nodes"] if node["id"] == "chunk-1")
    assert source["group"] == "venture"
    assert source["status"] == "retrieved_private_context"
    assert all(
        edge["relation"] == "retrieved_for"
        for edge in graph["edges"]
        if edge["source"] == "chunk-1"
    )


def test_focus_keeps_relevant_chain_without_shared_source_or_criterion_flooding():
    state = snapshot()
    other = deepcopy(state["plan"]["targets"][0])
    other.update(
        target_id="target-2",
        case_specific_question="An unrelated question.",
        condition_ids=["condition-2"],
        hypothesis_ids=[],
        relevant_claim_ids=[],
    )
    other["resolution_contract"]["information_requirements"][0].update(
        requirement_id="requirement-2", condition_ids=["condition-2"], linked_claim_ids=[]
    )
    state["plan"]["targets"].append(other)
    state["venture"]["conditions"].append(
        {
            "condition_id": "condition-2",
            "proposition": "Unrelated condition.",
            "status": "unknown",
            "claim_ids": [],
        }
    )
    state["context_graph"]["nodes"].append(
        {
            "node_id": "context-2",
            "text": "Unrelated concept.",
            "basis": "model_inference",
            "source_chunk_ids": ["chunk-1"],
        }
    )
    state["context_graph"]["edges"].append(
        {
            "edge_id": "context-edge-2",
            "source_id": "context-2",
            "target_id": "target-2",
            "relation": "informs_target",
            "source_refs": [],
        }
    )
    graph = build_graph([], state, target_id="target-1")
    assert ids(graph, "target") == {"target-1"}
    assert {
        "condition-1",
        "hypothesis-1",
        "claim-1",
        "requirement-1",
        "context-1",
        "chunk-1",
        "criterion-1",
    } <= ids(graph)
    assert not {"target-2", "condition-2", "requirement-2", "context-2"} & ids(graph)
    assert {target["target_id"] for target in graph["targets"]} == {
        "target-1",
        "target-2",
    }  # Focus chooser.
    proposal = next(node for node in graph["nodes"] if node["id"] == "proposal")
    assert "displayed separately" in proposal["record"]["graph_note"]
    assert not any(
        edge["source"] == "proposal" or edge["target"] == "proposal" for edge in graph["edges"]
    )


def test_transitive_context_dependency_and_edge_only_citation_survive_focus():
    state = snapshot()
    state["context_graph"]["nodes"].append(
        {
            "node_id": "context-dependency",
            "text": "Compare like for like.",
            "basis": "model_inference",
            "source_chunk_ids": [],
        }
    )
    state["context_graph"]["edges"].append(
        {
            "edge_id": "context-dependency-edge",
            "source_id": "context-1",
            "target_id": "context-dependency",
            "relation": "depends_on",
            "source_refs": ["chunk-edge-only"],
        }
    )
    state["lookups"].append(
        {
            "route": "reuse_context",
            "chunks": [
                {
                    "chunk_id": "chunk-edge-only",
                    "text": "A saved citation.",
                    "scope": "shared_knowledge",
                }
            ],
        }
    )
    graph = build_graph([], state, target_id="target-1")
    assert {"context-dependency", "chunk-edge-only"} <= ids(graph)


def test_released_question_uses_actual_ids_and_selected_target_without_inventing_prepared_questions():
    state = snapshot()
    selected = {
        "candidate_id": "candidate-1",
        "action": "ask",
        "text": "What work was reused?",
        "inquiry_target_id": "target-1",
        "source_chunk_ids": ["chunk-1"],
    }
    state["prepared_question"] = selected
    assert not ids(build_graph([], state), "question")
    state["decisions"].append({"decision_id": "decision-1", "selected": selected})
    state["transcript"].append(
        {
            "turn_id": "question-1",
            "question_id": "question-1",
            "candidate_id": "candidate-1",
            "decision_id": "decision-1",
            "role": "interviewer",
            "text": selected["text"],
        }
    )
    graph = build_graph([], state)
    assert ids(graph, "question") == {"question-1"}
    assert any(
        edge["source"] == "question-1"
        and edge["target"] == "target-1"
        and edge["relation"] == "asks_about"
        for edge in graph["edges"]
    )
    state["transcript"][0]["candidate_id"] = "different-candidate"
    assert not any(
        edge["source"] == "question-1" and edge["relation"] == "asks_about"
        for edge in build_graph([], state)["edges"]
    )


def test_ids_are_unique_edges_have_real_endpoints_and_inputs_are_not_mutated():
    state = snapshot()
    original = deepcopy(state)
    graph = build_graph([state], state, target_id="target-1")
    assert len(ids(graph)) == len(graph["nodes"])
    assert len({edge["id"] for edge in graph["edges"]}) == len(graph["edges"])
    assert all(
        edge["source"] in ids(graph) and edge["target"] in ids(graph) for edge in graph["edges"]
    )
    assert graph == build_graph([state], state, target_id="target-1")
    assert state == original
    graph["nodes"][0]["record"]["quote"] = "Changed output"
    graph["lookups"][0]["chunks"][0]["text"] = "Changed output"
    assert state == original


def test_missing_target_or_missing_source_never_creates_fictitious_records():
    state = snapshot()
    with pytest.raises(ValueError, match="Target is not present"):
        build_graph([], state, target_id="future-target")
    state["context_graph"]["nodes"][0]["source_chunk_ids"].append("missing-chunk")
    graph = build_graph([], state)
    assert "missing-chunk" not in ids(graph)
    assert any("unavailable endpoint" in limit for limit in graph["limits"])


def test_real_controller_snapshots_support_historical_and_current_graph_views(controller):
    state = controller.create(
        CreateSession(
            application="We build industrial quotation software for machine shops. Implementation effort is uncertain."
        )
    )
    sid, ready_revision = state["session_id"], state["revision"]
    state = controller.start(sid, state["revision"])
    question_id = state["pending_question"]["question_id"]
    state = controller.answer(
        sid,
        AnswerRequest(
            expected_revision=state["revision"],
            client_message_id="graph-answer-test",
            answer="We reused the same connector on three comparable projects. Logged work fell from 80 hours to 20 hours.",
        ),
    )
    history = controller.store.history(sid)
    current = build_graph(history, state)
    past = build_graph(history, state, revision=ready_revision)
    assert question_id in ids(current, "question")
    assert not ids(past, "question")
    assert len(ids(current, "claim")) > len(ids(past, "claim"))
    assert all(
        edge["source"] in ids(current) and edge["target"] in ids(current)
        for edge in current["edges"]
    )

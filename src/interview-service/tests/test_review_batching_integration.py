"""Independent durable-review integration checks; all opinions are scripted.

These tests exercise actual controller retries, saved history, and the accepted
graph boundary. They establish orchestration invariants, not reviewer quality.
"""

from copy import deepcopy

import pytest
from test_investigation import (
    APPLICATION,
    Reasoner,
    configure,
    scripted_checks,
)

from interviewer.investigation import InvestigationEngine
from interviewer.investigation_models import EvidenceReview
from interviewer.models import CreateSession
from interviewer.ports import ProviderError
from interviewer.state import InvalidProposal


class BatchReasoner(Reasoner):
    def __init__(self, fault=None):
        super().__init__()
        self.fault = fault
        self.review_inputs = []
        self.review_outputs = []

    def review(self, state, proposal):
        self.calls.append("review")
        self.review_inputs.append(deepcopy(proposal))
        checks = scripted_checks(proposal)
        review = {
            "verdict": "accept",
            "summary": "Scripted complete review; no semantic-quality claim.",
            "checks": checks,
        }
        if self.fault:
            self.fault(len(self.review_inputs), review, proposal)
        result = EvidenceReview.model_validate(review)
        self.review_outputs.append(result.model_dump())
        return result


def pending_review(controller, reasoner=None, *, batch_size=4, calls=40, repairs=1):
    reasoner = reasoner or BatchReasoner()
    c = configure(controller, reasoner)
    c.config.runtime.update(
        investigation_review_batch_size=batch_size,
        investigation_max_calls=calls,
        investigation_max_repairs=repairs,
    )
    state = c.create(
        CreateSession(application=APPLICATION, clock_mode="untimed"),
        defer_prepare=True,
    )
    engine = InvestigationEngine(c, reasoner)
    engine.begin(state, "initialize")
    engine.propose(state)
    engine.validate(state)
    assert state["recovery_stage"] == "investigate_review"
    assert len(state["investigation"]["pending"]["review_obligations"]) > 2 * batch_size
    return c, reasoner, engine, state


def obligation_ids(proposal):
    return tuple(row["obligation_id"] for row in proposal["review_obligations"])


def initial_inputs(reasoner):
    return [row for row in reasoner.review_inputs if row["kind"] == "initialize"]


def assert_quarantined(state):
    assert state["venture"]["claims"] == []
    assert state["plan"]["targets"] == []
    assert state["prepared_question"] is None
    assert not any(event["kind"] == "accepted" for event in state["investigation"]["events"])


def assert_history_prefix(controller, session_id, earlier):
    later = controller.store.history(session_id)
    assert later[:len(earlier)] == earlier


def test_timeout_in_second_batch_resumes_only_unfinished_work(controller):
    def timeout_second(number, review, proposal):
        if number == 2:
            raise ProviderError("Synthetic review timeout after first saved batch")

    c, provider, _, state = pending_review(controller, BatchReasoner(timeout_second))
    expected = obligation_ids(state["investigation"]["pending"])
    failed = c.retry(state["session_id"], state["revision"])
    assert failed["status"] == "error"
    assert failed["recovery_stage"] == "investigate_review"
    assert_quarantined(failed)
    batches = failed["investigation"]["pending"]["review_batches"]
    assert batches["active_index"] == 1
    assert len(batches["results"]) == 1
    assert failed["investigation"]["budget"]["calls"] == 3  # proposal, success, timeout
    assert [call["status"] for call in failed["model_calls"]] == ["succeeded", "succeeded", "failed"]
    assert failed["model_calls"][-1]["error_type"] == "ProviderError"
    before = deepcopy(c.store.history(state["session_id"]))
    first_ids, timed_out_ids = map(obligation_ids, initial_inputs(provider))

    # A fresh provider/engine must recover from storage, not process-local lists.
    resumed_provider = BatchReasoner()
    c.provider_factory = lambda *args: resumed_provider
    ready = c.retry(failed["session_id"], failed["revision"])
    assert ready["status"] == "ready", ready["error"]
    resumed_inputs = initial_inputs(resumed_provider)
    assert obligation_ids(resumed_inputs[0]) == timed_out_ids
    assert first_ids not in [obligation_ids(row) for row in resumed_inputs]
    assert resumed_provider.calls.count("initialize") == 0
    reviewed = [*first_ids, *(oid for row in resumed_inputs for oid in obligation_ids(row))]
    assert reviewed == list(expected)
    assert len(reviewed) == len(set(reviewed))
    assert ready["investigation"]["budget"]["calls"] == len(ready["model_calls"])
    assert ready["model_calls"][2] == failed["model_calls"][2]
    assert_history_prefix(c, state["session_id"], before)
    initial_reviews = [event["data"] for event in ready["investigation"]["events"]
                       if event["kind"] == "review" and event["data"].get("proposal_kind") == "initialize"
                       and len(event["data"].get("checks", [])) == len(expected)]
    assert initial_reviews
    assert {check["obligation_id"] for check in initial_reviews[-1]["checks"]} == set(expected)


def test_checkpointed_response_is_validated_without_repeating_paid_step(controller):
    c, provider, engine, state = pending_review(controller)
    engine.review(state)
    saved = c.get(state["session_id"])
    assert saved["recovery_stage"] == "investigate_review_validate"
    assert saved["investigation"]["pending"]["review"] == provider.review_outputs[0]
    reviewed_ids = obligation_ids(initial_inputs(provider)[0])
    before = deepcopy(c.store.history(state["session_id"]))

    next_provider = BatchReasoner()
    c.provider_factory = lambda *args: next_provider
    ready = c.retry(saved["session_id"], saved["revision"])
    assert ready["status"] == "ready", ready["error"]
    assert reviewed_ids not in [obligation_ids(row) for row in initial_inputs(next_provider)]
    assert ready["model_calls"][1]["proposal_status"] == "accepted"
    assert_history_prefix(c, state["session_id"], before)


def test_per_call_budget_cannot_be_reset_by_retry_mid_review(controller):
    c, provider, _, state = pending_review(controller, calls=3)
    failed = c.retry(state["session_id"], state["revision"])
    assert failed["status"] == "error"
    assert "budget" in failed["error"].lower()
    assert_quarantined(failed)
    assert failed["investigation"]["budget"]["calls"] == 3
    assert len(provider.review_inputs) == 2
    assert len(failed["investigation"]["pending"]["review_batches"]["results"]) == 2
    original_pending = deepcopy(failed["investigation"]["pending"])
    original_calls = deepcopy(failed["model_calls"])
    retried = c.retry(failed["session_id"], failed["revision"])
    assert retried["status"] == "error"
    assert retried["investigation"]["budget"]["calls"] == 3
    assert retried["investigation"]["pending"] == original_pending
    assert retried["model_calls"] == original_calls
    assert len(provider.review_inputs) == 2
    assert_quarantined(retried)


@pytest.mark.parametrize("malformation", ["missing", "duplicate", "foreign"])
def test_incomplete_or_duplicate_checks_never_accept_and_raw_attempt_survives(controller, malformation):
    def invalid_second(number, review, proposal):
        if number != 2:
            return
        review["summary"] = f"Synthetic {malformation} batch output retained verbatim"
        if malformation == "missing":
            review["checks"].pop()
        elif malformation == "duplicate":
            review["checks"].append(deepcopy(review["checks"][0]))
        else:
            review["checks"][0]["obligation_id"] = "review:foreign-unrequested-obligation"

    c, provider, _, state = pending_review(controller, BatchReasoner(invalid_second), repairs=0)
    failed = c.retry(state["session_id"], state["revision"])
    assert failed["status"] == "error"
    assert failed["recovery_stage"] == "investigate_blocked"
    assert_quarantined(failed)
    batches = failed["investigation"]["pending"]["review_batches"]
    assert len(batches["results"]) == 1
    assert batches["active_index"] == 1
    assert any(attempt["review"] == provider.review_outputs[1] for attempt in batches["attempts"])
    assert failed["model_calls"][2]["proposal_status"] == "rejected"
    history = c.store.history(state["session_id"])
    assert any(snapshot["investigation"]["pending"].get("review") == provider.review_outputs[1]
               for snapshot in history if snapshot["investigation"].get("pending"))
    before_calls = deepcopy(provider.calls)
    retried = c.retry(failed["session_id"], failed["revision"])
    assert provider.calls == before_calls
    assert_quarantined(retried)


def test_substantive_rejection_in_one_batch_is_not_lost_in_accepting_batches(controller):
    def concern_second(number, review, proposal):
        if number == 2:
            review["checks"][0].update(
                verdict="revise", explanation="Synthetic unsupported causal attribution",
                remaining_gap="Preserve alternative explanations in the proposal",
            )

    c, provider, _, state = pending_review(controller, BatchReasoner(concern_second), repairs=0)
    failed = c.retry(state["session_id"], state["revision"])
    assert failed["status"] == "error"
    assert_quarantined(failed)
    pending = failed["investigation"]["pending"]
    assert pending["review"]["verdict"] == "revise"
    assert any("unsupported causal attribution" in issue["issue"]
               for issue in pending["review"]["issues"])
    assert any(attempt["review"] == provider.review_outputs[1]
               for attempt in pending["review_batches"]["attempts"])
    # The raw aggregate opinion may say accept; a consequential failed check wins.
    assert provider.review_outputs[1]["verdict"] == "accept"
    assert len(initial_inputs(provider)) == len({obligation_ids(row) for row in initial_inputs(provider)})
    assert failed["model_calls"][0]["proposal_status"] == "rejected"


def test_incomplete_batch_repair_reuses_valid_batches_and_keeps_raw_rejection(controller):
    def omit_one_once(number, review, proposal):
        if number == 2:
            review["summary"] = "Synthetic first incomplete attempt; retain this exact response"
            review["checks"].pop()

    c, provider, _, state = pending_review(controller, BatchReasoner(omit_one_once), repairs=1)
    ready = c.retry(state["session_id"], state["revision"])
    assert ready["status"] == "ready", ready["error"]
    inputs = initial_inputs(provider)
    ids = [obligation_ids(row) for row in inputs]
    assert ids[2] == (ids[1][-1],), "Only the missing check needs review repair"
    assert ids.count(ids[0]) == 1
    assert len(ids) == len(set(ids))
    assert inputs[2]["review_scope"]["retained_obligation_ids"] == list(ids[1][:-1])
    assert inputs[2]["review_scope"]["batch_obligation_ids"] == list(ids[1])
    assert provider.calls.count("initialize") == 1
    assert ready["model_calls"][2]["proposal_status"] == "rejected"
    assert ready["model_calls"][3]["proposal_status"] == "accepted"
    snapshots = [snapshot["investigation"]["pending"]
                 for snapshot in c.store.history(state["session_id"])
                 if (snapshot["investigation"].get("pending") or {}).get("kind") == "initialize"]
    assert any(attempt["review"] == provider.review_outputs[1]
               for pending in snapshots
               for attempt in pending.get("review_batches", {}).get("attempts", []))
    assert ready["investigation"]["budget"]["calls"] == len(ready["model_calls"])


def bad_first_check(number, review, proposal):
    if number == 1:
        review["checks"][0]["evidence_ids"] = ["invented-evidence-id"]


def test_partial_repair_never_regenerates_or_rewrites_already_valid_checks(controller):
    def regression_if_reasked(number, review, proposal):
        bad_first_check(number, review, proposal)
        if number == 2:
            # A broad retry used to expose all checks to fresh model errors.
            # Only the bad check may now be regenerated.
            assert len(review["checks"]) == 1

    c, provider, engine, state = pending_review(controller, BatchReasoner(regression_if_reasked))
    engine.review(state)
    original = deepcopy(provider.review_outputs[0])
    engine.validate_review(state)
    pending = state["investigation"]["pending"]
    first = pending["review_batches"]["attempts"][0]
    kept = [row["obligation_id"] for row in original["checks"][1:]]
    assert first["retained_check_ids"] == kept
    assert first["review"] == original
    assert first["proposal_digest"] == pending["review_batches"]["proposal_digest"]
    engine.review(state)
    engine.validate_review(state)
    merged = pending["review_batches"]["results"][0]["review"]
    assert [row for row in merged["checks"] if row["obligation_id"] in kept] == original["checks"][1:]
    assert first["review"] == original
    assert state["investigation"]["review_repairs"] == 1
    assert state["investigation"]["budget"]["calls"] == 3
    assert_quarantined(state)


@pytest.mark.parametrize("checkpoint_response", [False, True])
def test_partial_repair_resumes_from_saved_checks_without_repeating_paid_results(controller, checkpoint_response):
    c, provider, engine, state = pending_review(controller, BatchReasoner(bad_first_check))
    engine.review(state)
    engine.validate_review(state)
    original = deepcopy(provider.review_outputs[0])
    expected = [original["checks"][0]["obligation_id"]]
    if checkpoint_response:
        engine.review(state)
    saved = c.get(state["session_id"])
    before = deepcopy(c.store.history(state["session_id"]))
    resumed = BatchReasoner()
    c.provider_factory = lambda *args: resumed
    ready = c.retry(saved["session_id"], saved["revision"])
    assert ready["status"] == "ready", ready["error"]
    if checkpoint_response:
        assert list(obligation_ids(initial_inputs(resumed)[0])) != expected
    else:
        assert list(obligation_ids(initial_inputs(resumed)[0])) == expected
        assert initial_inputs(resumed)[0]["review_scope"]["retained_obligation_ids"] == [
            row["obligation_id"] for row in original["checks"][1:]]
    assert ready["investigation"]["budget"]["calls"] == len(ready["model_calls"])
    assert_history_prefix(c, state["session_id"], before)
    complete = next(event["data"] for event in ready["investigation"]["events"]
                    if event["kind"] == "review" and event["data"].get("review_batches", {}).get("complete")
                    and event["data"]["proposal_kind"] == "initialize")
    lookup = {row["obligation_id"]: row for row in complete["checks"]}
    assert all(lookup[row["obligation_id"]] == row for row in original["checks"][1:])


@pytest.mark.parametrize("corrupt", ["proposal", "retained_evidence", "retained_verdict", "digest"])
def test_partial_repair_rejects_changed_proposal_or_corrupt_retained_rows_before_call(controller, corrupt):
    _, provider, engine, state = pending_review(controller, BatchReasoner(bad_first_check))
    engine.review(state)
    engine.validate_review(state)
    pending = state["investigation"]["pending"]
    attempt = pending["review_batches"]["attempts"][0]
    if corrupt == "proposal":
        pending["preview"]["unexpected_change"] = True
    elif corrupt == "retained_evidence":
        attempt["review"]["checks"][1]["evidence_ids"] = ["invented-new-citation"]
    elif corrupt == "retained_verdict":
        attempt["review"]["checks"][1]["verdict"] = "uncertain"
    else:
        attempt["proposal_digest"] = "different-proposal"
    calls = deepcopy(provider.calls)
    with pytest.raises(InvalidProposal, match="inconsistent"):
        engine.review(state)
    assert provider.calls == calls
    assert_quarantined(state)


@pytest.mark.parametrize("fault", ["duplicate", "foreign", "support"])
def test_ambiguous_scope_or_bad_supports_do_not_retain_new_checks(controller, fault):
    def invalid(number, review, proposal):
        if number != 1:
            return
        if fault == "duplicate":
            review["checks"].append(deepcopy(review["checks"][0]))
        elif fault == "foreign":
            review["checks"][0]["obligation_id"] = "review:foreign"
        else:
            review["supports"] = [{"record_id": "invented-record", "evidence_ids": [],
                                   "explanation": "Bad auxiliary reference must remain blocking."}]

    _, provider, engine, state = pending_review(controller, BatchReasoner(invalid))
    engine.review(state)
    engine.validate_review(state)
    assert not state["investigation"]["pending"]["review_batches"]["attempts"][0].get("retained_check_ids")
    engine.review(state)
    assert obligation_ids(provider.review_inputs[1]) == obligation_ids(provider.review_inputs[0])
    assert provider.review_inputs[1]["review_scope"]["retained_obligation_ids"] == []


@pytest.mark.parametrize("foreign", [False, True])
def test_substantive_objection_during_partial_repair_aborts_even_with_bad_scope(controller, foreign):
    def objection(number, review, proposal):
        bad_first_check(number, review, proposal)
        if number == 2:
            review["checks"][0].update(verdict="uncertain", explanation="New substantive contradiction.",
                                       remaining_gap="Revise the proposed causal claim.")
            if foreign:
                review["checks"][0]["obligation_id"] = "review:foreign"

    _, provider, engine, state = pending_review(controller, BatchReasoner(objection), repairs=2)
    engine.review(state)
    engine.validate_review(state)
    engine.review(state)
    engine.validate_review(state)
    assert state["recovery_stage"] == "investigate_repair"
    pending = state["investigation"]["pending"]
    assert pending["review_batches"]["aborted"]
    assert pending["review"]["verdict"] == "revise"
    assert any(row["issue"] == "New substantive contradiction." for row in pending["review"]["issues"])
    assert pending["review_batches"]["attempts"][-1]["review"] == provider.review_outputs[-1]
    assert state["investigation"]["review_repairs"] == 1
    assert_quarantined(state)


def test_explicit_revise_with_missing_checks_repairs_proposal_without_opinion_retry(controller):
    def revise_incomplete_second(number, review, proposal):
        if number == 2:
            review["verdict"] = "revise"
            review["issues"] = [{
                "record_id": proposal["review_obligations"][0]["record_id"],
                "issue": "Synthetic proposal asserts unestablished delivery causality",
                "required_change": "Keep the competing delivery explanations provisional",
            }]
            review["checks"].pop()
            # Every present check passes: the substantive objection is in the
            # review verdict/issues and must not disappear in completeness repair.
            assert all(check["verdict"] == "pass" for check in review["checks"])

    c, provider, engine, state = pending_review(
        controller, BatchReasoner(revise_incomplete_second), repairs=1,
    )
    engine.review(state)
    engine.validate_review(state)
    engine.review(state)
    engine.validate_review(state)
    assert state["recovery_stage"] == "investigate_repair"
    assert_quarantined(state)
    pending = state["investigation"]["pending"]
    assert pending["review_batches"]["aborted"] is True
    assert pending["review_batches"]["attempts"][-1]["review"] == provider.review_outputs[1]
    assert pending["review_batches"]["attempts"][-1]["status"] == "rejected"
    assert pending["review"]["verdict"] == "revise"
    assert any("unestablished delivery causality" in row["issue"] for row in pending["review"]["issues"])
    assert state["investigation"]["review_repairs"] == 0
    assert provider.calls == ["initialize", "review", "review"]
    before = deepcopy(c.store.history(state["session_id"]))
    ready = c.retry(state["session_id"], state["revision"])
    assert ready["status"] == "ready", ready["error"]
    assert provider.calls[:4] == ["initialize", "review", "review", "initialize"]
    assert ready["model_calls"][0]["proposal_status"] == "rejected"
    assert_history_prefix(c, state["session_id"], before)


@pytest.mark.parametrize("pin", [None, 0])
def test_absent_and_zero_batch_pin_preserve_original_single_review(controller, pin):
    c, provider, engine, state = pending_review(controller, batch_size=4)
    if pin is None:
        state["runtime_snapshot"].pop("investigation_review_batch_size", None)
    else:
        state["runtime_snapshot"]["investigation_review_batch_size"] = pin
    # This simulates a historically pinned snapshot before the new field existed.
    engine.save(state, "investigate_review")
    ready = c.retry(state["session_id"], state["revision"])
    assert ready["status"] == "ready", ready["error"]
    assert provider.calls == ["initialize", "review", "strategy", "review"]
    assert len(initial_inputs(provider)) == 1
    assert len(initial_inputs(provider)[0]["review_obligations"]) > 4
    assert not any(snapshot["investigation"].get("pending", {}).get("review_batches")
                   for snapshot in c.store.history(state["session_id"])
                   if snapshot["investigation"].get("pending"))

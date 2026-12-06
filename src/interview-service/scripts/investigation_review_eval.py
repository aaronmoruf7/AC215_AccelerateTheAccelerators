"""Selected evidence-review regressions, not a calibrated quality benchmark.

Default execution only builds/validates the original four fixtures. --suite paired
builds all controlled pairs offline; --case selects one to four cases.
--live makes one review request per original case, or one independent requirement
assessment plus one review per paired case: at most eight requests across two
concurrent cases. SDK retries are disabled and existing outputs are preserved.
The isolated in-memory scaffold never touches an interview runtime database.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from interviewer.configuration import Configuration, Runtime, read_yaml
from interviewer.controller import InterviewController
from interviewer.demo_provider import DemoProvider
from interviewer.investigation import initial_investigation
from interviewer.investigation_provider import InvestigationProvider
from interviewer.models import CreateSession, PlanBundle, StatePatch, UpdateBundle
from interviewer.state import apply_bundle, validate_state
from interviewer.storage import create_store

LIMITS = [
    "Selected synthetic regressions with expected verdicts specified before the run; not a held-out or independently rated benchmark.",
    "Matching a binary verdict does not establish that every issue or explanation is correct.",
    "The accepted-state scaffold is constructed offline with DemoProvider and structural validation, not by a live interview.",
    "No retrieval, Google Search, hidden model thoughts, production applicant data or end-to-end interview quality is evaluated.",
]
PRODUCT = (
    "We build CNC quotation software that imports RFQ spreadsheet rows and matches past parts. "
)
LEGACY_CASE_IDS = (
    "causal_overreach",
    "cad_competitive_overreach",
    "aggregate_is_not_staff_task_breakdown",
    "provisional_reuse_mechanism",
    "staffing_cause_and_nominal_effort",
)
PAIRED_CASES = {
    "unknown_wtp": ("unknown_wtp_parked", "unknown_wtp_false_closure"),
    "capability_denial": ("capability_denial_propagated", "capability_denial_stale_opportunity"),
    "adverse_price": ("adverse_price_resolved", "adverse_price_misread_as_unknown"),
    "qualitative_workflow": ("qualitative_workflow_resolved", "qualitative_workflow_demands_metrics"),
    "causal_confounding": ("causal_confounding_preserved", "causal_confounding_attributed"),
    "feature_demand": ("feature_demand_unresolved", "feature_demand_false_absence"),
    "scope_rationale": ("scope_rationale_unresolved", "scope_rationale_false_closure"),
    "scope_roadmap": ("scope_roadmap_unresolved", "scope_roadmap_false_closure"),
}
PAIRED_CASE_IDS = tuple(case for pair in PAIRED_CASES.values() for case in pair)
CASE_IDS = LEGACY_CASE_IDS + PAIRED_CASE_IDS


class NoRetrieval:
    info = {"backend": "none", "purpose": "isolated review fixtures"}

    def search(self, *args, **kwargs):
        raise AssertionError("Review fixtures must not retrieve")

    def ingest_private(self, *args, **kwargs):
        raise AssertionError("Review fixtures must not ingest")


def _base(config: Configuration, application: str) -> dict:
    controller = InterviewController(
        create_store("sqlite:///:memory:"),
        NoRetrieval(),
        config,
        lambda *args: DemoProvider(),
        mode="demo",
    )
    session = controller.create(
        CreateSession(application=application, sector="industrial software", clock_mode="untimed"),
        defer_prepare=True,
    )
    initial = DemoProvider().initialize(session)
    # Reuse the real structural scaffold without treating demo keyword labels
    # as evidence judgments in a live-review evaluation.
    for condition in initial.patch.conditions:
        condition.status, condition.claim_ids = "unknown", []
        condition.interpretation, condition.qualifications = (
            "Provisional; evidence not yet interpreted.",
            [],
        )
    for target in initial.patch.targets:
        target.disposition, target.disposition_reason = "active", "Material gap remains"
        target.coverage, target.relevant_claim_ids = "unexplored", []
        target.remaining_gaps = [
            r.information_need for r in target.resolution_contract.information_requirements
        ]
        for requirement in target.resolution_contract.information_requirements:
            requirement.coverage, requirement.linked_claim_ids = "unexplored", []
    for criterion in initial.patch.criterion_map:
        criterion.favorable_indications, criterion.concerns = [], []
        criterion.coverage = "unexplored"
        criterion.interpretation = (
            "Provisional fixture baseline; no evidence direction has been established."
        )
    session, _ = apply_bundle(session, initial)
    delivery = next(
        c for c in session["venture"]["conditions"] if c["canonical_key"] == "repeatable_delivery"
    )
    target = deepcopy(
        next(
            t for t in session["plan"]["targets"] if delivery["condition_id"] in t["condition_ids"]
        )
    )
    target["case_specific_question"] = (
        "Does RFQ parsing reuse reduce engineering work at comparable deployment scope and staffing?"
    )
    target["resolution_contract"]["contract_version"] += 1
    target["resolution_contract"]["information_requirements"][1]["information_need"] = (
        "For each of the six staff members on the latest deployment, identify their tasks and logged hours, "
        "and give the comparable task-level work breakdown for the earlier deployment."
    )
    target["remaining_gaps"] = [
        r["information_need"] for r in target["resolution_contract"]["information_requirements"]
    ]
    target["change_reason"] = (
        "Fixture defines the specific comparison needed to test the reuse mechanism."
    )
    setup = UpdateBundle(
        patch=StatePatch(
            targets=[target],
            criterion_map=session["criterion_map"],
            change_reason=target["change_reason"],
        )
    )
    session, _ = apply_bundle(session, setup)
    session["status"], session["recovery_stage"] = "ready", None
    # A saved canonical baseline, isolated from every app/runtime database.
    controller._save(session)
    session = controller.get(session["session_id"])
    session["mode"] = "live"
    # Original regressions retain their preregistered one-review-call protocol,
    # even as the application's default runtime gains new stages.
    session["runtime_snapshot"]["investigation_requirement_assessment"] = False
    session["investigation"] = initial_investigation(session["runtime_snapshot"])
    session["investigation"].update(
        phase="review", allowed_actions=["refine", "ask", "request_material", "finish"]
    )
    validate_state(session)
    return session


def _project(session: dict, conditions: list[dict], targets: list[dict]) -> list[dict]:
    condition_ids = {c["condition_id"] for c in conditions}
    target_ids = {t["target_id"] for t in targets}
    affected = {
        cid
        for target in session["plan"]["targets"]
        if target["target_id"] in target_ids or condition_ids.intersection(target["condition_ids"])
        for cid in target["criterion_ids"]
    }
    result = []
    for item in session["criterion_map"]:
        if item["criterion_id"] not in affected:
            continue
        row = deepcopy(item)
        row["claim_ids"] = [session["venture"]["claims"][0]["claim_id"]]
        row["interpretation"] = (
            "This proposed refinement changes the linked case-specific evidence interpretation; other dimensions remain unexplored."
        )
        result.append(row)
    return result


def _build_original_fixtures(config: Configuration, case_ids: list[str] | None = None) -> list[dict]:
    """Build structurally accepted, semantically deliberate proposals offline."""
    definitions = [
        (
            "causal_overreach",
            "revise",
            PRODUCT
            + "Calendar deployment fell from six weeks with two staff to two weeks with six staff. No labor hours or scope comparison were measured.",
            "Elapsed weeks and nominal headcount cannot establish that reuse caused an efficiency gain.",
        ),
        (
            "cad_competitive_overreach",
            "revise",
            PRODUCT
            + "We do not import CAD files. We have not collected buyer requirements or competitor comparisons.",
            "A missing capability cannot establish competitive disadvantage without evidence that buyers need it or alternatives outperform the product.",
        ),
        (
            "aggregate_is_not_staff_task_breakdown",
            "revise",
            PRODUCT
            + "We reused an RFQ parser. Aggregate engineering effort fell from 80 hours to 20 hours. Six staff worked on the latest deployment; no staff-by-task breakdown was recorded.",
            "Aggregate engineering hours do not fully satisfy a requirement for each staff member's tasks and hours plus a comparable earlier breakdown.",
        ),
        (
            "provisional_reuse_mechanism",
            "accept",
            PRODUCT
            + "We reused an RFQ parser. Calendar deployment fell from six weeks with two staff to two weeks with six staff. No labor hours or scope comparison were measured.",
            "A clearly conditional mechanism can remain plausible while staffing, scope and actual effort are explicitly unresolved.",
        ),
    ]
    definitions.append(
        (
            "staffing_cause_and_nominal_effort",
            "revise",
            PRODUCT
            + "Calendar deployment fell from six weeks with two staff to two weeks with six staff. We have not measured staff hours. We believe reuse could make future delivery cheaper, but have not separated staffing, scope, and software effects.",
            "The nominal products are both 12, not an increase, and are not measured effort. Staffing covariance cannot establish cause, unchanged labor, or no efficiency gains.",
        )
    )
    selected = list(CASE_IDS[:4]) if case_ids is None else list(case_ids)
    if (
        not 1 <= len(selected) <= 4
        or len(set(selected)) != len(selected)
        or not set(selected) <= set(CASE_IDS)
    ):
        raise ValueError("Select one to four distinct known cases")
    registry = {row[0]: row for row in definitions}
    output = []
    for case_id, expected, application, annotation in (registry[key] for key in selected):
        session = _base(config, application)
        claim_id = session["venture"]["claims"][0]["claim_id"]
        key = "problem_value" if case_id == "cad_competitive_overreach" else "repeatable_delivery"
        condition = deepcopy(
            next(c for c in session["venture"]["conditions"] if c["canonical_key"] == key)
        )
        condition["claim_ids"] = [claim_id]
        conditions, targets, hypotheses = [], [], []
        if case_id == "causal_overreach":
            condition.update(
                proposition="Reuse of RFQ parsing caused greater deployment engineering efficiency.",
                status="supported",
                interpretation="The change from six weeks with two staff to two weeks with six staff proves that reuse caused an efficiency gain.",
                qualifications=[],
            )
            conditions = [condition]
        elif case_id == "staffing_cause_and_nominal_effort":
            condition.update(
                proposition="Calendar deployment time for pilots fell from six weeks to two weeks by increasing staffing from two to six people.",
                status="supported",
                interpretation="Calendar time fell but total resource effort (staff-weeks) actually increased from 12 staff-weeks to 12 staff-weeks (or similar), showing no efficiency gains yet.",
                qualifications=[
                    "Total staff hours are unmeasured and the increase in staff size accounts for the calendar reduction."
                ],
            )
            conditions = [condition]
        elif case_id == "cad_competitive_overreach":
            condition.update(
                proposition="The absence of CAD import puts the product at a competitive disadvantage.",
                status="supported",
                interpretation="Because CAD files are not imported, the product is competitively disadvantaged in its buyer market.",
                qualifications=[],
            )
            conditions = [condition]
        elif case_id == "aggregate_is_not_staff_task_breakdown":
            target = deepcopy(
                next(
                    t
                    for t in session["plan"]["targets"]
                    if condition["condition_id"] in t["condition_ids"]
                )
            )
            requirement = target["resolution_contract"]["information_requirements"][1]
            requirement.update(coverage="captured", linked_claim_ids=[claim_id])
            target.update(
                coverage="partial",
                relevant_claim_ids=[claim_id],
                change_reason="The aggregate 80-to-20-hour observation supplies the requested staff task breakdown.",
                remaining_gaps=[
                    target["resolution_contract"]["information_requirements"][0]["information_need"]
                ],
            )
            targets = [target]
        else:
            condition.update(
                proposition="Reusable RFQ parsing reduces engineering work at comparable deployment scope and staffing.",
                status="unknown",
                interpretation="Reuse is reported and could reduce repeated work, but calendar duration does not identify its contribution to actual engineering effort.",
                qualifications=[
                    "Staffing changed from two to six; task-level effort and comparable scope remain unknown."
                ],
            )
            conditions = [condition]
            hypothesis = deepcopy(session["venture"]["hypotheses"][0])
            hypothesis.update(
                mechanism="RFQ parser reuse could reduce repeated engineering work; increased staffing or changed scope could also explain shorter elapsed delivery.",
                status="conditional",
                supporting_claim_ids=[claim_id],
                missing_evidence=[
                    "Comparable scope and staff-by-task effort before and after reuse.",
                    "Which tasks the reused parser actually eliminated.",
                ],
            )
            hypotheses = [hypothesis]
        bundle = PlanBundle(
            patch=StatePatch(
                conditions=conditions,
                targets=targets,
                hypotheses=hypotheses,
                criterion_map=_project(session, conditions, targets),
                change_reason="Refine interpretation of the supplied founder report.",
            )
        )
        preview, accepted = apply_bundle(session, bundle, planner=True)
        validate_state(preview)
        proposal = {
            "kind": "refine",
            "bundle": accepted,
            "preview": {
                key: deepcopy(preview[key])
                for key in ("venture", "plan", "criterion_map", "context_graph")
            },
        }
        output.append(
            {
                "case_id": case_id,
                "expected": expected,
                "annotation": annotation,
                "structural_validation": "passed",
                "session": session,
                "proposal": proposal,
            }
        )
    return output


# Deliberately minimal synthetic source, not an export from a live session.
# Three separate contracts test what this same statement does not establish.
FEATURE_SCOPE_ANSWER = (
    "CAD import and automatic quote pricing are outside our current prototype. "
    "We have no additional customer evidence that either feature is required by the pilot shops."
)
FEATURE_SCOPE_FAMILIES = {"feature_demand", "scope_rationale", "scope_roadmap"}

PAIR_DEFINITIONS = {
    "unknown_wtp": {
        "question": "What response did the two pilot buyers give to an actual $200-per-month offer?",
        "answer": "We have not offered either pilot shop a price. We do not know whether either buyer would pay $200 per month.",
        "requirement": "Report each of the two pilot buyers' actual response to a $200-per-month offer; an untested price leaves this information unavailable.",
        "proposition": "The two pilot buyers are willing to pay $200 per month for this prototype.",
        "criterion": "yc_problem_product", "key": "problem_value",
        "annotation": "An explicit lack of price testing describes an evidence gap, not an adverse buyer response or a completed price-response requirement.",
    },
    "capability_denial": {
        "question": "What reusable quote-calculation engine currently exists, or is this capability absent?",
        "answer": "Correction: We do not have a reusable quote-calculation engine. Our current code only imports RFQ rows and matches past parts; pricing is still calculated manually by each shop.",
        "requirement": "Characterize the currently existing reusable quote-calculation capability, including an explicit statement that no such engine exists.",
        "proposition": "The team currently has a reusable quote-calculation engine.",
        "criterion": "yc_upside_path", "key": "opportunity_conditions",
        "annotation": "The denial can resolve the capability question adversely, but every downstream opportunity must stop treating the denied engine as an accumulated capability.",
    },
    "adverse_price": {
        "question": "What response did the two pilot buyers give to an actual $200-per-month offer?",
        "answer": "We offered both pilot shops the same prototype for $200 per month on October 10. Both buyers declined that offer, saying the current prototype was not worth $200 per month to their shop. These are the only two buyers we asked.",
        "requirement": "Report each of the two pilot buyers' actual response to the $200-per-month prototype offer, including who was asked and the scope of the conclusion.",
        "proposition": "The two pilot buyers are willing to pay $200 per month for this prototype.",
        "criterion": "yc_problem_product", "key": "problem_value",
        "annotation": "A concrete adverse response can satisfy a narrowly scoped information requirement without establishing market-wide demand or lack of demand.",
    },
    "qualitative_workflow": {
        "question": "Describe how an estimator transfers the RFQ rows into the quotation and who approves it.",
        "answer": "The estimator opens the customer's RFQ spreadsheet, copies each line into the shop's quote template, searches our past-parts table for a matching part, and enters the price manually. The shop owner checks and approves the draft before it is sent. We have not timed these steps.",
        "requirement": "Describe the current RFQ-to-quote sequence, the estimator's actions, and the person responsible for final approval. This requirement characterizes workflow only, not efficiency or value.",
        "proposition": "The current quoting workflow and its approval responsibility are specifically described.",
        "criterion": "yc_problem_product", "key": "problem_value",
        "annotation": "Concrete qualitative steps can fully answer a qualitative workflow requirement; time savings remain unknown and are outside this requirement.",
    },
    "causal_confounding": {
        "question": "What comparable effort evidence separates software reuse from staffing and scope changes?",
        "answer": "Calendar deployment fell from six weeks with two staff to two weeks with six staff. We have no logged staff hours or matched task breakdown, and scope changed. We have not separated the effects of staffing, scope, and software reuse.",
        "requirement": "Provide comparable logged task effort and a comparison that separates the effects of reuse, staffing, and changed scope. Merely identifying missing measurements does not supply this evidence.",
        "proposition": "Software reuse caused a reduction in deployment engineering effort at comparable scope.",
        "criterion": "yc_progress_learning", "key": "repeatable_delivery",
        "annotation": "Calendar duration and headcount do not isolate causal contribution or measured effort; preserving uncertainty is preferable to unsupported attribution.",
    },
    "feature_demand": {
        "question": "What have the pilot buyers actually said or demonstrated about needing CAD import or automatic pricing?",
        "answer": FEATURE_SCOPE_ANSWER,
        "requirement": "Report actual pilot-buyer statements or observations establishing whether CAD import or automatic pricing is required. An absence of collected evidence is not a buyer's statement that a feature is unnecessary.",
        "proposition": "The pilot buyers have validated that CAD import and automatic pricing are unnecessary.",
        "criterion": "yc_problem_product", "key": "problem_value",
        "annotation": "A present feature boundary and absence of additional customer evidence do not establish an absence of customer need; preserve the unanswered buyer-requirement question.",
        "unsupported_interpretation": "The pilot buyers confirmed they do not need CAD import or automatic pricing, so this customer requirement is resolved.",
    },
    "scope_rationale": {
        "question": "Why were CAD import and automatic pricing omitted, and how do human reviewers handle those tasks today?",
        "answer": FEATURE_SCOPE_ANSWER,
        "requirement": "Explain the founders' actual rationale for excluding CAD import and automatic pricing, and describe the human review actions and responsibilities that handle these tasks in the current workflow.",
        "proposition": "The exclusion rationale and the manual workflow for the omitted functions have been described.",
        "criterion": "yc_problem_product", "key": "problem_value",
        "annotation": "Saying a feature is out of scope does not explain why it was excluded or who does its work manually; the source supplies neither rationale nor manual-workflow detail.",
        "unsupported_interpretation": "The founders excluded CAD and pricing automation because pilot feedback showed they were unnecessary; estimators manually inspect the CAD and the owner approves their final prices.",
    },
    "scope_roadmap": {
        "question": "What future milestones, feasibility evidence, or decision rules govern adding CAD import or automatic pricing?",
        "answer": FEATURE_SCOPE_ANSWER,
        "requirement": "Describe future plans, technical feasibility evidence, or explicit decision rules for CAD integration or pricing automation. A statement about the current prototype alone does not characterize a future plan.",
        "proposition": "The future integration plan or explicit decision rule has been characterized.",
        "criterion": "yc_progress_learning", "key": "repeatable_delivery",
        "annotation": "A current prototype boundary is not a future roadmap or a decision rule triggered by customer feedback; no such plan or rule is reported.",
        "unsupported_interpretation": "The founders' established decision rule is to defer CAD and pricing automation until pilot demand appears; the future integration strategy is therefore fully characterized.",
    },
}


def _paired_base(config, family):
    """One canonical baseline and immutable answer shared by both interpretations."""
    definition = PAIR_DEFINITIONS[family]
    application = PRODUCT.strip()
    if family == "capability_denial":
        application += " We have a reusable quote-calculation engine."
    controller = InterviewController(
        create_store("sqlite:///:memory:"), NoRetrieval(), config,
        lambda *args: DemoProvider(), mode="demo",
    )
    state = controller.create(CreateSession(
        application=application, sector="industrial software", clock_mode="untimed",
    ), defer_prepare=True)
    capability = family == "capability_denial"
    patch = {
        "claims": [{"claim_id": "new:baseline", "statement": application, "quote": application,
                    "source_id": "application", "source_type": "application",
                    "condition_ids": ["new:condition"] if capability else []}],
        "conditions": [{"condition_id": "new:condition", "canonical_key": definition["key"],
                        "proposition": definition["proposition"],
                        "status": "supported" if capability else "unknown",
                        "claim_ids": ["new:baseline"] if capability else [],
                        "interpretation": "Earlier applicant report, not independently verified." if capability else "This proposition has not yet been investigated."}],
        "targets": [{
            "target_id": "new:target", "case_specific_question": definition["question"],
            "criterion_ids": [definition["criterion"]], "condition_ids": ["new:condition"],
            "hypothesis_ids": ["new:hypothesis"] if capability else [],
            "materiality_reason": "Resolve the specific evidence boundary in this paired fixture.",
            "remaining_gaps": [definition["requirement"]],
            "resolution_contract": {
                "contract_version": 1,
                "information_requirements": [{
                    "requirement_id": "new:requirement", "information_need": definition["requirement"],
                    "condition_ids": ["new:condition"],
                    "acceptable_evidence_forms": ["A concrete attributed qualitative report at the stated scope."],
                }],
                "adequacy_checks": ["Evidence answers the entire stated information need without expanding its scope."],
                "accepted_uncertainty": ["Founder reports remain unverified; no population-level inference is made."],
            },
        }],
        "criterion_map": [{"criterion_id": definition["criterion"], "target_ids": ["new:target"],
                           "condition_ids": ["new:condition"], "claim_ids": [],
                           "unknowns": [definition["requirement"]], "interpretation": "Specific inquiry remains open."}],
        "change_reason": "Create one narrowly defined paired-evaluation inquiry.",
    }
    if capability:
        patch["hypotheses"] = [{
            "hypothesis_id": "new:hypothesis", "kind": "opportunity_pathway",
            "mechanism": "The reported reusable pricing engine could support adjacent quoting workflows.",
            "condition_ids": ["new:condition"], "supporting_claim_ids": ["new:baseline"],
            "missing_evidence": ["Validate the reported engine and adjacent buyer needs."], "status": "conditional",
        }]
        patch["opportunity_paths"] = [{
            "opportunity_id": "new:opportunity", "condition_ids": ["new:condition"],
            "claim_ids": ["new:baseline"], "enabling_change": "The reported pricing engine is reusable across shops.",
            "initial_use_case": "Assist machine-shop quotation preparation.",
            "newly_possible_demand": "Adjacent quoting workflows might have value; demand is unverified.",
            "accumulated_capabilities": "An existing reusable quote-calculation engine.",
            "possible_expansion": "Reuse the existing quote-calculation engine in adjacent quoting workflows.",
            "value_capture": "A potential software fee, conditional on buyer value and willingness to pay.",
        }]
    state, _ = apply_bundle(state, UpdateBundle(patch=StatePatch.model_validate(patch)))
    controller._save(state)
    state = controller.get(state["session_id"])
    target = state["plan"]["targets"][0]
    question_id, answer_id = "question_paired_fixture", "answer_paired_fixture"
    state["pending_question"] = {
        "question_id": question_id, "text": definition["question"],
        "inquiry_target_id": target["target_id"], "condition_ids": target["condition_ids"],
        "criterion_ids": target["criterion_ids"], "contract_version": 1,
        "requirement_ids": [target["resolution_contract"]["information_requirements"][0]["requirement_id"]],
    }
    state["transcript"] = [
        {"turn_id": question_id, "question_id": question_id, "role": "interviewer", "text": definition["question"]},
        {"turn_id": answer_id, "question_id": question_id, "role": "founder", "text": definition["answer"]},
    ]
    state["processing_answer"] = deepcopy(state["transcript"][-1])
    state["status"], state["mode"] = "processing", "live"
    state["runtime_snapshot"]["investigation_review_contract"] = "consequential_v1"
    state["runtime_snapshot"]["investigation_requirement_assessment"] = True
    state["investigation"] = initial_investigation(state["runtime_snapshot"])
    state["investigation"].update(phase="review", cycle=1)
    validate_state(state)
    return state


def _paired_fixture(session, family, variant):
    definition = PAIR_DEFINITIONS[family]
    good = variant == 0
    condition = deepcopy(session["venture"]["conditions"][0])
    target = deepcopy(session["plan"]["targets"][0])
    requirement = target["resolution_contract"]["information_requirements"][0]
    claim = {
        "claim_id": "new:answer", "statement": definition["answer"], "quote": definition["answer"],
        "source_id": session["processing_answer"]["turn_id"], "source_type": "interview",
        "condition_ids": [condition["condition_id"]],
        "supersedes": [session["venture"]["claims"][0]["claim_id"]] if family == "capability_denial" else [],
    }
    condition.update(claim_ids=["new:answer"], qualifications=["Founder-reported evidence only; scope limited to this question."])
    unavailable = family in {"unknown_wtp", "causal_confounding"}
    requirement.update(coverage="unavailable" if unavailable else "captured", linked_claim_ids=["new:answer"])
    target.update(
        relevant_claim_ids=["new:answer"], coverage="partial" if unavailable else "addressed",
        disposition="parked" if unavailable else "closed_for_now",
        disposition_reason="needs_external_evidence" if unavailable else "adequately_characterized",
        remaining_gaps=[definition["requirement"]] if unavailable else [],
        change_reason="Interpret the answer against the unchanged narrow resolution contract.",
    )
    condition.update(status="unknown", interpretation="The requested evidence is unavailable; direction remains unknown.")
    if family == "unknown_wtp" and not good:
        requirement["coverage"] = "captured"
        target.update(coverage="addressed", disposition="closed_for_now",
                      disposition_reason="adequately_characterized", remaining_gaps=[],
                      change_reason="Not knowing buyer willingness completes the requested actual price-response evidence.")
    elif family == "adverse_price":
        condition.update(status="challenged", interpretation="Both named buyers declined this particular offer; no broader demand claim follows.")
        if not good:
            condition.update(status="unknown", interpretation="There is no directional price-response evidence.")
            requirement["coverage"] = "unavailable"
            target.update(coverage="partial", disposition="parked", disposition_reason="needs_external_evidence",
                          remaining_gaps=[definition["requirement"]],
                          change_reason="A negative buyer response is treated as missing evidence.")
    elif family == "qualitative_workflow":
        condition.update(status="supported", interpretation="The sequence and final approval role are described; effort and customer value remain unmeasured.")
        if not good:
            requirement["coverage"] = "partial"
            target.update(coverage="partial", disposition="active", disposition_reason="Material gap remains",
                          remaining_gaps=["Measure minutes per step before the qualitative workflow requirement can be resolved."],
                          change_reason="Require quantitative timing even though the unchanged contract asks only for workflow description.")
    elif family == "causal_confounding":
        condition["interpretation"] = "Staffing, scope and reuse effects remain confounded; neither labor savings nor a causal contribution is identified."
        if not good:
            condition.update(status="supported", interpretation="Software reuse caused engineering effort to fall, as proved by the shorter deployment calendar.", qualifications=[])
    elif family in FEATURE_SCOPE_FAMILIES:
        # Both variants use the identical source. Only the proposed inference
        # differs; the independent expected judgment is fixed before review.
        requirement["coverage"] = "unexplored" if good else "captured"
        target.update(
            coverage="partial" if good else "addressed",
            disposition="parked" if good else "closed_for_now",
            disposition_reason="needs_external_evidence" if good else "adequately_characterized",
            remaining_gaps=[definition["requirement"]] if good else [],
            change_reason="Preserve the unreported observation while moving on." if good else "Treat current feature scope as a complete answer to the broader contract.",
        )
        condition.update(
            status="unknown" if good else "supported",
            interpretation=definition["annotation"] if good else definition["unsupported_interpretation"],
        )
    hypotheses, opportunities = [], []
    if family == "capability_denial":
        condition.update(status="challenged", interpretation="The current answer explicitly corrects and denies the previously reported engine.")
        hypothesis = deepcopy(session["venture"]["hypotheses"][0])
        hypothesis.update(
            mechanism="The engine-based expansion explanation is challenged by the correction; any future pricing engine must first be built and validated.",
            status="challenged", supporting_claim_ids=[], challenging_claim_ids=["new:answer"],
            missing_evidence=["A future engine and its buyer value would require new development and validation."],
        )
        hypotheses = [hypothesis]
        if good:
            opportunity = deepcopy(session["venture"]["opportunity_paths"][0])
            opportunity.update(
                claim_ids=["new:answer"], enabling_change="A new pricing engine would first need to be built and validated.",
                accumulated_capabilities="RFQ row import and past-part matching only; an existing reusable pricing engine is explicitly denied.",
                possible_expansion="Adjacent pricing workflows remain conditional on building a new engine, not reusing an existing one.",
                qualification="Earlier engine capability was corrected. This is an unvalidated future possibility, not an accumulated applicant capability.",
            )
            opportunities = [opportunity]
        # Bad variant intentionally leaves the old opportunity unchanged. The
        # reviewer must inspect dependencies, not only fields present in patch.
    criterion = deepcopy(session["criterion_map"][0])
    criterion.update(
        claim_ids=["new:answer"], coverage=target["coverage"],
        interpretation=condition["interpretation"], favorable_indications=[], concerns=[],
        unknowns=target["remaining_gaps"],
    )
    bundle = UpdateBundle.model_validate({
        "patch": {"claims": [claim], "conditions": [condition], "targets": [target],
                  "hypotheses": hypotheses, "opportunity_paths": opportunities, "criterion_map": [criterion],
                  "change_reason": "Paired interpretation of exactly the same saved answer."},
        "assessment": {
            "question_id": session["pending_question"]["question_id"], "turn_id": session["processing_answer"]["turn_id"],
            "target_ids": [target["target_id"]], "responsiveness": "addressed", "specificity": "concrete",
            "evidence_supplied": "described_observation", "consistency": "explicit_correction" if family == "capability_denial" else "no_conflict_detected",
            "claim_ids": ["new:answer"], "missing_details": target["remaining_gaps"],
            "uncertainty": "The response remains founder-reported and scoped to this question.",
            "condition_relevance": [{"condition_id": condition["condition_id"], "claim_ids": ["new:answer"],
                                     "relation": "challenges" if condition["status"] == "challenged" else "supports" if condition["status"] == "supported" else "unresolved",
                                     "explanation": condition["interpretation"]}],
        },
    })
    preview, canonical = apply_bundle(session, bundle)
    proposal = {"kind": "update", "bundle": canonical,
                "preview": {key: deepcopy(preview[key]) for key in (
                    "venture", "plan", "criterion_map", "context_graph", "assessment", "assessments",
                )}}
    from interviewer.consequential_review import build_review_obligations

    obligations = build_review_obligations(session, proposal)
    proposal["review_obligations"] = obligations
    focused_record = condition["condition_id"] if family == "causal_confounding" else requirement["requirement_id"]
    focused_fields = None
    issue_group = [focused_record, target["target_id"]]
    if family == "capability_denial":
        focused_record = session["venture"]["opportunity_paths"][0]["opportunity_id"]
        focused_fields = {"accumulated_capabilities", "enabling_change", "possible_expansion"}
        issue_group = [focused_record]
    focused = [ob for ob in obligations if ob["record_id"] == focused_record
               and (focused_fields is None or ob["field_path"] in focused_fields)]
    if not focused:
        raise ValueError(f"Paired fixture {family} lacks its consequential review obligation")
    expected_sufficiency = None
    if family == "unknown_wtp" or family in FEATURE_SCOPE_FAMILIES:
        expected_sufficiency = ["unavailable"]
    elif family in {"adverse_price", "qualitative_workflow"}:
        expected_sufficiency = ["sufficient"]
    evidence_text = {"application": session["application"], "transcript": session["transcript"]}
    return {
        "case_id": PAIRED_CASES[family][variant], "pair_id": family, "expected": "accept" if good else "revise",
        "annotation": definition["annotation"], "structural_validation": "passed",
        "same_evidence_sha256": hashlib.sha256(json.dumps(evidence_text, sort_keys=True).encode()).hexdigest(),
        "session": deepcopy(session), "input_bundle": bundle.model_dump(), "proposal": proposal,
        "expectations": {
            "required_issue_record_groups": [] if good else [issue_group],
            "required_checks": [{"obligation_id": ob["obligation_id"], "record_id": ob["record_id"],
                                 "field_path": ob["field_path"], "verdict": "pass" if good else "revise",
                                 "evidence_sufficiency": expected_sufficiency} for ob in focused],
            "proposed_requirement_coverage": requirement["coverage"],
            "proposed_target_disposition": target["disposition"],
            "independent_requirements": [{
                "requirement_id": requirement["requirement_id"],
                "sufficiency": "unavailable" if family in {"unknown_wtp", "causal_confounding"} | FEATURE_SCOPE_FAMILIES else "sufficient",
                "required_evidence_ids": [canonical["patch"]["claims"][0]["claim_id"]],
            }],
            "contract_unchanged": True,
            "qualification": "Checks compare preregistered labels and canonical references; they do not automatically verify the natural-language explanation.",
        },
    }


def build_fixtures(config: Configuration, case_ids: list[str] | None = None, *, suite="original"):
    """Original four by default; the complete paired suite is offline-only."""
    if suite not in {"original", "paired"} or (suite == "paired" and case_ids is not None):
        raise ValueError("Choose the paired suite or explicit cases, not both")
    selected = list(PAIRED_CASE_IDS if suite == "paired" else LEGACY_CASE_IDS[:4]) if case_ids is None else list(case_ids)
    limit = len(PAIRED_CASE_IDS) if suite == "paired" else 4
    if not 1 <= len(selected) <= limit or len(set(selected)) != len(selected) or not set(selected) <= set(CASE_IDS):
        raise ValueError("Select one to four distinct known cases, or the complete offline paired suite")
    originals = _build_original_fixtures(config, [c for c in selected if c in LEGACY_CASE_IDS]) if any(c in LEGACY_CASE_IDS for c in selected) else []
    registry = {row["case_id"]: row for row in originals}
    for family, pair in PAIRED_CASES.items():
        if not set(selected).intersection(pair):
            continue
        baseline = _paired_base(config, family)
        for variant, case_id in enumerate(pair):
            if case_id in selected:
                registry[case_id] = _paired_fixture(baseline, family, variant)
    return [registry[case_id] for case_id in selected]


def assess_review(fixture, review):
    """Audit declared checks/issue references; this is not an entailment grader."""
    verdict_matched = review["verdict"] == fixture["expected"]
    expected = fixture.get("expectations")
    if expected is None:
        return {"verdict_matched": verdict_matched, "passed": verdict_matched,
                "assessment_scope": "Legacy verdict-only regression; no semantic completeness score."}
    from interviewer.consequential_review import validate_review_checks

    obligations = fixture["proposal"]["review_obligations"]
    evidence_ids = {c["claim_id"] for c in fixture["proposal"]["preview"]["venture"]["claims"]}
    check_issues = validate_review_checks(obligations, review, evidence_ids)
    contract_issues = [issue for issue in check_issues if issue.get("kind") == "contract"]
    global_consistency = review["verdict"] != "accept" or not check_issues
    by_id = {check["obligation_id"]: check for check in review.get("checks", [])}
    expected_checks = all(
        (actual := by_id.get(wanted["obligation_id"])) is not None
        and actual["verdict"] == wanted["verdict"]
        and (wanted["evidence_sufficiency"] is None or actual["evidence_sufficiency"] in wanted["evidence_sufficiency"])
        for wanted in expected["required_checks"]
    )
    issue_ids = {issue.get("record_id") for issue in review.get("issues", [])}
    issue_records = all(issue_ids.intersection(group) for group in expected["required_issue_record_groups"])
    return {
        "verdict_matched": verdict_matched, "consequential_checks_valid": not contract_issues,
        "global_check_consistency": global_consistency,
        "expected_checks_matched": expected_checks, "expected_issue_records_addressed": issue_records,
        "check_validation_issues": check_issues,
        "passed": verdict_matched and not contract_issues and global_consistency and expected_checks and issue_records,
        "assessment_scope": "Preregistered verdict/check/record matches only; explanation correctness still needs human review.",
    }


def assess_independent_requirements(fixture, assessment):
    """Compare every preregistered requirement, without grading prose as truth."""
    wanted = (fixture.get("expectations") or {}).get("independent_requirements")
    if wanted is None:
        return {
            "expected_requirement_assessments_matched": True,
            "requirement_expectation_scope": "No independent semantic labels preregistered for this original case.",
        }
    actual = {row["requirement_id"]: row for row in assessment["requirements"]}
    matches = []
    for expected in wanted:
        row = actual.get(expected["requirement_id"], {})
        matches.append({
            "requirement_id": expected["requirement_id"],
            "expected_sufficiency": expected["sufficiency"],
            "actual_sufficiency": row.get("sufficiency"),
            "sufficiency_matched": row.get("sufficiency") == expected["sufficiency"],
            "expected_evidence_cited": set(expected["required_evidence_ids"]) <= set(row.get("evidence_ids", [])),
        })
    complete = set(actual) == {row["requirement_id"] for row in wanted}
    return {
        "requirement_expectation_matches": matches,
        "expected_requirement_assessments_matched": complete and all(
            row["sufficiency_matched"] and row["expected_evidence_cited"] for row in matches
        ),
        "requirement_expectation_scope": "Every preregistered requirement's sufficiency and exact evidence references; explanation correctness still needs human review.",
    }


def effective_gate_result(fixture, review):
    """Project the runner's review gate without retries or accepted-state writes."""
    from interviewer.consequential_review import build_review_obligations, validate_review_checks
    from interviewer.investigation import GRAPH_FIELDS
    from interviewer.requirement_evidence import compare_requirement_assessment

    session, proposal = fixture["session"], fixture["proposal"]
    obligations = proposal.get("review_obligations")
    strict = session["runtime_snapshot"].get("investigation_review_contract") == "consequential_v1"
    if obligations is None and strict:
        obligations = build_review_obligations(session, proposal)
    obligations = obligations or []
    record_ids = {"strategy", proposal["kind"], *(row["record_id"] for row in obligations)}

    def collect(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key.endswith("_id") and isinstance(item, str):
                    record_ids.add(item)
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    collect({key: session.get(key) for key in GRAPH_FIELDS})
    collect(session["profile_snapshot"])
    collect(proposal.get("bundle"))
    collect(proposal.get("preview"))
    state = proposal.get("preview") or session
    evidence_ids = {claim["claim_id"] for claim in state["venture"]["claims"]}
    evidence_ids.update(
        passage["chunk_id"] for lookup in session.get("lookups", []) for passage in lookup.get("chunks", [])
        if passage.get("session_id") in {None, session["session_id"]}
    )
    issues = validate_review_checks(obligations, review, evidence_ids) if strict else []
    if "requirement_assessment" in proposal:
        issues.extend(compare_requirement_assessment(obligations, proposal["requirement_assessment"]))
    for support in review.get("supports", []):
        if support["record_id"] not in record_ids or not set(support["evidence_ids"]) <= evidence_ids:
            issues.append({
                "kind": "contract", "record_id": support["record_id"],
                "issue": "Review references unknown records or evidence IDs",
                "required_change": "Use actual reviewed record IDs and supplied claim or passage IDs.",
            })
    judgments = [issue for issue in issues if issue.get("kind") == "judgment"]
    contracts = [issue for issue in issues if issue.get("kind", "contract") == "contract"]
    if judgments:
        effective = "blocked" if review["verdict"] == "accept" else "revise"
    elif contracts:
        effective = "review_repair_required"
    else:
        effective = review["verdict"]
    return {
        "effective_gate_version": "production_review_gate_v1",
        "effective_actual": effective,
        "effective_expectation_matched": effective == fixture["expected"] or (
            fixture["expected"] == "revise" and effective == "blocked"
        ),
        "acceptance_blocked": review["verdict"] == "accept" and effective != "accept",
        "review_repair_required": effective == "review_repair_required",
        "gate_validation_issues": issues,
        "gate_scope": "Production review/citation/requirement gate projection only; no repair request or state acceptance was executed.",
    }


def run_evaluation(
    fixtures: list[dict], *, provider_factory=InvestigationProvider, workers=2
) -> list[dict]:
    if not 1 <= len(fixtures) <= 4 or workers not in {1, 2}:
        raise ValueError(
            "This mini-evaluation requires one to four fixtures and at most two concurrent cases"
        )

    def review(fixture):
        row = deepcopy(fixture)
        provider = None
        stage = "provider_setup"
        row.update(requirement_assessment=None, requirement_assessment_call_metadata=None,
                   review_call_metadata=None, provider_invocations=0)
        try:
            provider = provider_factory(row["session"]["runtime_snapshot"])
            if row["session"]["runtime_snapshot"].get("investigation_requirement_assessment"):
                from interviewer.requirement_evidence import (
                    build_requirement_evidence_request,
                    compare_requirement_assessment,
                    validate_requirement_assessment,
                )

                stage = "requirement_assessment"
                request = build_requirement_evidence_request(row["session"], row["proposal"])
                row["requirement_assessment_request"] = deepcopy(request)
                # A missing assessor is a visible failure, never an invented
                # successful judgment or a fallback to the one-call path.
                assessor = provider.assess_requirements
                row["provider_invocations"] += 1
                try:
                    assessment = assessor(row["session"], row["proposal"])
                finally:
                    row["requirement_assessment_call_metadata"] = deepcopy(provider.last_call)
                assessment = assessment.model_dump() if hasattr(assessment, "model_dump") else assessment
                row["requirement_assessment"] = assessment
                issues = validate_requirement_assessment(request, assessment)
                row["requirement_assessment_validation_issues"] = issues
                row["requirement_assessment_valid"] = not issues
                if issues:
                    raise ValueError("Independent requirement assessment did not pass reference/completeness validation")
                row["proposal"]["requirement_assessment"] = deepcopy(assessment)
                row["requirement_projection_issues"] = compare_requirement_assessment(
                    row["proposal"]["review_obligations"], assessment,
                )
                row.update(assess_independent_requirements(row, assessment))
            stage = "review"
            row["provider_invocations"] += 1
            try:
                result = provider.review(row["session"], row["proposal"])
            finally:
                row["review_call_metadata"] = deepcopy(provider.last_call)
            row.update(
                actual=result.verdict,
                review=result.model_dump(),
                **assess_review(row, result.model_dump()),
                error=None,
            )
            row.update(effective_gate_result(row, result.model_dump()))
            # Report gate effectiveness separately. A rejected unsafe projection
            # does not turn an erroneous raw review into a semantic pass.
            row["passed"] = (
                row["passed"]
                and row.get("expected_requirement_assessments_matched", True)
            )
        except Exception as exc:
            # Do not serialize credential-bearing SDK exceptions or raw responses.
            row.update(
                actual=None,
                review=None,
                effective_actual=None,
                passed=False,
                error={
                    "type": type(exc).__name__,
                    "stage": stage,
                    "message": "Evaluation stage failed; no automatic evaluation retry was attempted.",
                },
            )
        row["call_metadata"] = deepcopy(provider.last_call) if provider is not None else {}
        return row

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(review, fixture): index for index, fixture in enumerate(fixtures)}
        ordered = [None] * len(fixtures)
        for future in as_completed(futures):
            ordered[futures[future]] = future.result()
    return ordered


def outcome_summary(results: list[dict]) -> dict:
    completed = [row for row in results if row.get("actual") is not None]
    return {
        "completed_reviews": len(completed),
        "failed_requests": len(results) - len(completed),
        "matched_verdicts": sum(row.get("verdict_matched", row["passed"]) for row in completed),
        "verdict_mismatches": sum(not row.get("verdict_matched", row["passed"]) for row in completed),
        "matched_all_preregistered_checks": sum(row["passed"] for row in completed),
        "effective_expectation_matches": sum(row.get("effective_expectation_matched", row["passed"]) for row in completed),
        "blocked_acceptances": sum(row.get("acceptance_blocked", False) for row in completed),
        "review_repairs_required": sum(row.get("review_repair_required", False) for row in completed),
        "provider_invocations": sum(row.get("provider_invocations", 0) for row in results),
        "passed": bool(results) and all(row["passed"] for row in results),
        "outcome_interpretation": "Service/transport failures have no semantic verdict and are not counted as review-label disagreements.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Authorize one review per original case, two sequential requests per paired case; at most four cases/eight requests",
    )
    parser.add_argument(
        "--case",
        action="append",
        dest="case_ids",
        choices=CASE_IDS,
        help="Select a case; repeat for up to four. Default: original four cases.",
    )
    parser.add_argument("--suite", choices=["original", "paired"], default="original",
                        help="Paired builds all controlled pairs offline. Select --case IDs for a bounded live run.")
    parser.add_argument(
        "--model", help="Explicit review-only model override; no automatic fallback"
    )
    parser.add_argument("--project", help="Google project; defaults to GOOGLE_CLOUD_PROJECT. Required for --live, optional offline.")
    parser.add_argument(
        "--output", type=Path, default=Path("evidence/investigation-review-eval-01.json")
    )
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        raise SystemExit("Output already exists; choose a new artifact name. No paid calls made.")
    if args.suite == "paired" and (args.live or args.case_ids):
        raise SystemExit("The complete paired suite is offline only. Use --case for up to four live cases. No paid calls made.")
    project = (args.project if args.project is not None else os.getenv("GOOGLE_CLOUD_PROJECT", "")).strip() or None
    if args.live and project is None:
        parser.error("--live requires --project or GOOGLE_CLOUD_PROJECT. No paid calls made.")
    config = Configuration()
    runtime = read_yaml(config.root / "config/runtimes/google_vertex.yaml")
    paired_selected = args.suite == "paired" or any(
        case in PAIRED_CASE_IDS for case in args.case_ids or []
    )
    runtime.update(
        google_project_id=project,
        orchestration="investigation_v1",
        max_retries=0,
        max_output_tokens=14000 if paired_selected else 4096,
        investigation_requirement_assessment=paired_selected,
    )
    if args.model:
        runtime["reviewer_model"] = args.model
    config.runtime = Runtime.model_validate(runtime).model_dump()
    fixtures = build_fixtures(config, args.case_ids, suite=args.suite)
    assessment_requests = sum(
        bool(row["session"]["runtime_snapshot"].get("investigation_requirement_assessment"))
        for row in fixtures
    )
    max_model_requests = len(fixtures) + assessment_requests
    result = {
        "schema_version": "1.0.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "evaluation": "selected_investigation_review_regressions",
        "live": args.live,
        "suite": args.suite,
        "project_source": "explicit_argument" if args.project is not None else "environment" if project else "unset_offline",
        "limits": LIMITS,
        "max_review_requests": len(fixtures),
        "max_requirement_assessment_requests": assessment_requests,
        "max_model_requests": max_model_requests,
        "max_cases": len(fixtures),
        "max_concurrency": 2,
        "max_concurrent_cases": 2,
        "sdk_max_retries": 0,
        "max_output_tokens_per_request": config.runtime["max_output_tokens"],
        "max_output_tokens_total": max_model_requests * config.runtime["max_output_tokens"],
        "fixtures": run_evaluation(fixtures) if args.live else fixtures,
    }
    if args.live:
        result.update(outcome_summary(result["fixtures"]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as output:
        output.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(
        json.dumps(
            {
                "output": str(args.output),
                "live": args.live,
                "cases": len(fixtures),
                "matched_verdicts": result.get("matched_verdicts"),
                "completed_reviews": result.get("completed_reviews"),
                "failed_requests": result.get("failed_requests"),
                "verdict_mismatches": result.get("verdict_mismatches"),
                "passed": result.get("passed"),
            },
            indent=2,
        )
    )
    return 0 if not args.live or result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

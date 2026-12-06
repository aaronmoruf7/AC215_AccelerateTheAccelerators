"""Scripted interview simulator, isolated from the live adapter and core ports.

These limited deterministic heuristics demonstrate pipeline behavior. They are
not live-model results or evidence of general interview quality.
"""

from __future__ import annotations

import re
import time
from copy import deepcopy
from dataclasses import dataclass

from .models import (
    AnswerAssessment,
    BusinessField,
    Candidate,
    Claim,
    Classification,
    Condition,
    ConditionRelevance,
    ContextNode,
    CriterionAssessment,
    GraphEdge,
    Hypothesis,
    InformationRequirement,
    InquiryTarget,
    KnowledgeNeed,
    OpportunityPath,
    PlanBundle,
    ResolutionContract,
    StatePatch,
    UpdateBundle,
)
from .ports import ProviderError


def _records(session: dict, group: str, key: str) -> list[dict]:
    return session.get(group, {}).get(key, [])


def _profile(session: dict) -> dict:
    return session["profile_snapshot"]


def _criteria_for(session: dict, *keys: str) -> list[str]:
    return [
        c["criterion_id"]
        for c in _profile(session)["criteria"]
        if set(c.get("core_conditions", [])) & set(keys)
    ]


def _pending(session: dict) -> dict:
    return session.get("pending_question") or session.get("prepared_question") or {}


@dataclass(frozen=True)
class SectorScript:
    key: str
    aliases: tuple[str, ...]
    evidence_key: str
    proposition: str
    requirements: tuple[str, str]
    opening: str
    followup: str
    knowledge_query: str
    limitation: str


# These are demonstration probes, not official interview questions or expertise.
SCRIPTS = (
    SectorScript(
        "biotech",
        ("biotech", "preclinical", "therapeutic", "clinical", "assay"),
        "evidence_validity",
        "The reported experimental progress is characterized at its actual evidence stage.",
        (
            "Describe the experimental system, comparator and observed result, or explicitly state no result is available.",
            "State whether evidence comes from preclinical work or people, and what remains unestablished.",
        ),
        "What result from your most recent experiment changed your view, and what evidence stage does it represent?",
        "Which experimental comparison supports that result, and what remains untested in people?",
        "preclinical versus clinical evidence experimental systems comparators human studies",
        "Preclinical observations do not establish human efficacy or safety; no universal revenue requirement.",
    ),
    SectorScript(
        "hardware",
        ("hardware", "preorder", "pre-order", "manufactur", "device", "units sold"),
        "evidence_validity",
        "Reported commercial progress distinguishes fulfilled units, preorders and production readiness.",
        (
            "Define what the reported order or sales count measures, or state that there are no orders.",
            "Distinguish shipped/fulfilled units from reservations or preorders and state remaining production uncertainty.",
        ),
        "What does your reported order or sales progress represent in terms of fulfilled units versus preorders?",
        "Which of those units have actually been delivered, and what does the remaining order count mean?",
        "hardware prototype production plan fulfilled delivery preorder distinction",
        "Preorders are not fulfilled sales; public guidance cannot establish refundability or applicant supplier commitments.",
    ),
    SectorScript(
        "machine_learning",
        ("machine learning", "machine_learning", " ai ", "model", "benchmark", " llm"),
        "evidence_validity",
        "Reported model performance is characterized against a baseline and its actual deployment conditions.",
        (
            "Describe the evaluation task, comparison baseline and observed result, or explicitly state no evaluation is available.",
            "Distinguish offline/benchmark evidence from the actual deployed workflow and state transfer limitations.",
        ),
        "How does your strongest evaluation result compare with the baseline in the workflow customers would actually use?",
        "What has been measured in the deployed workflow, as distinct from the offline benchmark?",
        "machine learning baseline model metrics product metrics offline benchmark deployment mismatch",
        "An offline benchmark does not establish deployed value, demand, economics or defensibility.",
    ),
    SectorScript(
        "industrial_software",
        ("industrial", "software", "deployment", "connector", "staff", "b2b"),
        "repeatable_delivery",
        "Comparable deployments show a concrete reusable asset or measured effort learning, rather than calendar speed alone.",
        (
            "Describe a concrete asset reused between comparable deployments, or explicitly state that work remains bespoke.",
            "State measured effort and comparison limits when claiming improvement; an explicit absence of reuse is sufficient adverse characterization.",
        ),
        "What concrete part of the last deployment transferred to the next customer, and what effort evidence is available?",
        "Can you describe one reused component and any logged effort for comparable deployments?",
        "early manual delivery learning reuse elapsed duration staffing actual logged effort",
        "Nominal staffing and elapsed weeks do not establish actual labor hours or efficiency.",
    ),
    SectorScript(
        "general",
        (),
        "progress_learning",
        "The venture's reported progress has a defined observation, comparison and limitations.",
        (
            "Describe a specific observed change and its comparison, or explicitly state there is no observed progress yet.",
            "State what the observation establishes and what remains an assumption.",
        ),
        "What specific observation from building or testing most changed your understanding of the customer problem?",
        "What comparison supports that observation, and what remains an assumption?",
        "startup customer observation learning evidence comparison assumptions",
        "A founder assertion remains attributed and unverified; qualitative observations may be concrete.",
    ),
)


def _script(session: dict) -> SectorScript:
    declared = " " + session.get("sector", "").lower() + " "
    application = " " + session.get("application", "").lower() + " "
    for text in (declared, application):
        # A customer industry alone does not make a software product hardware.
        # Explicit product descriptors precede the broad manufacturing fallback.
        if re.search(r"\b(?:industrial|software|saas)\b", text) and not re.search(
            r"\b(?:hardware|device|preorders?)\b", text
        ):
            return next(s for s in SCRIPTS if s.key == "industrial_software")
        if re.search(r"\b(?:ai|llm|machine learning)\b", text) and not re.search(
            r"\b(?:hardware|device|preorders?)\b", text
        ):
            return next(s for s in SCRIPTS if s.key == "machine_learning")
        for script in SCRIPTS[:-1]:
            if any(alias in text for alias in script.aliases):
                return script
    return SCRIPTS[-1]


def _is_unknown(text: str, skip: bool = False) -> bool:
    return skip or bool(
        re.search(
            r"\b(don['’]?t know|do not know|cannot (?:provide|supply|say)|can['’]?t (?:provide|supply|say)|"
            r"don['’]?t have|do not have|no data|not (?:measured|tracked|tracking)|unsure|unknown|decline)\b",
            text.lower(),
        )
    )


def _evidence_flags(script: SectorScript, text: str) -> tuple[bool, bool, bool]:
    """Return observed detail, adequate limits, adverse characterization.

    Literal token patterns are limited fixture heuristics; no semantic claim is
    made that they generalize. Full text stays available to the human reviewer.
    """
    text = text.lower()
    if script.key == "industrial_software":
        negative = bool(
            re.search(
                r"(?:every|each|all).*bespoke|no (?:components?|assets?).*(?:transfer|reus)|nothing.*reus|not reus|rebuilt.*(?:each|every)|no reus",
                text,
            )
        )
        reused = bool(
            re.search(
                r"\b(?:we|team) reused\b|\breused (?:the |a |our |one )?(?:same )?"
                r"(?:connector|component|module|mapping|asset)\b|\bsame connector\b|\bshared component\b",
                text,
            )
        )
        effort = bool(
            re.search(
                r"\b\d+(?:\.\d+)?\s*(?:engineering\s+)?(?:hours?|person-days?)\b|\blogged effort\b",
                text,
            )
        )
        return reused or negative, (reused and effort) or negative, negative
    if script.key == "hardware":
        no_orders = bool(re.search(r"no (?:orders|sales|preorders|units)", text))
        defined = bool(re.search(r"pre.?orders?|reservations?|fulfilled|shipped|delivered", text))
        delivery = bool(
            re.search(
                r"shipped|delivered|fulfilled|none.*(?:ship|deliver)|zero.*(?:ship|deliver)", text
            )
        )
        adverse = no_orders or bool(
            re.search(
                r"(?:no|none|zero|not|0)\b.{0,35}(?:ship|deliver|fulfill)|(?:ship|deliver|fulfill).{0,15}\b(?:none|zero|0)\b",
                text,
            )
        )
        return defined or no_orders, delivery or no_orders, adverse
    if script.key == "biotech":
        experimental = bool(re.search(r"assay|mice|mouse|animal|cells?|experiment", text))
        comparator = bool(re.search(r"control|versus|compared (?:with|to)|against", text))
        outcome = bool(
            re.search(
                r"improv|reduc|increas|decreas|no (?:effect|result)|failed|did not.*work", text
            )
        )
        observed = experimental and comparator and outcome
        stage = bool(
            re.search(
                r"preclinical|pre-clinical|human|people|patients?|clinical trial|in vitro", text
            )
        )
        adverse = bool(
            re.search(
                r"no (?:effect|improvement)|failed|did not.*(?:improve|work)|not effective", text
            )
        )
        return observed, stage, adverse
    if script.key == "machine_learning":
        comparison = bool(
            re.search(r"baseline|compar|benchmark|accuracy|precision|recall|error rate", text)
        )
        deployed = bool(
            re.search(r"deploy|production|offline|real.world|live users?|not.*tested", text)
        )
        adverse = bool(
            re.search(r"worse|failed|no improvement|did not.*improve|underperform", text)
        )
        return comparison, deployed, adverse
    observed = bool(
        re.search(
            r"customer|user|observ|test|built|learn|interview|no (?:users?|progress)|failed", text
        )
    )
    limits = bool(
        re.search(
            r"compar|before|after|remain|unknown|assum|unverified|not yet|no (?:users?|progress)|failed",
            text,
        )
    )
    adverse = bool(re.search(r"no (?:users?|progress)|failed|not useful|no value", text))
    return observed, limits, adverse


def _criterion_projection(
    session: dict, targets: list[dict], conditions: list[dict]
) -> list[CriterionAssessment]:
    output = []
    for criterion in _profile(session)["criteria"]:
        matches = [t for t in targets if criterion["criterion_id"] in t["criterion_ids"]]
        ids = {c for t in matches for c in t["condition_ids"]}
        selected = [c for c in conditions if c["condition_id"] in ids]
        claims = sorted({c for t in matches for c in t.get("relevant_claim_ids", [])})
        addressed = matches and all(t["coverage"] == "addressed" for t in matches)
        partial = any(t["coverage"] != "unexplored" for t in matches)
        output.append(
            CriterionAssessment(
                criterion_id=criterion["criterion_id"],
                target_ids=[t["target_id"] for t in matches],
                condition_ids=sorted(ids),
                claim_ids=claims,
                favorable_indications=[
                    c["interpretation"] for c in selected if c["status"] == "supported"
                ],
                concerns=[c["interpretation"] for c in selected if c["status"] == "challenged"],
                unknowns=[gap for t in matches for gap in t.get("remaining_gaps", [])]
                or ([] if addressed else ["This criterion has not been adequately characterized."]),
                interpretation="Scripted demo projection of supplied evidence; no admissions judgment.",
                coverage="addressed" if addressed else "partial" if partial else "unexplored",
            )
        )
    return output


class DemoProvider:
    """A deterministic, explicitly labeled pipeline harness with limited rules."""

    def __init__(self, runtime: dict | None = None):
        self.runtime = runtime or {}
        self.last_call: dict = {}

    def _record(self, operation: str, started: float) -> None:
        self.last_call = {
            "provider": "scripted_demo",
            "model": "none",
            "reasoning_effort": None,
            "operation": operation,
            "latency_seconds": time.monotonic() - started,
            "usage": None,
            "decision_experiment_mode": "off",
            "limitation": "Deterministic limited heuristics; not live-model or general interview-quality evidence.",
        }

    def initialize(self, session: dict) -> UpdateBundle:
        started = time.monotonic()
        script = _script(session)
        app_id = session.get("application_source_id", "application")
        application = session["application"]
        keys = [
            "problem_value",
            "execution_capability",
            "distinctive_insight",
            "progress_learning",
            "repeatable_delivery",
            "evidence_validity",
            "opportunity_conditions",
            "critical_dependency",
            "program_milestone",
            "resource_fit",
        ]
        propositions = {
            "problem_value": "A particular customer workflow has a described problem and value mechanism.",
            "execution_capability": "The team has described relevant execution and ownership of the next critical task.",
            "distinctive_insight": "A specific reported observation explains the proposed approach.",
            "progress_learning": "A concrete observed change has informed the team's next action.",
            "repeatable_delivery": "Delivery learning or reusable assets could transfer across comparable customers.",
            "evidence_validity": "The scope and limitations of the reported evidence are characterized.",
            "opportunity_conditions": "A conditional expansion path has an enabling capability and an identified demand test.",
            "critical_dependency": "A material obstacle has a concrete next test or decision rule.",
            "program_milestone": "An observable next milestone is defined for an illustrative three-month program.",
            "resource_fit": "A specific program resource is linked to the next milestone through a concrete mechanism.",
        }
        propositions[script.evidence_key] = script.proposition
        conditions = [
            Condition(condition_id=f"new:c_{key}", canonical_key=key, proposition=propositions[key])
            for key in keys
        ]
        claim = Claim(
            claim_id="new:application_claim",
            statement=application,
            quote=application,
            source_id=app_id,
            source_type="application",
        )
        claims = [claim]
        if session.get("team_context"):
            claims.append(
                Claim(
                    claim_id="new:team_claim",
                    statement=session["team_context"],
                    quote=session["team_context"],
                    source_id=session.get("team_context_source_id", "team_context"),
                    source_type="team_context",
                    condition_ids=["new:c_execution_capability"],
                )
            )

        def target(
            key: str,
            question: str,
            condition_keys: list[str],
            requirements: list[str],
            priority: int = 2,
        ) -> InquiryTarget:
            condition_ids = [f"new:c_{item}" for item in condition_keys]
            return InquiryTarget(
                target_id=f"new:t_{key}",
                case_specific_question=question,
                criterion_ids=_criteria_for(session, *condition_keys),
                condition_ids=condition_ids,
                materiality_reason=f"Characterize {key.replace('_', ' ')} for the supplied {script.key.replace('_', ' ')} proposition under the active mandate.",
                priority=priority,
                remaining_gaps=requirements,
                resolution_contract=ResolutionContract(
                    information_requirements=[
                        InformationRequirement(
                            requirement_id=f"new:r_{key}_{i}",
                            information_need=need,
                            condition_ids=condition_ids,
                            acceptable_evidence_forms=[
                                "Specific attributed founder description, including an adverse result.",
                                "Explicit inability or decline is recorded as unavailable and may justify parking.",
                            ],
                        )
                        for i, need in enumerate(requirements)
                    ],
                    adequacy_checks=[
                        "Each requested distinction is characterized, including an adverse result; unknown information is not fabricated."
                    ],
                    accepted_uncertainty=[
                        "Founder reports are unverified; independent confirmation can remain outstanding."
                    ],
                    external_verification_needs=[
                        "Relevant original materials or records when useful to a human reviewer."
                    ],
                    reopening_triggers=[
                        "A material new observation or correction changes the characterization."
                    ],
                ),
                reopening_triggers=[
                    "A correction or new material evidence changes the earlier interpretation."
                ],
            )

        targets = [
            target(
                "evidence",
                script.proposition,
                [script.evidence_key, "progress_learning"],
                list(script.requirements),
                3,
            ),
            target(
                "value",
                "Which specific user workflow and observed need justify the proposed product?",
                ["problem_value", "distinctive_insight"],
                [
                    "Describe one user/workflow and observed problem or state that it is still an assumption."
                ],
            ),
            target(
                "opportunity",
                "What accumulated capability or enabling change could open a larger use case?",
                ["opportunity_conditions"],
                [
                    "State a conditional expansion mechanism and the specific demand evidence needed before believing it."
                ],
            ),
        ]
        generic = _profile(session)["profile_id"] == "generic_accelerator_demo"
        if generic:
            targets += [
                target(
                    "milestone",
                    "What observable result would make the illustrative next three months useful?",
                    ["program_milestone", "critical_dependency"],
                    [
                        "Describe a concrete three-month milestone and an observable decision or completion criterion."
                    ],
                    3,
                ),
                target(
                    "resources",
                    "Which illustrative program resource could remove the milestone's main obstacle?",
                    ["resource_fit"],
                    ["Name a useful resource and explain how it helps the proposed milestone."],
                    3,
                ),
            ]
        else:
            targets += [
                target(
                    "execution",
                    "What relevant capability has the team demonstrated and who owns the next critical task?",
                    ["execution_capability"],
                    [
                        "Describe a concrete achievement or task ownership and its relevance to the next step."
                    ],
                ),
                target(
                    "dependency",
                    "Which unresolved obstacle could change the venture's next decision?",
                    ["critical_dependency"],
                    [
                        "Name a specific obstacle and the next observation or experiment that could resolve it."
                    ],
                ),
            ]
        hypotheses = [
            Hypothesis(
                hypothesis_id="new:h_current",
                kind="current_business_explanation",
                mechanism="The reported progress may reflect useful learning; its evidential meaning must be characterized.",
                condition_ids=[f"new:c_{script.evidence_key}"],
                missing_evidence=list(script.requirements),
            ),
            Hypothesis(
                hypothesis_id="new:h_opportunity",
                kind="opportunity_pathway",
                mechanism="If capabilities accumulate and transfer, a larger use case may become feasible; customer demand remains to be established.",
                condition_ids=["new:c_opportunity_conditions", f"new:c_{script.evidence_key}"],
                missing_evidence=["Specific enabling capability and evidence of adjacent demand."],
            ),
        ]
        if script.key == "industrial_software":
            hypotheses.append(
                Hypothesis(
                    hypothesis_id="new:h_staffing",
                    kind="current_business_explanation",
                    mechanism="Shorter calendar delivery may reflect changed staffing or scope rather than reusable assets; explanations may coexist.",
                    condition_ids=["new:c_repeatable_delivery"],
                    missing_evidence=[
                        "Comparable scope, actual effort and a concrete transferred asset."
                    ],
                )
            )
        targets[0].hypothesis_ids = [
            h.hypothesis_id for h in hypotheses if h.kind == "current_business_explanation"
        ]
        targets[2].hypothesis_ids = ["new:h_opportunity"]
        classifications = [
            Classification(
                label=script.key,
                confidence="tentative",
                basis="Scripted keyword routing only; user correction takes precedence.",
            )
        ]
        if session.get("sector"):
            classifications.insert(
                0,
                Classification(
                    label=session["sector"], confidence="reported", basis="User-provided sector."
                ),
            )
        if session.get("stage"):
            classifications.append(
                Classification(
                    label=session["stage"], confidence="reported", basis="User-provided stage."
                )
            )
        patch = StatePatch(
            claims=claims,
            conditions=conditions,
            hypotheses=hypotheses,
            targets=targets,
            business=[
                BusinessField(
                    name="supplied_proposition",
                    value=application,
                    claim_ids=[claim.claim_id],
                    basis="reported",
                )
            ],
            classifications=classifications,
            opportunity_paths=[
                OpportunityPath(
                    opportunity_id="new:o_conditional",
                    enabling_change="To be specified by the founder.",
                    initial_use_case="The application describes the initial proposition; its user workflow still needs characterization.",
                    newly_possible_demand="Unestablished; requires a specific customer observation.",
                    accumulated_capabilities="Unestablished; investigate what learning or asset could transfer.",
                    possible_expansion="Conditional adjacent use case, not a forecast.",
                    value_capture="Unknown; no business-model assumptions imposed.",
                    condition_ids=["new:c_opportunity_conditions"],
                )
            ],
            change_reason="Scripted demonstration initialization from immutable application data.",
        )
        # Do not ask the initial evidence probe if the application already supplies it.
        detail, limits, adverse = _evidence_flags(script, application)
        if detail:
            first = patch.targets[0]
            first.relevant_claim_ids = [claim.claim_id]
            first.coverage = "addressed" if limits else "partial"
            for requirement in first.resolution_contract.information_requirements:
                requirement.coverage = "captured" if limits else "partial"
                requirement.linked_claim_ids = [claim.claim_id]
            if limits:
                first.disposition = "closed_for_now"
                first.disposition_reason = "adequately_characterized"
                first.remaining_gaps = []
                condition = next(c for c in conditions if c.canonical_key == script.evidence_key)
                condition.status = "challenged" if adverse else "supported"
                condition.claim_ids = [claim.claim_id]
                condition.interpretation = (
                    "The application reports a specific adverse finding."
                    if adverse
                    else "The application supplies the requested evidence distinction; the underlying observation remains unverified."
                )
                condition.qualifications = [
                    script.limitation,
                    "Scripted characterization requires human review.",
                ]
                claim.condition_ids = [condition.condition_id]
        patch.criterion_map = _criterion_projection(
            session, [t.model_dump() for t in targets], [c.model_dump() for c in conditions]
        )
        needs = [
            KnowledgeNeed(
                route="retrieve_domain",
                query=script.knowledge_query,
                target_ids=[targets[0].target_id],
                condition_ids=targets[0].condition_ids,
                expected_use="Supply an actual source passage about the evidence distinction; never verify this applicant.",
                reason="The case-specific evidence contract benefits from stage/sector context.",
            )
        ]
        self._record("initialize", started)
        return UpdateBundle(patch=patch, knowledge_needs=needs)

    def update(self, session: dict, answer_event: dict) -> UpdateBundle:
        started = time.monotonic()
        script = _script(session)
        pending = _pending(session)
        targets = deepcopy(_records(session, "plan", "targets"))
        conditions = deepcopy(_records(session, "venture", "conditions"))
        target_id = pending.get("inquiry_target_id")
        target = next((t for t in targets if t["target_id"] == target_id), None)
        if target is None:
            raise ProviderError(
                "The scripted provider requires a pending question linked to an existing target."
            )
        text = answer_event.get("text", "")
        lowered = text.lower()
        skip = answer_event.get("skip", False)
        unavailable = _is_unknown(text, skip)
        turn_id = answer_event["turn_id"]
        correction = bool(
            re.search(
                r"\bcorrection\b|\bcorrect (?:that|my|our)\b|\bi meant\b|\bactually\b|\brebuilt\b",
                lowered,
            )
        )
        evidence_condition = next(
            c for c in conditions if c["canonical_key"] == script.evidence_key
        )
        evidence_target = next(
            t for t in targets if evidence_condition["condition_id"] in t["condition_ids"]
        )
        correction_matches_evidence = correction and bool(
            re.search(
                r"connector|reus|rebuilt|pre.?order|ship|deliver|clinical|benchmark|offline|deployment",
                lowered,
            )
        )
        affected = evidence_target if correction_matches_evidence else target
        previous_disposition = affected["disposition"]
        relevant = affected["condition_ids"]
        prior_claims = _records(session, "venture", "claims")
        old_ids = affected.get("relevant_claim_ids", [])
        supersedes = (
            [c["claim_id"] for c in prior_claims if c["claim_id"] in old_ids][-1:]
            if correction_matches_evidence
            else []
        )
        claim_id = "new:answer_claim"
        claims = (
            []
            if not text.strip()
            else [
                Claim(
                    claim_id=claim_id,
                    statement=text,
                    quote=text,
                    source_id=turn_id,
                    source_type="interview",
                    condition_ids=relevant,
                    supersedes=supersedes,
                )
            ]
        )
        linked = [claim_id] if claims else []
        affected["relevant_claim_ids"] = list(
            dict.fromkeys(affected.get("relevant_claim_ids", []) + linked)
        )
        affected["trigger_claim_ids"] = linked
        detail, limits, adverse = _evidence_flags(script, text)
        is_evidence = affected["target_id"] == evidence_target["target_id"]
        # Other targets intentionally use narrow per-target evidence patterns.
        if not is_evidence:
            keys = {c["canonical_key"] for c in conditions if c["condition_id"] in relevant}
            if "program_milestone" in keys:
                detail = bool(
                    re.search(
                        r"pilot|prototype|experiment|deliver|launch|test|validat|complete|achieve|ship",
                        lowered,
                    )
                )
                limits = bool(
                    re.search(
                        r"three months|3 months|90 days|by |within|success|\d|measur|criteria|result",
                        lowered,
                    )
                )
            elif "resource_fit" in keys:
                detail = bool(
                    re.search(
                        r"mentor|introduc|expert|customer|supplier|lab|resource|partner", lowered
                    )
                )
                limits = bool(
                    re.search(
                        r"help|because|so that|enable|reach|test|milestone|connect|pilot|remove",
                        lowered,
                    )
                )
            elif "opportunity_conditions" in keys:
                detail = bool(re.search(r"if |could|expand|adjacent|transfer|reus|enable", lowered))
                limits = bool(
                    re.search(r"customer|demand|test|evidence|interview|need|pay", lowered)
                )
            elif "execution_capability" in keys:
                detail = bool(
                    re.search(
                        r"built|develop|deliver|experiment|prototype|designed|led|engineer", lowered
                    )
                )
                limits = bool(re.search(r"i |we |team|founder|owner|lead|responsib|next", lowered))
            elif "critical_dependency" in keys:
                detail = bool(
                    re.search(
                        r"obstacle|depend|need|risk|block|uncertain|supplier|regulat", lowered
                    )
                )
                limits = bool(
                    re.search(r"test|experiment|next|decid|verify|confirm|measure", lowered)
                )
            else:
                detail = bool(re.search(r"customer|user|buyer|operator|patient|workflow", lowered))
                limits = bool(
                    re.search(
                        r"problem|pain|need|time|cost|cannot|manual|observ|interview", lowered
                    )
                )
            adverse = bool(
                re.search(r"no (?:demand|value|users|customers)|not useful|failed", lowered)
            )

        reopened = correction_matches_evidence and previous_disposition in {
            "closed_for_now",
            "parked",
        }
        if reopened:
            affected["disposition"] = "active"
            affected["disposition_reason"] = (
                "Material correction requires renewed characterization."
            )
            affected["coverage"] = "partial"
            affected["change_reason"] = (
                f"Reopened from {previous_disposition}: the new founder correction changes earlier evidence."
            )
            affected["remaining_gaps"] = [
                "Clarify what the correction changes and which earlier comparison remains valid."
            ]
            for req in affected["resolution_contract"]["information_requirements"]:
                req["coverage"] = "partial"
                req["linked_claim_ids"] = linked
        elif unavailable:
            affected["disposition"] = "parked"
            affected["disposition_reason"] = "founder_unavailable_or_declined"
            affected["coverage"] = "partial"
            affected["change_reason"] = (
                "Founder explicitly could not provide the requested information during this interview."
            )
            affected["remaining_gaps"] = [
                r["information_need"]
                for r in affected["resolution_contract"]["information_requirements"]
            ]
            for req in affected["resolution_contract"]["information_requirements"]:
                if req["coverage"] != "captured":
                    req["coverage"] = "unavailable"
                    req["linked_claim_ids"] = linked
        elif detail and limits:
            affected["disposition"] = "closed_for_now"
            affected["disposition_reason"] = "adequately_characterized"
            affected["coverage"] = "addressed"
            affected["change_reason"] = (
                "The supplied answer characterizes the required distinction, including an adverse outcome where applicable."
            )
            affected["remaining_gaps"] = []
            for req in affected["resolution_contract"]["information_requirements"]:
                req["coverage"] = "captured"
                req["linked_claim_ids"] = linked
        else:
            affected["coverage"] = "partial" if text.strip() else affected["coverage"]
            affected["change_reason"] = (
                "A material information gap remains; a focused follow-up may characterize it."
            )
            for i, req in enumerate(affected["resolution_contract"]["information_requirements"]):
                has_detail = detail if i == 0 else limits
                if has_detail:
                    req["coverage"] = "captured"
                    req["linked_claim_ids"] = linked
                elif text.strip() and req["coverage"] != "captured":
                    req["coverage"] = "partial"
                    req["linked_claim_ids"] = linked
            affected["remaining_gaps"] = [
                r["information_need"]
                for r in affected["resolution_contract"]["information_requirements"]
                if r["coverage"] != "captured"
            ]
            asked_count = sum(
                1
                for d in session.get("decisions", [])
                if (d.get("selected") or {}).get("inquiry_target_id") == affected["target_id"]
            )
            if asked_count >= 2:
                affected["disposition"] = "parked"
                affected["disposition_reason"] = "deferred_low_priority"
                affected["change_reason"] = (
                    "Two scripted probes left this gap unresolved; defer it rather than repeat the same request."
                )

        changed_conditions = []
        relations = {}
        for condition in conditions:
            if condition["condition_id"] not in relevant:
                continue
            relation = "unresolved"
            condition["claim_ids"] = list(dict.fromkeys(condition.get("claim_ids", []) + linked))
            if is_evidence and condition["condition_id"] != evidence_condition["condition_id"]:
                condition["status"] = "unknown"
                condition["interpretation"] = (
                    "This evidence distinction alone does not establish the broader progress or learning condition."
                )
            elif unavailable:
                condition["status"] = "unknown"
                condition["interpretation"] = (
                    "The founder cannot presently provide the requested information; this is not unfavorable evidence by itself."
                )
            elif adverse:
                condition["status"] = "challenged"
                condition["interpretation"] = (
                    "The founder reports an adverse characterization; preserve the exact supplied statement and its limitations."
                )
                relation = "challenges"
            elif detail and limits:
                condition["status"] = "supported"
                condition["interpretation"] = (
                    "The founder supplies the requested concrete characterization; support is limited to that attributed report."
                )
                relation = "supports"
            else:
                condition["status"] = "unknown"
                condition["interpretation"] = (
                    "The supplied statement does not yet characterize the material distinction."
                )
            condition["qualifications"] = [
                "Founder-reported and unverified.",
                script.limitation,
                "Interpretation generated by limited scripted heuristics; human review required.",
            ]
            relations[condition["condition_id"]] = relation
            changed_conditions.append(Condition.model_validate(condition))
        assessment = AnswerAssessment(
            question_id=answer_event.get("question_id")
            or pending.get("question_id")
            or pending.get("candidate_id", ""),
            turn_id=turn_id,
            target_ids=list(dict.fromkeys([target["target_id"], affected["target_id"]])),
            responsiveness="not_answered"
            if skip
            else "addressed"
            if unavailable or detail
            else "partial",
            specificity="not_applicable"
            if unavailable
            else "concrete"
            if detail and limits
            else "partial"
            if detail
            else "unspecified",
            evidence_supplied="not_applicable"
            if unavailable
            else "described_observation"
            if detail
            else "assertion_only",
            consistency="explicit_correction"
            if correction_matches_evidence
            else "no_conflict_detected",
            claim_ids=linked,
            missing_details=affected["remaining_gaps"],
            uncertainty="Scripted demonstration assessment. Attribution is not verification; no founder-quality score.",
            condition_relevance=[
                ConditionRelevance(
                    condition_id=c,
                    relation=relations[c],
                    claim_ids=linked,
                    explanation="Limited interpretation of the exact founder answer.",
                )
                for c in relevant
            ],
        )
        changed_hypotheses = []
        for hypothesis in _records(session, "venture", "hypotheses"):
            if not set(hypothesis["condition_ids"]) & set(relevant):
                continue
            hypothesis = deepcopy(hypothesis)
            hypothesis["missing_evidence"] = list(affected["remaining_gaps"])
            # Competing explanations and conditional opportunity paths remain
            # open even when one narrow evidence target has been characterized.
            if (
                hypothesis["kind"] == "current_business_explanation"
                and "staffing" not in hypothesis["mechanism"].lower()
            ):
                hypothesis["status"] = (
                    "challenged_report"
                    if adverse
                    else "unknown"
                    if unavailable
                    else "reported_characterization"
                    if detail and limits
                    else "conditional"
                )
                link_key = "challenging_claim_ids" if adverse else "supporting_claim_ids"
                if detail and not unavailable:
                    hypothesis[link_key] = list(dict.fromkeys(hypothesis[link_key] + linked))
            changed_hypotheses.append(Hypothesis.model_validate(hypothesis))
        patch = StatePatch(
            claims=claims,
            conditions=changed_conditions,
            hypotheses=changed_hypotheses,
            targets=[InquiryTarget.model_validate(affected)],
            criterion_map=_criterion_projection(session, targets, conditions),
            change_reason=affected["change_reason"],
        )
        self._record("update", started)
        program_needed = bool(_profile(session).get("allowed_source_ids")) and not any(
            lookup.get("route") == "retrieve_program" for lookup in session.get("lookups", [])
        )
        return UpdateBundle(
            patch=patch,
            assessment=assessment,
            knowledge_needs=[
                KnowledgeNeed(
                    route="retrieve_program"
                    if program_needed
                    else "reuse_context"
                    if session.get("context_nodes") or session.get("context_graph")
                    else "no_lookup",
                    query="interview progress learning users challenges founders do not know answer"
                    if program_needed
                    else "",
                    target_ids=[affected["target_id"]],
                    condition_ids=relevant,
                    expected_use="Connect the criterion interpretation to the selected program's actual public guidance; not applicant verification."
                    if program_needed
                    else "Retain existing guidance; the next need is a direct founder clarification or another active target.",
                    reason="A program-specific public basis has not yet been retrieved in this session."
                    if program_needed
                    else "This answer does not require new general expertise to interpret its literal supplied evidence.",
                )
            ],
        )

    def plan(self, session: dict, passages: list[dict]) -> PlanBundle:
        started = time.monotonic()
        script = _script(session)
        targets = _records(session, "plan", "targets")
        conditions = _records(session, "venture", "conditions")
        condition_keys = {c["condition_id"]: c["canonical_key"] for c in conditions}
        order = _profile(session)["question_priority_policy"]["criterion_order"]
        active = [t for t in targets if t["disposition"] == "active"]
        active.sort(
            key=lambda t: (
                min((order.index(c) for c in t["criterion_ids"] if c in order), default=999),
                -t["priority"],
                t["target_id"],
            )
        )
        # Keep a genuinely incomplete evidence probe ahead of a generic broad probe
        # for the YC fixture, but honor generic milestone/resource priorities.
        if _profile(session)["profile_id"] == "yc_public_guidance":
            active.sort(
                key=lambda t: (
                    script.evidence_key not in {condition_keys[c] for c in t["condition_ids"]},
                )
            )
        nodes, edges = [], []
        existing_chunks = {
            chunk
            for node in session.get("context_graph", {}).get("nodes", [])
            for chunk in node.get("source_chunk_ids", [])
        }
        for i, passage in enumerate(passages[:3]):
            chunk_id = passage.get("chunk_id")
            text = passage.get("text") or passage.get("content") or ""
            if not chunk_id or not text or chunk_id in existing_chunks:
                continue
            node_id = f"new:context_{i}"
            nodes.append(
                ContextNode(
                    node_id=node_id,
                    kind="evidence_standard",
                    text=text[:600],
                    source_chunk_ids=[chunk_id],
                    basis="direct_statement",
                    applicability=f"Retrieved context for {script.key}; relevance still needs human review.",
                    qualification=passage.get("interpretation_limit")
                    or "General context; not evidence that this applicant satisfies a condition.",
                    as_of=passage.get("as_of") or passage.get("publication_date"),
                    geography=passage.get("geography"),
                )
            )
            if active:
                edges.append(
                    GraphEdge(
                        edge_id=f"new:context_edge_{i}",
                        relation="informs_target",
                        source_id=node_id,
                        target_id=active[0]["target_id"],
                        source_refs=[chunk_id],
                        qualification="Source informs an evidence distinction, never applicant verification.",
                    )
                )
        candidates = []
        questions = [t for t in session.get("transcript", []) if t.get("role") == "interviewer"]
        for i, target in enumerate(active[:3]):
            keys = {condition_keys[c] for c in target["condition_ids"]}
            requirements = target["resolution_contract"]["information_requirements"]
            remaining = [
                r for r in requirements if r["coverage"] not in {"captured", "not_applicable"}
            ] or requirements
            partial = target["coverage"] == "partial"
            if "Reopened from" in target.get("change_reason", ""):
                question = "What changes in the earlier comparison after that correction, and which part still holds?"
            elif script.evidence_key in keys and "progress_learning" in keys:
                question = script.followup if partial else script.opening
            elif "program_milestone" in keys:
                question = (
                    "What observable milestone would you aim to reach during an illustrative three-month program?"
                    if not partial
                    else "What observable result would tell you that this milestone was achieved?"
                )
            elif "resource_fit" in keys:
                question = (
                    "Which illustrative program resource would most help that milestone, and how would it help?"
                    if not partial
                    else "What specific obstacle would that resource remove for the milestone?"
                )
            elif "opportunity_conditions" in keys:
                question = (
                    "What capability could open an adjacent use case, and what customer evidence would you need before pursuing it?"
                    if not partial
                    else "What observation would make you pursue or abandon that conditional expansion?"
                )
            elif "execution_capability" in keys:
                question = (
                    "What has your team built that demonstrates the capability needed for the next critical task?"
                    if not partial
                    else "Who owns the next critical task, and which prior work shows they can attempt it?"
                )
            elif "critical_dependency" in keys:
                question = (
                    "Which unresolved obstacle most affects your next decision, and what would you test next?"
                    if not partial
                    else "What result from that test would change your next decision?"
                )
            else:
                question = (
                    "What did you observe in one specific user's workflow that led you to this product?"
                    if not partial
                    else "What does that user do today, and which part of the workflow would your product change?"
                )
            seen = any(q.get("text") == question for q in questions)
            repeat = None
            if seen:
                # A request is a separate useful action; the founder may skip it.
                question = (
                    "Could you provide a concrete example or material for this remaining gap: "
                    + remaining[0]["information_need"]
                )
                repeat = "The earlier response left this recorded information requirement unresolved; request one concrete example or a skip."
            candidates.append(
                Candidate(
                    candidate_id=f"new:candidate_{i}",
                    action="request_material" if seen else "ask",
                    purpose="explore_opportunity"
                    if "opportunity_conditions" in keys
                    else "clarify"
                    if partial
                    else "test_current_explanation",
                    inquiry_target_id=target["target_id"],
                    condition_ids=target["condition_ids"],
                    criterion_ids=target["criterion_ids"],
                    requirement_ids=[r["requirement_id"] for r in remaining],
                    contract_version=target["resolution_contract"]["contract_version"],
                    text=question,
                    rationale=f"For {', '.join(target['criterion_ids'])}, characterize this target's remaining distinction: {remaining[0]['information_need']}",
                    answer_distinction="A concrete positive or negative characterization can close this target; unavailable evidence can park it without a founder penalty.",
                    source_chunk_ids=[p["chunk_id"] for p in passages[:3] if p.get("chunk_id")],
                    mandate_relevance=3 if i == 0 else 2,
                    discrimination=3 if partial else 2,
                    answerability=2,
                    burden=1,
                    estimated_seconds=45,
                    repeat_justification=repeat,
                )
            )
        if not candidates:
            candidates = [
                Candidate(
                    candidate_id="new:finish",
                    action="finish",
                    purpose="finish",
                    rationale="No active material target has a feasible remaining scripted action; parked gaps remain visible.",
                )
            ]
        self._record("plan", started)
        return PlanBundle(context_nodes=nodes, context_edges=edges, candidates=candidates)

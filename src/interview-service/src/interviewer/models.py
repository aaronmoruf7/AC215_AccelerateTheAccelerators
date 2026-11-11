"""Versioned domain contracts; no provider, database, or web dependencies here.

The model proposes changes. The controller owns IDs, provenance checks, transitions,
budget enforcement, and atomic commits. A schema-valid response is not proof of truth.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Claim(Record):
    claim_id: str
    statement: str
    quote: str
    source_id: str
    source_type: Literal["application", "interview", "team_context"]
    condition_ids: list[str] = Field(default_factory=list)
    supersedes: list[str] = Field(default_factory=list)
    period: str | None = None
    units: str | None = None
    provenance: Literal["founder_reported_unverified"] = "founder_reported_unverified"


class Condition(Record):
    condition_id: str
    proposition: str
    canonical_key: str
    status: Literal["supported", "challenged", "mixed", "unknown"] = "unknown"
    claim_ids: list[str] = Field(default_factory=list)
    interpretation: str = "Unexplored"
    qualifications: list[str] = Field(default_factory=list)


class Hypothesis(Record):
    hypothesis_id: str
    kind: Literal["current_business_explanation", "opportunity_pathway"]
    mechanism: str
    condition_ids: list[str]
    supporting_claim_ids: list[str] = Field(default_factory=list)
    challenging_claim_ids: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    status: str = "conditional"


class OpportunityPath(Record):
    opportunity_id: str
    enabling_change: str
    initial_use_case: str
    newly_possible_demand: str
    accumulated_capabilities: str
    possible_expansion: str
    value_capture: str
    condition_ids: list[str]
    claim_ids: list[str] = Field(default_factory=list)
    qualification: str = "Conditional pathway; not a forecast or verified demand."


class InformationRequirement(Record):
    requirement_id: str
    information_need: str
    condition_ids: list[str]
    acceptable_evidence_forms: list[str] = Field(default_factory=list)
    linked_claim_ids: list[str] = Field(default_factory=list)
    coverage: Literal["unexplored", "captured", "partial", "unavailable", "not_applicable"] = (
        "unexplored"
    )


class ResolutionContract(Record):
    contract_version: int = 1
    information_requirements: list[InformationRequirement]
    adequacy_checks: list[str]
    accepted_uncertainty: list[str] = Field(default_factory=list)
    external_verification_needs: list[str] = Field(default_factory=list)
    reopening_triggers: list[str] = Field(default_factory=list)


class InquiryTarget(Record):
    target_id: str
    case_specific_question: str
    criterion_ids: list[str]
    condition_ids: list[str]
    hypothesis_ids: list[str] = Field(default_factory=list)
    materiality_reason: str
    priority: int = Field(default=2, ge=0, le=3)
    resolution_contract: ResolutionContract
    relevant_claim_ids: list[str] = Field(default_factory=list)
    coverage: Literal["unexplored", "partial", "addressed", "not_applicable"] = "unexplored"
    disposition: Literal["active", "closed_for_now", "parked"] = "active"
    disposition_reason: str = "Material gap remains"
    remaining_gaps: list[str] = Field(default_factory=list)
    reopening_triggers: list[str] = Field(default_factory=list)
    change_reason: str = "Initial inquiry"
    trigger_claim_ids: list[str] = Field(default_factory=list)


class BusinessField(Record):
    name: str
    value: str
    claim_ids: list[str] = Field(default_factory=list)
    basis: Literal["reported", "inferred", "unknown"] = "unknown"


class Classification(Record):
    label: str
    confidence: Literal["tentative", "reported", "unknown"]
    basis: str


class ConditionRelevance(Record):
    condition_id: str
    relation: Literal["supports", "challenges", "mixed", "no_bearing", "unresolved"]
    claim_ids: list[str]
    explanation: str


class AnswerAssessment(Record):
    question_id: str
    turn_id: str
    target_ids: list[str]
    responsiveness: Literal["addressed", "partial", "unclear", "not_answered"]
    specificity: Literal["concrete", "partial", "unspecified", "not_applicable"]
    evidence_supplied: Literal[
        "assertion_only", "described_observation", "linked_material", "not_applicable"
    ]
    consistency: Literal[
        "no_conflict_detected", "possible_conflict", "explicit_correction", "insufficient_context"
    ]
    claim_ids: list[str]
    missing_details: list[str]
    uncertainty: str
    condition_relevance: list[ConditionRelevance] = Field(default_factory=list)


class KnowledgeNeed(Record):
    route: Literal[
        "retrieve_program", "retrieve_domain", "retrieve_venture", "reuse_context", "no_lookup"
    ]
    query: str
    target_ids: list[str]
    condition_ids: list[str]
    expected_use: str
    reason: str


class CriterionAssessment(Record):
    criterion_id: str
    target_ids: list[str]
    condition_ids: list[str]
    claim_ids: list[str]
    favorable_indications: list[str] = Field(default_factory=list)
    concerns: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    interpretation: str
    coverage: Literal["addressed", "partial", "unexplored", "not_applicable"] = "unexplored"


class ContextNode(Record):
    node_id: str
    kind: Literal[
        "concept",
        "business_mechanism",
        "evidence_standard",
        "market_observation",
        "forecast_or_thesis",
    ]
    text: str
    source_chunk_ids: list[str]
    basis: Literal["direct_statement", "source_backed_generalization", "model_inference"]
    applicability: str
    qualification: str
    as_of: str | None = None
    geography: str | None = None


class GraphEdge(Record):
    edge_id: str
    relation: Literal[
        "addresses_criterion",
        "tests_condition",
        "requires",
        "supports",
        "challenges",
        "specifies_need",
        "could_distinguish",
        "supersedes",
        "depends_on",
        "distinguished_from",
        "supported_by_source",
        "informs_target",
        "informs_interpretation",
    ]
    source_id: str
    target_id: str
    basis: Literal["direct_statement", "source_backed_generalization", "model_inference"] = (
        "model_inference"
    )
    source_refs: list[str] = Field(default_factory=list)
    qualification: str = "Interpretation, not independently verified."


class Candidate(Record):
    candidate_id: str
    action: Literal["ask", "request_material", "finish"]
    purpose: Literal[
        "clarify", "test_current_explanation", "explore_opportunity", "fill_gap", "finish"
    ]
    inquiry_target_id: str | None = None
    condition_ids: list[str] = Field(default_factory=list)
    criterion_ids: list[str] = Field(default_factory=list)
    requirement_ids: list[str] = Field(default_factory=list)
    contract_version: int | None = None
    text: str | None = None
    rationale: str
    answer_distinction: str = ""
    source_chunk_ids: list[str] = Field(default_factory=list)
    mandate_relevance: int = Field(default=2, ge=0, le=3)
    discrimination: int = Field(default=2, ge=0, le=3)
    answerability: int = Field(default=2, ge=0, le=3)
    burden: int = Field(default=1, ge=0, le=3)
    estimated_seconds: int = Field(default=45, ge=1, le=600)
    blocking_ambiguity: bool = False
    repeat_justification: str | None = None


class StatePatch(Record):
    """Append claims; upsert other records by ID with a reason. New IDs use new:prefix."""

    claims: list[Claim] = Field(default_factory=list)
    conditions: list[Condition] = Field(default_factory=list)
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    opportunity_paths: list[OpportunityPath] = Field(default_factory=list)
    targets: list[InquiryTarget] = Field(default_factory=list)
    business: list[BusinessField] = Field(default_factory=list)
    classifications: list[Classification] = Field(default_factory=list)
    criterion_map: list[CriterionAssessment] = Field(default_factory=list)
    change_reason: str = "No semantic changes"


class UpdateBundle(Record):
    patch: StatePatch
    assessment: AnswerAssessment | None = None
    knowledge_needs: list[KnowledgeNeed] = Field(default_factory=list)


class PlanBundle(Record):
    patch: StatePatch = Field(default_factory=StatePatch)
    context_nodes: list[ContextNode] = Field(default_factory=list)
    context_edges: list[GraphEdge] = Field(default_factory=list)
    candidates: list[Candidate] = Field(default_factory=list, max_length=3)


class CreateSession(Record):
    profile_id: str = "yc_public_guidance"
    application: str = Field(min_length=20, max_length=30000)
    team_context: str = Field(default="", max_length=10000)
    sector: str = Field(default="", max_length=300)
    stage: str = Field(default="", max_length=300)
    clock_mode: Literal["elapsed_target", "untimed"] = "elapsed_target"


class ReserveSession(CreateSession):
    idempotency_key: str = Field(
        min_length=8, max_length=200, pattern=r"^[A-Za-z0-9][A-Za-z0-9:._/-]*$",
        description="Stable gateway-owned key, such as application:<UUID>; never reuse for changed input.",
    )


class RevisionRequest(Record):
    expected_revision: int = Field(ge=0)


class AnswerRequest(RevisionRequest):
    client_message_id: str = Field(min_length=8, max_length=100)
    answer: str = Field(default="", max_length=20000)
    skip: bool = False

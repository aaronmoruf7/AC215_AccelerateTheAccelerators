"""Small reasoning contracts for the opt-in investigation engine.

The model selects an action; the runner owns permissions, budgets, validation,
evidence review, persistence and release. These contracts contain no tool calls.
"""

from typing import Literal

from pydantic import Field, model_validator

from .models import Candidate, Record

InvestigationAction = Literal[
    "research",
    "retrieve_program",
    "retrieve_domain",
    "retrieve_venture",
    "refine",
    "ask",
    "request_material",
    "finish",
]


class StrategyAlternative(Record):
    action: InvestigationAction
    reason: str = Field(min_length=1)


class StrategyDecision(Record):
    action: InvestigationAction
    rationale: str = Field(min_length=1)
    target_ids: list[str] = Field(default_factory=list)
    condition_ids: list[str] = Field(default_factory=list)
    query: str = ""
    expected_information: str = ""
    alternatives: list[StrategyAlternative] = Field(default_factory=list, max_length=3)
    candidate: Candidate | None = None

    @model_validator(mode="after")
    def coherent_action(self):
        if self.action in {"ask", "request_material"}:
            if self.candidate is None or self.candidate.action != self.action:
                raise ValueError("An interview action requires its exact matching candidate")
            if (
                not self.candidate.inquiry_target_id
                or self.candidate.inquiry_target_id not in self.target_ids
            ):
                raise ValueError("The chosen candidate must identify a listed inquiry target")
        elif self.candidate is not None:
            raise ValueError("Only ask/request_material actions contain a candidate")
        if self.action in {"research", "retrieve_program", "retrieve_domain", "retrieve_venture"}:
            if not self.query.strip() or not self.expected_information.strip():
                raise ValueError("Research and retrieval need a query and expected information")
        return self


class ReviewIssue(Record):
    record_id: str | None = None
    issue: str = Field(min_length=1)
    required_change: str = Field(min_length=1)


class ReviewSupport(Record):
    record_id: str
    evidence_ids: list[str]
    explanation: str = Field(min_length=1)


class ReviewCheck(Record):
    obligation_id: str
    verdict: Literal["pass", "revise", "uncertain"]
    evidence_ids: list[str] = Field(default_factory=list)
    explanation: str = Field(min_length=1)
    evidence_sufficiency: Literal[
        "sufficient", "partial", "unavailable", "not_applicable", "not_assessed"
    ] = "not_assessed"
    remaining_gap: str = ""
    correction_resolution: Literal["corrected", "retained_with_reason", "not_applicable"] = (
        "not_applicable"
    )


class LegacyEvidenceReview(Record):
    verdict: Literal["accept", "revise"]
    summary: str = Field(min_length=1)
    issues: list[ReviewIssue] = Field(default_factory=list, max_length=8)
    supports: list[ReviewSupport] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def coherent_verdict(self):
        if self.verdict == "accept" and self.issues:
            raise ValueError("An accepted proposal cannot retain unresolved review issues")
        if self.verdict == "revise" and not self.issues:
            raise ValueError("A revision request must identify a concrete issue and change")
        return self


class EvidenceReview(LegacyEvidenceReview):
    checks: list[ReviewCheck] = Field(default_factory=list)

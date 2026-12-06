"""Small core interfaces for embedding the interview engine in another workflow.

These contracts depend only on the typed domain models, not a web framework,
provider SDK, retrieval implementation or database driver. Storage keeps its
existing interface in storage.py.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Protocol, TypeAlias

from .models import PlanBundle, UpdateBundle

if TYPE_CHECKING:
    from .investigation_models import EvidenceReview, StrategyDecision
    from .requirement_evidence import RequirementEvidenceAssessment


class ProviderError(RuntimeError):
    """A sanitized provider failure that the controller may show and retry."""

    def __init__(self, message: str):
        super().__init__(message)
        self.public_message = message


class ReasoningProvider(Protocol):
    """Synchronous reasoning boundary; the controller owns persistence and release."""

    last_call: dict[str, Any]

    def initialize(self, session: dict) -> UpdateBundle: ...
    def update(self, session: dict, answer_event: dict) -> UpdateBundle: ...
    def plan(self, session: dict, passages: list[dict]) -> PlanBundle: ...


class RetrievalPort(Protocol):
    """Scoped retrieval used by the core; policy filters remain explicit."""

    def ingest_private(self, session_id: str, text: str, source_id: str, title: str) -> dict: ...
    def search(self, query: str, **filters) -> list[dict]: ...


class InvestigationReasoningPort(Protocol):
    """Model judgments only; execution and acceptance belong to the engine."""

    last_call: dict[str, Any]

    def initialize(self, session: dict) -> UpdateBundle: ...
    def update(self, session: dict, answer_event: dict) -> UpdateBundle: ...
    def refine(self, session: dict, passages: list[dict]) -> PlanBundle: ...
    def strategy(self, session: dict) -> StrategyDecision: ...
    def assess_requirements(self, session: dict, proposal: dict) -> RequirementEvidenceAssessment: ...
    def review(self, session: dict, proposal: dict) -> EvidenceReview: ...


class ResearchPort(Protocol):
    """A bounded research operation returning provenance-bearing public context."""

    last_call: dict[str, Any]

    def research(self, session: dict, request: dict) -> dict: ...


ProviderFactory: TypeAlias = Callable[[str, dict | None], ReasoningProvider]

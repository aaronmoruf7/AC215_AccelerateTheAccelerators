"""Operator-controlled configuration and immutable per-session snapshots."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .paths import asset_root

# Compatibility for the standalone evidence scripts. Runtime constructors resolve afresh.
ROOT = asset_root()


def digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


class ExtensibleConfig(BaseModel):
    # Config metadata may grow; execution-critical fields below remain validated.
    model_config = ConfigDict(extra="allow")


class Criterion(ExtensibleConfig):
    criterion_id: str
    definition: str
    core_conditions: list[str]
    source_refs: list[str] = Field(default_factory=list)
    mapping_origin: str


class InterviewFormat(ExtensibleConfig):
    time_target_seconds: int = Field(gt=0)
    max_turns: int = Field(gt=0, le=30)


class PriorityPolicy(ExtensibleConfig):
    criterion_order: list[str]


class ProgramProfile(ExtensibleConfig):
    profile_id: str
    version: str
    name: str
    source_basis: str
    criteria: list[Criterion] = Field(min_length=1)
    interview_format: InterviewFormat
    question_priority_policy: PriorityPolicy
    allowed_source_ids: list[str]
    allowed_retrieval_scopes: list[str]

    @model_validator(mode="after")
    def valid_priorities(self):
        ids = [c.criterion_id for c in self.criteria]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate criterion ID")
        if set(self.question_priority_policy.criterion_order) != set(ids):
            raise ValueError("Priority ordering must contain every criterion exactly once")
        if len(self.question_priority_policy.criterion_order) != len(ids):
            raise ValueError("Duplicate criterion in priority ordering")
        return self


class Runtime(ExtensibleConfig):
    version: str
    provider: Literal["openai", "google_vertex"] = "openai"
    updater_model: str
    planner_model: str
    summarizer_model: str
    reviewer_model: str | None = Field(
        default=None,
        min_length=1,
        description="Explicit investigation review model override; otherwise uses planner_model. A separate review request is not independent proof.",
    )
    reasoning_effort: Literal["low", "medium", "high", "xhigh", "max"]
    reviewer_reasoning_effort: Literal["low", "medium", "high"] | None = Field(
        default=None,
        description="Explicit investigation review-only thinking override; generators and source-only assessment retain reasoning_effort. Pinned per session.",
    )
    timeout_seconds: float = Field(gt=0, le=180)
    max_retries: int = Field(ge=0, le=3)
    max_output_tokens: int = Field(ge=1000, le=64000)
    decision_experiment_mode: Literal["off", "offline_shadow"] = "off"
    google_project_id: str | None = None
    google_location: str = "global"
    google_api_version: Literal["v1"] = "v1"
    include_thoughts: Literal[False] = False
    orchestration: Literal["legacy", "investigation_v1"] = "legacy"
    investigation_max_calls: int = Field(default=24, ge=6, le=40)
    investigation_max_research: int = Field(default=2, ge=0, le=4)
    investigation_max_retrieval: int = Field(default=2, ge=0, le=4)
    investigation_max_refinements: int = Field(default=2, ge=1, le=4)
    investigation_max_repairs: int = Field(default=2, ge=0, le=3)
    investigation_require_initial_context: bool = True
    investigation_direct_initial_refinement: bool = Field(
        default=False,
        description="Opt in to a controller-required refinement after mandated initial public context collection; all model refinement/review gates and call budgets remain unchanged.",
    )
    investigation_review_contract: Literal["legacy", "consequential_v1"] = "consequential_v1"
    investigation_requirement_assessment: bool = True
    investigation_review_batch_size: int = Field(
        default=0, ge=0, le=32,
        description="Maximum consequential obligations in one durable review call; zero retains the original single-review path. Every call counts against the cycle budget.",
    )

    @model_validator(mode="after")
    def supported_experiment(self):
        if self.orchestration == "investigation_v1" and self.provider != "google_vertex":
            raise ValueError("investigation_v1 currently requires google_vertex")
        if (self.orchestration == "investigation_v1" and self.investigation_requirement_assessment
                and self.investigation_review_contract != "consequential_v1"):
            raise ValueError("Requirement assessment needs the consequential_v1 review contract")
        if self.decision_experiment_mode != "off":
            raise ValueError(
                "Decisions replay is deferred; only decision_experiment_mode=off is implemented"
            )
        if self.provider == "google_vertex" and self.reasoning_effort not in {
            "low",
            "medium",
            "high",
        }:
            raise ValueError(
                "The Google Vertex adapter supports low, medium or high thinking level"
            )
        return self


class InterviewPolicy(ExtensibleConfig):
    version: str
    initial_targets_min: int = Field(ge=1, le=12)
    initial_targets_max: int = Field(ge=1, le=12)
    max_targets: int = Field(ge=1, le=30)
    max_context_nodes: int = Field(ge=1, le=100)
    max_candidates: int = Field(ge=1, le=3)
    retrieval_top_k: int = Field(ge=1, le=8)
    max_guidance_queries_per_turn: int = Field(ge=0, le=2)
    max_venture_queries_per_turn: int = Field(ge=0, le=2)
    allow_autonomous_web_research: bool
    pending_answer_grace: Literal[True]
    new_question_after_expiry: Literal[False]

    @model_validator(mode="after")
    def ordered_limits(self):
        if not self.initial_targets_min <= self.initial_targets_max <= self.max_targets:
            raise ValueError("Invalid inquiry target bounds")
        return self


class AnswerRubric(ExtensibleConfig):
    version: str
    responsiveness: list[str] = Field(min_length=1)
    specificity: list[str] = Field(min_length=1)
    evidence_supplied: list[str] = Field(min_length=1)
    consistency: list[str] = Field(min_length=1)
    condition_relevance: list[str] = Field(min_length=1)
    principles: list[str] = Field(min_length=1)


class SectorLens(ExtensibleConfig):
    lens_id: str
    version: str
    sector_tags: list[str] = Field(min_length=1)
    evidence_expectations: list[str] = Field(min_length=1)
    interpretation_limits: list[str] = Field(min_length=1)
    source_ids: list[str] = Field(min_length=1)


def read_yaml(path: Path) -> dict:
    value = yaml.safe_load(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"Expected configuration object: {path.name}")
    return value


class Configuration:
    def __init__(self, root: Path | str | None = None):
        self.root = root = asset_root(root)
        self.profiles = {}
        for path in sorted((root / "config/programs").glob("*.yaml")):
            profile = ProgramProfile.model_validate(read_yaml(path)).model_dump()
            if profile["profile_id"] in self.profiles:
                raise ValueError("Duplicate program profile")
            self.profiles[profile["profile_id"]] = profile
        if not self.profiles:
            raise ValueError("No program profiles found")
        runtime = read_yaml(root / "config/model_runtime.yaml")
        provider = os.getenv("INTERVIEWER_LLM_PROVIDER") or runtime.get("provider", "openai")
        if provider == "google_vertex":
            runtime = read_yaml(root / "config/runtimes/google_vertex.yaml")
            runtime["google_project_id"] = os.getenv("GOOGLE_CLOUD_PROJECT") or runtime.get(
                "google_project_id"
            )
            runtime["google_location"] = os.getenv("GOOGLE_CLOUD_LOCATION") or runtime.get(
                "google_location", "global"
            )
            override = os.getenv("GEMINI_MODEL")
            if os.getenv("GEMINI_REVIEW_REASONING_EFFORT"):
                runtime["reviewer_reasoning_effort"] = os.environ["GEMINI_REVIEW_REASONING_EFFORT"]
        else:
            override = os.getenv("OPENAI_MODEL")
        runtime["provider"] = provider
        if os.getenv("INTERVIEWER_ORCHESTRATION"):
            runtime["orchestration"] = os.environ["INTERVIEWER_ORCHESTRATION"]
        if override:
            for key in ("updater_model", "planner_model", "summarizer_model"):
                runtime[key] = override
        # Per-slot overrides, applied after the blanket one so a mix is possible.
        #
        # The slots are not interchangeable, and which model does which job is
        # the difference between an interview that completes and one that does
        # not. Measured on 8 December, one preparation spent its calls like
        # this: review 8, strategy 5, research 2, initialize 1,
        # assess_requirements 1, refine 1. The stages map on as:
        #
        #   strategy, refine, assess_requirements  -> planner_model
        #   review, assess_requirements            -> reviewer_model (if set)
        #   everything else                        -> updater_model
        #
        # So review is the dominant cost and has its own slot. That matters
        # because the free tier rations the capable models hard -- 20 requests
        # a day against 500 for the lite ones -- while the lite models cannot
        # do the *writing*: they emit references to entities they never create,
        # and remap_new_ids rejects the proposal with "Unresolved local
        # reference". Review is checking rather than writing, so it is the
        # sensible place to spend a cheaper model.
        #
        # The trade is real and should not be glossed: review is the quality
        # gate, and a weaker reviewer passes things a stronger one would catch.
        for key, name in (
            ("planner_model", "GEMINI_PLANNER_MODEL"),
            ("updater_model", "GEMINI_UPDATER_MODEL"),
            ("reviewer_model", "GEMINI_REVIEWER_MODEL"),
            ("summarizer_model", "GEMINI_SUMMARIZER_MODEL"),
        ):
            value = os.getenv(name)
            if value:
                runtime[key] = value
        # Budget overrides, so the dials that decide whether a cycle fits inside a
        # rate limit can be turned without rebuilding the image.
        #
        # These live in the runtime YAML, which is baked in, so every experiment
        # used to cost a ten-minute container build. That is the wrong price for
        # finding out whether a free tier tolerates three review calls instead of
        # eight. The model name (GEMINI_MODEL) and demo/live (INTERVIEW_MODE)
        # were already switchable this way; these are the rest of the same knob.
        #
        # Validation is unchanged: every value still goes through Runtime below,
        # so an out-of-range number fails at start-up with the field's own bounds
        # rather than being silently clamped. A non-numeric value fails here,
        # naming the variable -- quietly ignoring a typo in a budget would be
        # worse than refusing to start.
        for key, name in (
            ("investigation_max_calls", "INTERVIEWER_MAX_CALLS"),
            ("investigation_review_batch_size", "INTERVIEWER_REVIEW_BATCH_SIZE"),
            ("investigation_max_repairs", "INTERVIEWER_MAX_REPAIRS"),
            ("investigation_max_research", "INTERVIEWER_MAX_RESEARCH"),
            ("investigation_max_retrieval", "INTERVIEWER_MAX_RETRIEVAL"),
            ("investigation_max_refinements", "INTERVIEWER_MAX_REFINEMENTS"),
            ("max_output_tokens", "INTERVIEWER_MAX_OUTPUT_TOKENS"),
            ("timeout_seconds", "INTERVIEWER_TIMEOUT_SECONDS"),
        ):
            raw = os.getenv(name)
            if raw is None or raw == "":
                continue
            try:
                runtime[key] = int(raw)
            except ValueError:
                raise ValueError(f"{name} must be an integer, not {raw!r}") from None
        self.runtime = Runtime.model_validate(runtime).model_dump()
        self.rubric = AnswerRubric.model_validate(
            read_yaml(root / "config/answer_rubric.yaml")
        ).model_dump()
        self.policy = InterviewPolicy.model_validate(
            read_yaml(root / "config/interview_policy.yaml")
        ).model_dump()
        if self.runtime["orchestration"] == "investigation_v1":
            self.policy["allow_autonomous_web_research"] = True
            self.policy["version"] = "1.1.0-investigation"
            self.policy["selection_order"] = [
                "model_recommendation",
                "evidence_review",
                "structural_feasibility",
            ]
            self.policy["max_guidance_queries_per_turn"] = 2
            self.policy["max_venture_queries_per_turn"] = 2
        self.lenses = [
            SectorLens.model_validate(read_yaml(p)).model_dump()
            for p in sorted((root / "config/sector_lenses").glob("*.yaml"))
        ]
        self.prompts = {p.name: p.read_text() for p in sorted((root / "prompts").glob("*.txt"))}
        for name, obj in (("rubric", self.rubric), ("policy", self.policy)):
            if not obj.get("version"):
                raise ValueError(f"Missing {name} version")
        if not self.prompts:
            raise ValueError("Missing prompts")

    def snapshots(self, profile_id: str) -> dict:
        if profile_id not in self.profiles:
            raise ValueError("Unknown program profile")
        result = {
            "profile_snapshot": self.profiles[profile_id],
            "runtime_snapshot": self.runtime,
            "rubric_snapshot": self.rubric,
            "policy_snapshot": self.policy,
            "lenses_snapshot": self.lenses,
            "prompts_snapshot": self.prompts,
        }
        result["snapshot_hashes"] = {k: digest(v) for k, v in result.items()}
        # Every new session gets its own copy, even under an in-memory adapter.
        return json.loads(json.dumps(result))

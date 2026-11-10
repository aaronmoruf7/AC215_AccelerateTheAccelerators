"""Source-labelled retrieval evaluation without generation or session mutation.

Sparse source labels support source Hit@k/MRR@k, not passage precision or answer
quality. Unlabelled sources are unjudged. Lexical anchors are reported separately.
"""

from __future__ import annotations

import hashlib
import html
import math
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .retrieval import utc_now


class EvaluationError(ValueError):
    """A safe, local input or retrieval-integrity error."""


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceLabel(StrictModel):
    source_id: str = Field(min_length=1)
    relevance: Literal["relevant"]
    rationale: str = Field(min_length=20)


class RetrievalCase(StrictModel):
    case_id: str = Field(pattern=r"^[a-z0-9_]+$")
    query: str = Field(min_length=10)
    scope: Literal["shared_knowledge", "program_guidance"] = "shared_knowledge"
    profile_id: str | None = None
    source_labels: list[SourceLabel] = Field(min_length=1)
    anchor_groups: list[list[str]] = Field(min_length=1)
    minimum_anchor_groups: int = Field(ge=1)

    @model_validator(mode="after")
    def valid_contract(self):
        if (self.scope == "program_guidance") != bool(self.profile_id):
            raise ValueError("Only program guidance requires an exact profile")
        ids = [row.source_id for row in self.source_labels]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate source labels")
        if self.minimum_anchor_groups > len(self.anchor_groups) or any(
            not group or any(not word.strip() for word in group) for group in self.anchor_groups
        ):
            raise ValueError("Invalid passage anchor groups")
        return self


class RetrievalSuite(StrictModel):
    schema_version: Literal[1]
    suite_id: str = Field(min_length=1)
    split: Literal["development"]
    label_provenance: str = Field(min_length=20)
    corpus_release_id: str = Field(min_length=1)
    corpus_release_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    k_values: list[int] = Field(min_length=1)
    cases: list[RetrievalCase] = Field(min_length=1)

    @model_validator(mode="after")
    def valid_contract(self):
        if self.k_values != sorted(set(self.k_values)) or not all(
            1 <= value <= 50 for value in self.k_values
        ):
            raise ValueError("k values must be unique, increasing integers from 1 to 50")
        if len({case.case_id for case in self.cases}) != len(self.cases):
            raise ValueError("Case IDs must be unique")
        return self


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_suite(path: Path | str) -> tuple[RetrievalSuite, str]:
    payload = Path(path).read_bytes()
    return RetrievalSuite.model_validate(yaml.safe_load(payload)), hashlib.sha256(payload).hexdigest()


def validate_labels(suite: RetrievalSuite, verified: dict) -> None:
    """Reject misspelled/out-of-scope labels before loading the embedding model."""
    manifest = verified["manifest"]
    if (manifest["release_id"], manifest["release_digest"]) != (
        suite.corpus_release_id, suite.corpus_release_digest
    ):
        raise EvaluationError("Labelled suite and verified release differ")
    documents = {doc["source_id"]: doc for doc in verified["documents"]}
    for case in suite.cases:
        for label in case.source_labels:
            doc = documents.get(label.source_id)
            if not doc or doc.get("original_or_derived") != "original":
                raise EvaluationError("A relevance label does not identify an original source")
            if doc.get("scope") != case.scope or (
                case.scope == "program_guidance" and doc.get("profile_id") != case.profile_id
            ):
                raise EvaluationError("A relevance label is outside its query's public scope")


def _public_url(value: str | None) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = urlsplit(value)
        return (parsed.scheme in {"http", "https"} and bool(parsed.hostname)
                and parsed.username is None and parsed.password is None)
    except ValueError:
        return False


PASSAGE_FIELDS = (
    "chunk_id", "source_id", "title", "url", "text", "section", "page", "span",
    "content_hash", "source_content_hash", "scope", "profile_id", "original_or_derived",
    "corpus_version", "corpus_release_id", "corpus_release_digest", "score",
    "knowledge_type", "source_role", "interpretation_limit", "retrieval_mode",
)


def _passage(chunk: dict, case: RetrievalCase, suite: RetrievalSuite) -> dict:
    # Never persist private/foreign context even as a failed-evaluation example.
    if (chunk.get("session_id") or chunk.get("scope") != case.scope
            or chunk.get("corpus_release_id") != suite.corpus_release_id
            or chunk.get("corpus_release_digest") != suite.corpus_release_digest
            or (case.scope == "program_guidance" and chunk.get("profile_id") != case.profile_id)):
        raise EvaluationError("Retrieved context violates public scope/profile/release isolation")
    text = chunk.get("text")
    if (not isinstance(text, str) or not text.strip() or not chunk.get("chunk_id")
            or not chunk.get("source_id") or chunk.get("content_hash") != sha256(text)):
        raise EvaluationError("Retrieved context is missing its exact text or content digest")
    score = chunk.get("score")
    if not isinstance(score, (int, float)) or not math.isfinite(score):
        raise EvaluationError("Retrieved context has an invalid score")
    if chunk.get("original_or_derived") not in {"original", "derived"}:
        raise EvaluationError("Retrieved context lacks original/derived provenance")
    if chunk.get("url") and not _public_url(chunk["url"]):
        raise EvaluationError("Retrieved context URL must be public HTTP(S) without credentials")
    if chunk["original_or_derived"] == "original" and not _public_url(chunk.get("url")):
        raise EvaluationError("Original-source context needs its source URL")
    return {key: chunk.get(key) for key in PASSAGE_FIELDS}


def evaluate_retrieval(retrieval, suite: RetrievalSuite) -> dict:
    """Only search an injected, already replayed service; never preselect labels."""
    info = retrieval.info
    if info.get("mode") != "sentence_transformers":
        raise EvaluationError("Semantic evaluation requires real sentence-transformer embeddings")
    if (retrieval.corpus_release_id, retrieval.corpus_release_digest) != (
        suite.corpus_release_id, suite.corpus_release_digest
    ):
        raise EvaluationError("Retrieval must be pinned to the suite's verified release")
    top_k = max(suite.k_values)
    results = []
    for case in suite.cases:
        filters = {"scope": case.scope, "top_k": top_k,
                   "corpus_release_id": suite.corpus_release_id}
        if case.profile_id:
            filters["profile_id"] = case.profile_id
        returned = retrieval.search(case.query, **filters)
        if len(returned) > top_k or len({row.get("chunk_id") for row in returned}) != len(returned):
            raise EvaluationError("Retrieval returned too many or duplicate chunks")
        labels = {label.source_id for label in case.source_labels}
        passages, ranks, anchor_ranks = [], [], []
        for rank, raw in enumerate(returned, 1):
            chunk = _passage(raw, case, suite)
            labelled = chunk["source_id"] in labels and chunk["original_or_derived"] == "original"
            anchors = [index + 1 for index, group in enumerate(case.anchor_groups)
                       if any(word.casefold() in chunk["text"].casefold() for word in group)]
            suitable = labelled and len(anchors) >= case.minimum_anchor_groups
            if labelled:
                ranks.append(rank)
            if suitable:
                anchor_ranks.append(rank)
            passages.append({**chunk, "rank": rank,
                             "source_relevance": "labelled_relevant" if labelled else "unjudged",
                             "matched_anchor_groups": anchors, "anchor_diagnostic_passed": suitable})
        first = min(ranks) if ranks else None
        results.append({"case_id": case.case_id, "query": case.query, "filters": filters,
                        "source_labels": [row.model_dump() for row in case.source_labels],
                        "source_hit_at_k": {str(k): first is not None and first <= k for k in suite.k_values},
                        "reciprocal_rank_at_k": {str(k): 1 / first if first and first <= k else 0.0
                                                 for k in suite.k_values},
                        "first_labelled_original_rank": first,
                        "anchor_groups": case.anchor_groups,
                        "minimum_anchor_groups": case.minimum_anchor_groups,
                        "first_anchor_suitable_rank": min(anchor_ranks) if anchor_ranks else None,
                        "passages": passages})
    summary = {
        "queries": len(results),
        "source_hit_at_k": {str(k): sum(row["source_hit_at_k"][str(k)] for row in results) / len(results)
                            for k in suite.k_values},
        "source_mrr_at_k": {str(k): sum(row["reciprocal_rank_at_k"][str(k)] for row in results) / len(results)
                            for k in suite.k_values},
        "queries_with_anchor_suitable_passage": sum(row["first_anchor_suitable_rank"] is not None
                                                   for row in results),
    }
    complete = summary["source_hit_at_k"][str(top_k)] == 1.0
    return {
        "schema_version": 1, "run_at": utc_now(),
        "status": "completed_development_evaluation" if complete else "needs_review",
        "suite_id": suite.suite_id, "split": suite.split, "label_provenance": suite.label_provenance,
        "release": {"corpus_release_id": suite.corpus_release_id,
                    "corpus_release_digest": suite.corpus_release_digest},
        "runtime": {key: info.get(key) for key in ("engine", "mode", "embedding_model", "dimension")},
        "summary": summary, "queries": results,
        "paid_llm_calls": 0, "source_fetches": 0,
        "limits": [
            "Inherited corpus-specific development cases; not held-out or independently expert labelled.",
            "Hit@k and MRR@k measure the first original chunk from a labelled relevant source, not passage entailment.",
            "Unlabelled sources and team cards are unjudged, not irrelevant; sparse labels do not support precision/recall claims.",
            "Passage anchors are a separate lexical development heuristic, not a semantic judge.",
            "No expected-source allowlist, sector prefilter, reranking, LLM generation or applicant assessment is used.",
            "SQLite exact cosine retrieval does not establish pgvector parity, latency at scale, or live interview quality.",
            "Full passages remain in ignored local results. Public accessibility does not establish redistribution rights.",
        ],
    }


def render_markdown(result: dict, *, demo_case: str = "program_interview_boundary") -> str:
    """Make a small tracked report; at most 25 excerpt words per source URL."""
    def esc(value):
        return html.escape(str(value), quote=False).replace("|", "\\|").replace("\n", " ")

    summary = result["summary"]
    lines = [
        "# MS3 labelled retrieval development evidence", "",
        f"Recorded {result['run_at']}. Status: **{result['status']}**. "
        "No paid model calls or source fetches were made.", "",
        "## Exact inputs", "",
        f"- Suite: {result['suite_id']}; labels SHA-256: {result['labels_sha256']}.",
        f"- Release: {result['release']['corpus_release_id']}; digest: "
        f"{result['release']['corpus_release_digest']}.",
        f"- Embeddings: {result['runtime']['embedding_model']}; "
        f"dimension {result['runtime']['dimension']}; backend {result['runtime']['engine']}.",
        f"- Evaluator SHA-256: {result['evaluator_sha256']}.",
        "- Label definitions and query text: [config/rag_evaluation.yaml](../config/rag_evaluation.yaml).", "",
        "## Source-level rank metrics", "",
        "Hit@k is the fraction of queries with an original passage from a labelled relevant source "
        "in the first k results. MRR@k averages 1/rank of the first such passage, or zero on a miss. "
        "Other sources are unjudged. These are not passage-accuracy, answer-quality or applicant-quality scores.", "",
        "| k | Source Hit@k | Source MRR@k |", "|---:|---:|---:|",
    ]
    for k, hit in summary["source_hit_at_k"].items():
        lines.append(f"| {k} | {hit:.3f} | {summary['source_mrr_at_k'][k]:.3f} |")
    lines += ["", "Separate inherited passage-anchor diagnostic: "
              f"{summary['queries_with_anchor_suitable_passage']}/{summary['queries']} queries have a matching original passage.",
              "", "| Case | Labelled sources | First labelled original rank | Ranked sources returned |",
              "|---|---|---:|---|"]
    for row in result["queries"]:
        lines.append(f"| {row['case_id']} | {', '.join(label['source_id'] for label in row['source_labels'])} | "
                     f"{row['first_labelled_original_rank'] or 'miss'} | "
                     f"{', '.join(p['source_id'] for p in row['passages']) or 'none'} |")
    example = next((row for row in result["queries"] if row["case_id"] == demo_case), None)
    if example is None:
        raise EvaluationError("The report's fixed demonstration case is absent")
    lines += ["", "## Complete query and ranked context trace", "",
              f"**Query:** {esc(example['query'])}", "",
              f"**Filters:** {esc(example['filters'])}. No source-ID allowlist or sector prefilter.", "",
              "Every returned chunk is listed below in its actual order, with its score and exact text digest. "
              "Displayed source text is a short verbatim excerpt, capped at 25 words total per source URL across "
              "this report. Complete unchanged passage texts are in local results.json; they are not redistributed in Git.", ""]
    quoted = {}
    for p in example["passages"]:
        url = p["url"]
        source_key = url or p["source_id"]
        remaining = 25 - quoted.get(source_key, 0)
        excerpt = " ".join(p["text"].split()[:min(20, remaining)])
        quoted[source_key] = quoted.get(source_key, 0) + len(excerpt.split())
        source = f"[{esc(p['title'] or p['source_id'])}](<{url}>)" if url else esc(p["source_id"])
        lines += [f"### Rank {p['rank']} — {esc(p['source_id'])}", "",
                  f"{source}; cosine similarity {p['score']}; {esc(p['original_or_derived'])}.", "",
                  f"- Chunk: {p['chunk_id']}.",
                  f"- Exact context SHA-256: {p['content_hash']}.",
                  f"- Normalized source content hash: {p['source_content_hash']}.",
                  f"- Locator: section {esc(p['section'])}; page {p['page']}; span {esc(p['span'])}.", ""]
        lines += [f"> {esc(excerpt)}", ""] if excerpt else [
            "Further quotation omitted to keep the per-source excerpt budget; the chunk ID/digest identifies its full local text.", ""]
    lines += ["## Interpretation and limits", "", *[f"- {limit}" for limit in result["limits"]], "",
              "A retrieved passage supplies public context; it cannot verify a founder's claims. "
              "The model or controller still chooses interview questions. Retrieval is one input to that decision.", ""]
    return "\n".join(lines)

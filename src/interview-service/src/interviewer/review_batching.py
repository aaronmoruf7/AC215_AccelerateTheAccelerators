"""Pure review partitioning and lossless aggregation; no I/O or semantic judge."""
from copy import deepcopy

from .configuration import digest
from .investigation_models import EvidenceReview

VERSION = "review_batches_v1"


def proposal_digest(pending: dict) -> str:
    return digest({key: pending.get(key) for key in (
        "kind", "accepted", "preview", "review_obligations", "requirement_assessment",
    )})


def create_review_batches(pending: dict, size: int) -> dict:
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise ValueError("Review batch size must be a positive integer")
    ids = [row["obligation_id"] for row in pending["review_obligations"]]
    if len(ids) != len(set(ids)) or any(not isinstance(key, str) or not key for key in ids):
        raise ValueError("Review obligation IDs must be unique and nonempty")
    return {"version": VERSION, "proposal_digest": proposal_digest(pending),
            "batch_size": size, "obligation_groups": [ids[i:i + size] for i in range(0, len(ids), size)] or [[]],
            "active_index": 0, "attempts": [], "results": [], "complete": False}


def batch_obligations(pending: dict, index: int) -> list[dict]:
    plan = pending["review_batches"]
    if plan["version"] != VERSION or plan["proposal_digest"] != proposal_digest(pending):
        raise ValueError("Saved review batches belong to a different proposal")
    obligations = pending["review_obligations"]
    ids = [row["obligation_id"] for row in obligations]
    groups = plan["obligation_groups"]
    if [key for group in groups for key in group] != ids or len(ids) != len(set(ids)):
        raise ValueError("Saved review batches do not cover the original obligations exactly once")
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(groups):
        raise ValueError("Unknown review batch index")
    registry = {row["obligation_id"]: row for row in obligations}
    return [deepcopy(registry[key]) for key in groups[index]]


def batch_scope(pending: dict, index: int) -> dict:
    obligations = batch_obligations(pending, index)
    plan = pending["review_batches"]
    return {"version": VERSION, "batch_index": index, "batch_number": index + 1,
            "batch_count": len(plan["obligation_groups"]),
            "obligation_ids": [row["obligation_id"] for row in obligations],
            "obligation_count": len(obligations),
            "total_obligation_count": len(pending["review_obligations"]),
            "proposal_digest": plan["proposal_digest"],
            "instruction": "This is a partial review scope. Return exactly one check for every supplied review_obligation in this batch, and no checks for other obligations. Full proposed state and exact evidence remain context for contradictions. Your verdict concerns this batch only; the runner cannot accept the proposal until every batch and the final full-review gate pass. Do not assume another batch approves any assertion."}


def aggregate_reviews(pending: dict) -> dict:
    """Require every batch once; retain all checks and cap only auxiliary arrays.

    Full individual outputs remain in the durable attempts/results, including
    every issue/support omitted from the schema-bounded aggregate auxiliaries.
    """
    plan = pending["review_batches"]
    count = len(plan["obligation_groups"])
    rows = plan["results"]
    if len(rows) != count or [row["batch_index"] for row in rows] != list(range(count)):
        raise ValueError("Cannot aggregate an incomplete or duplicate batch review")
    reviews = []
    for row in rows:
        expected = {x["obligation_id"] for x in batch_obligations(pending, row["batch_index"])}
        review = EvidenceReview.model_validate(row["review"]).model_dump()
        actual = [check["obligation_id"] for check in review["checks"]]
        if len(actual) != len(expected) or set(actual) != expected:
            raise ValueError("Completed batch does not check each assigned obligation exactly once")
        reviews.append(review)
    return _combine(reviews)


def aggregate_rejection(pending: dict, current: dict, judgments: list[dict]) -> dict:
    """A substantive objection plus malformed checks may reject, never accept.

    Preserve previous batches and the current incomplete response; repairing
    this proposal starts a new partition instead of soliciting a nicer verdict.
    """
    reviews = [deepcopy(row["review"]) for row in pending["review_batches"]["results"]]
    current = deepcopy(current)
    if not current.get("issues") and not judgments:
        raise ValueError("Partial rejection requires a concrete substantive objection")
    current["verdict"] = "revise"
    current["issues"] = [*current.get("issues", []), *[
        {key: row.get(key) for key in ("record_id", "issue", "required_change")} for row in judgments
    ]]
    reviews.append(current)
    return _combine(reviews)


def _combine(reviews: list[dict]) -> dict:
    issues = [deepcopy(x) for review in reviews for x in review["issues"]]
    supports = [deepcopy(x) for review in reviews for x in review["supports"]]
    return EvidenceReview(
        verdict="revise" if any(review["verdict"] == "revise" for review in reviews) else "accept",
        summary="\n".join(f"Reviewed batch {index + 1}: {review['summary']}" for index, review in enumerate(reviews)),
        issues=issues[:8], supports=supports[:12],
        checks=[deepcopy(check) for review in reviews for check in review["checks"]],
    ).model_dump()

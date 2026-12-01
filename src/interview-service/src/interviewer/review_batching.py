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
    complete = batch_obligations(pending, index)
    obligations = requested_obligations(pending, index)
    requested = {row["obligation_id"] for row in obligations}
    plan = pending["review_batches"]
    return {"version": VERSION, "batch_index": index, "batch_number": index + 1,
            "batch_count": len(plan["obligation_groups"]),
            "obligation_ids": [row["obligation_id"] for row in obligations],
            "obligation_count": len(obligations),
            "batch_obligation_ids": [row["obligation_id"] for row in complete],
            "batch_obligation_count": len(complete),
            "retained_obligation_ids": [row["obligation_id"] for row in complete
                                        if row["obligation_id"] not in requested],
            "total_obligation_count": len(pending["review_obligations"]),
            "proposal_digest": plan["proposal_digest"],
            "instruction": "This is a partial review scope. Return exactly one check for every supplied review_obligation, and no checks for other obligations. retained_obligation_ids identifies previously validated exact checks for this unchanged proposal; do not regenerate them. Full proposed state and exact evidence remain context for contradictions. Report any substantive objection even if it affects a retained assertion. Your verdict concerns this requested scope only; the runner cannot accept the proposal until every original batch and the final full-review gate pass. Do not assume another batch approves any assertion."}


def retained_reviews(pending: dict, index: int) -> list[dict]:
    """Project exact validated rows from raw attempts for this frozen batch.

    The engine revalidates these rows before reuse. IDs are pointers to the raw
    response, not independently editable copies of a review judgment.
    """
    full_ids = {row["obligation_id"] for row in batch_obligations(pending, index)}
    plan = pending["review_batches"]
    reviews, seen = [], set()
    for attempt in plan["attempts"]:
        retained = attempt.get("retained_check_ids", [])
        if attempt["batch_index"] != index or not retained:
            continue
        value = EvidenceReview.model_validate(attempt["review"]).model_dump()
        checks = value["checks"]
        ids = [row["obligation_id"] for row in checks]
        requested = set((attempt.get("scope") or {}).get("obligation_ids", []))
        if (attempt.get("proposal_digest") != plan["proposal_digest"]
                or attempt.get("status") != "rejected"
                or value["verdict"] != "accept" or value["issues"]
                or any(row["verdict"] != "pass" for row in checks)
                or attempt.get("invalid_supports")
                or any(row.get("kind") == "judgment" for row in attempt.get("validation_issues", []))
                or len(ids) != len(set(ids)) or not set(ids) <= requested <= full_ids
                or len(retained) != len(set(retained)) or not set(retained) <= set(ids)
                or seen.intersection(retained)):
            raise ValueError("Retained review checks do not match a valid frozen attempt")
        seen.update(retained)
        value["checks"] = [deepcopy(row) for row in checks if row["obligation_id"] in retained]
        reviews.append(value)
    return reviews


def requested_obligations(pending: dict, index: int) -> list[dict]:
    retained = {row["obligation_id"] for review in retained_reviews(pending, index)
                for row in review["checks"]}
    return [row for row in batch_obligations(pending, index) if row["obligation_id"] not in retained]


def merge_batch_review(pending: dict, index: int, current: dict) -> dict:
    """Merge exact retained checks with a fresh response; never deduplicate IDs.

    Scope mistakes must reach the validator. Full raw auxiliary arrays remain
    in the attempts and are checked before the schema-bounded merged projection.
    """
    previous = retained_reviews(pending, index)
    if not previous:
        return deepcopy(current)
    return _combine([*previous, deepcopy(current)])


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

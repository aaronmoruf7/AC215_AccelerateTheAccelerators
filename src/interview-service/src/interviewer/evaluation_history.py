"""Read evaluation snapshots, including sessions saved before this layer existed.

Only an archived ready state can supply a missing pre-interview evaluation.
Current interview state must never be used to reconstruct the earlier baseline.
These helpers perform no writes, model calls, or interview transitions.
"""

from copy import deepcopy

from .evaluation import build_evaluation, compare_evaluations


def empty_evaluations() -> dict:
    return {"pre_interview": None, "post_interview": None, "comparison": None}


def read_evaluations(history: list[dict], current: dict) -> dict:
    """Prefer saved artifacts; safely project legacy artifacts from their own state."""
    states = {s["revision"]: s for s in history if s["revision"] <= current["revision"]}
    states[current["revision"]] = current
    if any(s["session_id"] != current["session_id"] for s in states.values()):
        raise ValueError("Evaluation history contains another session")
    result = {**empty_evaluations(), **deepcopy(current.get("evaluations") or {})}
    if result["pre_interview"] is None:
        for revision in sorted(states):
            snapshot = states[revision]
            if (
                snapshot.get("status") == "ready"
                and not snapshot.get("started_at")
                and not any(t.get("role") == "founder" for t in snapshot.get("transcript", []))
            ):
                result["pre_interview"] = build_evaluation(snapshot, "pre_interview")
                break
    # An active/error interview has no final evaluation, even if some targets closed.
    if current.get("status") != "finished":
        result["post_interview"] = None
        result["comparison"] = None
    elif result["post_interview"] is None:
        result["post_interview"] = build_evaluation(current, "post_interview")
    if result["pre_interview"] and result["post_interview"] and result["comparison"] is None:
        result["comparison"] = compare_evaluations(
            result["pre_interview"], result["post_interview"]
        )
    return result

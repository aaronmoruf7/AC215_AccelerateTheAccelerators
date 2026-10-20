"""Shared task-only request context for reasoning adapters.

Pinned operator prompts are instructions; applicant text and retrieved material
stay inside the user payload. Runtime credentials and endpoint settings do not.
"""

from .ports import ProviderError


def request_context(session: dict, operation: str, extra: dict | None = None) -> tuple[str, dict]:
    prompts = session.get("prompts_snapshot", {})
    common = prompts.get("common.txt") or prompts.get("common")
    prompt = prompts.get(f"{operation}.txt") or prompts.get(operation)
    if not common or not prompt:
        raise ProviderError(
            f"Session is missing pinned common/{operation} prompts; start a new correctly configured session."
        )
    fields = (
        "session_id",
        "revision",
        "application",
        "team_context",
        "sector",
        "stage",
        "profile_snapshot",
        "policy_snapshot",
        "rubric_snapshot",
        "lenses_snapshot",
        "venture",
        "plan",
        "pending_question",
        "prepared_question",
        "questions",
        "answers",
        "assessments",
        "criterion_map",
        "context_graph",
        "context_nodes",
        "context_edges",
        "investigation_graph",
        "clock_mode",
        "started_at",
        "remaining_seconds",
        "elapsed_seconds",
        "turn_count",
        "timing",
        "time_target_seconds",
        "max_turns",
        "transcript",
        "assessment",
        "validation_feedback",
    )
    payload = {key: session[key] for key in fields if key in session}
    payload.update(extra or {})
    # These identities are the provenance contract enforced by apply_bundle,
    # including for older sessions that never stored explicit source-ID fields.
    # Do not make a model infer them from the application text or invent IDs.
    payload["application_source_id"] = "application"
    payload["team_context_source_id"] = "team_context"
    return common + "\n\n" + prompt, payload

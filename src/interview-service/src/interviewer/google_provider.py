"""Optional Gemini adapter for the Google Cloud Vertex AI endpoint.

The SDK and ADC are used only for an actual live request. Importing this module,
the core, or the scripted provider does not require google-genai. No model
thoughts are requested, persisted, or used as interview explanations.
"""

from __future__ import annotations

import json
import time
from copy import deepcopy
from typing import Any

from .models import PlanBundle, UpdateBundle
from .ports import ProviderError
from .provider_context import request_context

GOOGLE_SCHEMA_VERSION = "google_complete_records_v1"
CITATION_CONTEXT_VERSION = "session_passages_v1"
SAFE_FINISH_REASONS = {
    "STOP", "MAX_TOKENS", "SAFETY", "RECITATION", "OTHER", "BLOCKLIST",
    "PROHIBITED_CONTENT", "SPII", "MALFORMED_FUNCTION_CALL", "UNEXPECTED_TOOL_CALL",
}
SAFE_PROVIDER_STATUSES = {
    "CANCELLED",
    "UNKNOWN",
    "INVALID_ARGUMENT",
    "DEADLINE_EXCEEDED",
    "NOT_FOUND",
    "ALREADY_EXISTS",
    "PERMISSION_DENIED",
    "RESOURCE_EXHAUSTED",
    "FAILED_PRECONDITION",
    "ABORTED",
    "OUT_OF_RANGE",
    "UNIMPLEMENTED",
    "INTERNAL",
    "UNAVAILABLE",
    "DATA_LOSS",
    "UNAUTHENTICATED",
}


def _safe_error_metadata(exc: Exception) -> dict:
    """Keep a numeric HTTP code/known status, never bodies, URLs or credentials."""
    result = {}
    for code in (
        getattr(exc, "code", None),
        getattr(exc, "status_code", None),
        getattr(getattr(exc, "response", None), "status_code", None),
    ):
        if isinstance(code, int) and not isinstance(code, bool) and 100 <= code <= 599:
            result["provider_error_code"] = int(code)
            break
    status = getattr(exc, "status", None)
    if isinstance(status, str) and status in SAFE_PROVIDER_STATUSES:
        result["provider_error_status"] = status
    return result


def _citation_chunk_ids(session: dict, passages: list[dict]) -> list[str]:
    """Only actual passages available to this session may be cited."""
    session_id = session.get("session_id")
    chunks = list(passages)
    for lookup in session.get("lookups", []):
        owner = lookup.get("filters", {}).get("session_id")
        if owner is None or owner == session_id:
            chunks.extend(lookup.get("chunks", []))
    allowed = set()
    for chunk in chunks:
        owner = chunk.get("session_id")
        if owner is not None and owner != session_id:
            continue
        if chunk.get("scope") == "venture_private" and (not session_id or owner != session_id):
            continue
        identity = chunk.get("chunk_id")
        if isinstance(identity, str) and identity:
            allowed.add(identity)
    return sorted(allowed)


def _google_json_schema(schema: type) -> dict:
    """Require complete wire records and use Google's supported enum keyword.

    Local defaults support existing callers, but omitted wire fields can hide
    missing cross-record references. Make every declared property explicit,
    preserving nullable values and empty arrays; remove default annotations so
    they are not mistaken for supplied evidence. Only the request schema changes.
    The response still passes the original strict domain model and state guards.
    """

    def normalize(value):
        if isinstance(value, list):
            return [normalize(item) for item in value]
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                if key in {"const", "default"}:
                    continue
                # Map keys are field/type names, not JSON Schema keywords.
                # Preserve a future domain property named "default" or "const".
                result[key] = (
                    {name: normalize(child) for name, child in item.items()}
                    if key in {"properties", "$defs", "definitions"} and isinstance(item, dict)
                    else normalize(item)
                )
            if "const" in value:
                result["enum"] = [deepcopy(value["const"])]
            if isinstance(result.get("properties"), dict):
                result["required"] = list(result["properties"])
            return result
        return value

    return normalize(schema.model_json_schema())


class GoogleVertexProvider:
    """Same typed reasoning port as OpenAI; explicit Google Cloud billing/auth."""

    def __init__(self, runtime: dict, client: Any = None):
        self.runtime = deepcopy(runtime)
        self.client = client
        self.last_call: dict = {}

    @staticmethod
    def _new_client(runtime: dict):
        if not runtime.get("google_project_id"):
            raise ProviderError(
                "Google live mode requires GOOGLE_CLOUD_PROJECT when configuration is loaded. "
                "Start a new session after setting it. No alternative provider was substituted."
            )
        try:
            from google import genai
        except ImportError as exc:
            raise ProviderError(
                "Google live mode requires the optional google dependency extra: "
                "uv sync --extra google. No live request was made."
            ) from exc
        # Project/location come from the session runtime, not changing environment
        # defaults. ADC can use a local login or an attached GCP service account.
        return genai.Client(
            vertexai=True,
            project=runtime["google_project_id"],
            location=runtime.get("google_location", "global"),
            http_options={
                "api_version": runtime.get("google_api_version", "v1"),
                "timeout": int(runtime.get("timeout_seconds", 90) * 1000),
                "retry_options": {"attempts": runtime.get("max_retries", 1) + 1},
            },
        )

    def _call(self, session: dict, operation: str, schema: type, extra: dict | None = None):
        system_prompt, payload = request_context(session, operation, extra)
        citation_ids = _citation_chunk_ids(session, (extra or {}).get("retrieved_passages", []))
        payload["citation_chunk_ids"] = citation_ids
        runtime = session.get("runtime_snapshot") or self.runtime
        model = runtime["planner_model" if operation == "plan" else "updater_model"]
        effort = runtime.get("reasoning_effort", "medium")
        if effort not in {"low", "medium", "high"} or runtime.get("include_thoughts", False):
            raise ProviderError(
                "Google runtime requires low/medium/high thinking level and include_thoughts=false."
            )
        started = time.monotonic()
        contents = json.dumps(payload, ensure_ascii=False)
        self.last_call = {
            "provider": "google_vertex",
            "operation": operation,
            "model": model,
            "reasoning_effort": effort,
            "response_schema_version": GOOGLE_SCHEMA_VERSION,
            "citation_context_version": CITATION_CONTEXT_VERSION,
            "decision_experiment_mode": "off",
            "usage": None,
            "max_output_tokens": runtime.get("max_output_tokens", 14000),
            "request_content_characters": len(contents),
        }
        client = self.client
        try:
            if client is None:
                client = self._new_client(runtime)
            response = client.models.generate_content(
                model=model,
                contents=contents,
                config={
                    "system_instruction": system_prompt,
                    "response_mime_type": "application/json",
                    "response_json_schema": _google_json_schema(schema),
                    "max_output_tokens": runtime.get("max_output_tokens", 14000),
                    "thinking_config": {
                        "thinking_level": effort.upper(),
                        "include_thoughts": False,
                    },
                    "automatic_function_calling": {"disable": True},
                },
            )
            usage = getattr(response, "usage_metadata", None)
            self.last_call["usage"] = usage.model_dump() if hasattr(usage, "model_dump") else usage
            self.last_call["response_id"] = getattr(response, "response_id", None)
            candidates = getattr(response, "candidates", None) or []
            if candidates:
                reason = getattr(candidates[0], "finish_reason", None)
                reason = getattr(reason, "value", reason)
                if isinstance(reason, str) and reason in SAFE_FINISH_REASONS:
                    self.last_call["finish_reason"] = reason
                if reason and reason != "STOP":
                    detail = f" ({reason})" if isinstance(reason, str) and reason in SAFE_FINISH_REASONS else ""
                    raise ProviderError(
                        f"The Google model did not finish a complete structured result{detail}. "
                        "Retry the preserved stage or inspect runtime limits."
                    )
            result = getattr(response, "parsed", None)
            if result is not None:
                return schema.model_validate(result)
            # With response_json_schema the SDK may return only content parts.
            # Do not read a raw response dump or any part marked as a thought.
            parts = (
                getattr(getattr(candidates[0], "content", None), "parts", []) if candidates else []
            )
            output = "".join(
                getattr(part, "text", None) or ""
                for part in parts or []
                if not getattr(part, "thought", False)
            )
            if not output:
                raise ProviderError(
                    "The Google model returned no validated structured result. Retry the preserved stage."
                )
            return schema.model_validate_json(output)
        except ProviderError:
            raise
        except Exception as exc:
            self.last_call["error_type"] = type(exc).__name__
            self.last_call.update(_safe_error_metadata(exc))
            code = self.last_call.get("provider_error_code")
            diagnostic = f"; HTTP {code}" if code else ""
            guidance = (
                "The service timed out or was unavailable; retry the saved step. "
                if code in {408, 500, 502, 503, 504} else
                "Quota or service capacity was exceeded; retry later or review project quota. "
                if code == 429 else
                "Check Google credentials, model access and runtime, then retry the saved step. "
            )
            raise ProviderError(
                f"Google live {operation} failed ({type(exc).__name__}{diagnostic}). "
                + guidance + "Successful stages remain saved. No alternative provider was substituted."
            ) from exc
        finally:
            self.last_call["latency_seconds"] = time.monotonic() - started
            if self.client is None and client is not None:
                # Each controller transition can create a new adapter. Release
                # its transport; injected clients remain owned by their caller.
                try:
                    client.close()
                except Exception:
                    pass

    def initialize(self, session: dict) -> UpdateBundle:
        return self._call(session, "initialize", UpdateBundle)

    def update(self, session: dict, answer_event: dict) -> UpdateBundle:
        return self._call(session, "update", UpdateBundle, {"answer_event": answer_event})

    def plan(self, session: dict, passages: list[dict]) -> PlanBundle:
        return self._call(session, "plan", PlanBundle, {"retrieved_passages": passages})

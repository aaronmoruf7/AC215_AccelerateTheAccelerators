"""OpenAI Responses adapter, usable without importing the scripted simulator.

The SDK is imported only when constructing a real client. Applications can
inject an already-configured client or replace this adapter through the ports.
"""

from __future__ import annotations

import json
import os
import time
from copy import deepcopy
from typing import Any

from .models import PlanBundle, UpdateBundle
from .ports import ProviderError
from .provider_context import request_context


class OpenAIProvider:
    """Official Responses structured output adapter; credentials never enter prompts."""

    def __init__(self, runtime: dict, client: Any = None):
        self.runtime = deepcopy(runtime)
        self.last_call: dict = {}
        if client is None:
            if not os.environ.get("OPENAI_API_KEY"):
                raise ProviderError(
                    "Live mode requires OPENAI_API_KEY in the server environment. No live request was made; demo was not substituted."
                )
            from openai import OpenAI

            client = OpenAI(
                base_url=runtime.get("endpoint", "https://api.openai.com/v1"),
                timeout=runtime.get("timeout_seconds", 90),
                max_retries=runtime.get("max_retries", 1),
            )
        self.client = client

    def _call(self, session: dict, operation: str, schema: type, extra: dict | None = None):
        system_prompt, payload = request_context(session, operation, extra)
        runtime = session.get("runtime_snapshot") or self.runtime
        model_key = "planner_model" if operation == "plan" else "updater_model"
        model = runtime[model_key]
        started = time.monotonic()
        self.last_call = {
            "provider": "openai",
            "operation": operation,
            "model": model,
            "reasoning_effort": runtime.get("reasoning_effort", "medium"),
            "decision_experiment_mode": "off",
            "usage": None,
        }
        try:
            response = self.client.responses.parse(
                model=model,
                reasoning={"effort": runtime.get("reasoning_effort", "medium")},
                input=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                text_format=schema,
                max_output_tokens=runtime.get("max_output_tokens", 14000),
                store=False,
            )
            self.last_call["latency_seconds"] = time.monotonic() - started
            usage = getattr(response, "usage", None)
            self.last_call["usage"] = usage.model_dump() if hasattr(usage, "model_dump") else usage
            self.last_call["response_id"] = getattr(response, "id", None)
            result = getattr(response, "output_parsed", None)
            if result is None:
                raise ProviderError(
                    "The live model returned no validated structured result (possibly a refusal or output limit). Retry the preserved stage or inspect runtime limits."
                )
            return schema.model_validate(result)
        except ProviderError:
            raise
        except Exception as exc:
            self.last_call["latency_seconds"] = time.monotonic() - started
            self.last_call["error_type"] = type(exc).__name__
            # Error bodies can contain applicant text or request details; expose
            # a short typed error and retain no raw provider payload in logs.
            raise ProviderError(
                f"Live {operation} failed ({type(exc).__name__}). Successful stages remain saved; retry or check server credentials/runtime. Demo was not substituted."
            ) from exc

    def initialize(self, session: dict) -> UpdateBundle:
        return self._call(session, "initialize", UpdateBundle)

    def update(self, session: dict, answer_event: dict) -> UpdateBundle:
        return self._call(session, "update", UpdateBundle, {"answer_event": answer_event})

    def plan(self, session: dict, passages: list[dict]) -> PlanBundle:
        return self._call(session, "plan", PlanBundle, {"retrieved_passages": passages})

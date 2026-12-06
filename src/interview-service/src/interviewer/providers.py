"""Compatibility imports and explicit provider selection.

Adapters are lazy: importing the factory or core ports does not import the
scripted simulator, live adapter or OpenAI SDK. New integrations can import the
specific adapter directly, or pass their own factory to InterviewController.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .ports import ProviderError, ReasoningProvider

if TYPE_CHECKING:
    from .demo_provider import DemoProvider, _script
    from .google_provider import GoogleVertexProvider
    from .live_provider import OpenAIProvider

__all__ = [
    "DemoProvider",
    "OpenAIProvider",
    "GoogleVertexProvider",
    "ProviderError",
    "ReasoningProvider",
    "create_provider",
    "_script",
]

# Existing fixture tooling imports a routing helper from this module. Retain
# those names without making the production adapter depend on demo rules.
_DEMO_EXPORTS = {
    "DemoProvider",
    "SectorScript",
    "SCRIPTS",
    "_records",
    "_profile",
    "_criteria_for",
    "_pending",
    "_script",
    "_is_unknown",
    "_evidence_flags",
    "_criterion_projection",
}


def __getattr__(name: str):
    if name in _DEMO_EXPORTS:
        from . import demo_provider

        return getattr(demo_provider, name)
    if name == "OpenAIProvider":
        from .live_provider import OpenAIProvider

        return OpenAIProvider
    if name == "GoogleVertexProvider":
        from .google_provider import GoogleVertexProvider

        return GoogleVertexProvider
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def create_provider(mode: str, runtime: dict | None = None) -> ReasoningProvider:
    if mode == "demo":
        from .demo_provider import DemoProvider

        return DemoProvider(runtime)
    if mode == "live":
        if not runtime:
            raise ProviderError("Live mode requires a validated runtime configuration.")
        provider = runtime.get("provider", "openai")
        if provider == "openai":
            from .live_provider import OpenAIProvider

            return OpenAIProvider(runtime)
        if provider == "google_vertex":
            if runtime.get("orchestration") == "investigation_v1":
                from .investigation_provider import InvestigationProvider

                return InvestigationProvider(runtime)
            from .google_provider import GoogleVertexProvider

            return GoogleVertexProvider(runtime)
        raise ProviderError(f"Unknown live provider: {provider!r}; no alternative was substituted.")
    raise ProviderError(
        f"Unknown provider mode: {mode!r}; choose explicitly between demo and live."
    )

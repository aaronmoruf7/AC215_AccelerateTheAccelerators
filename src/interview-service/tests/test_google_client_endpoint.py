"""Which Gemini endpoint the provider builds, and why.

Vertex refuses this project with "Access requires an eligible paid billing
account", because it runs on a $300 free trial. The Developer API has a free
tier and needs no paid account, so the provider takes a key when one is offered
and falls back to Vertex when it is not. These tests pin that choice, since
getting it wrong is invisible until a live session fails.
"""

import sys
import types

import pytest

from interviewer.google_provider import GoogleVertexProvider
from interviewer.providers import ProviderError

RUNTIME = {
    "google_project_id": "ac215-aaron",
    "google_location": "global",
    "google_api_version": "v1",
    "timeout_seconds": 90,
    "max_retries": 1,
}


@pytest.fixture
def genai_stub(monkeypatch):
    """Capture the kwargs the provider passes to genai.Client."""
    seen = {}

    def Client(**kwargs):
        seen.update(kwargs)
        return object()

    google = types.ModuleType("google")
    genai = types.ModuleType("google.genai")
    genai.Client = Client
    google.genai = genai
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    return seen


def test_a_key_selects_the_developer_api(genai_stub, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    GoogleVertexProvider._new_client(dict(RUNTIME))
    assert genai_stub["api_key"] == "not-a-real-key"
    # vertexai must be absent, not merely false: passing project/location with a
    # key sends the request to the wrong endpoint.
    assert "vertexai" not in genai_stub
    assert "project" not in genai_stub


def test_the_developer_api_is_not_pinned_to_v1(genai_stub, monkeypatch):
    """v1 is what Vertex needs. The Developer API serves v1beta and rejects the
    pin, which is a 404 that looks like a missing model."""
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    GoogleVertexProvider._new_client(dict(RUNTIME))
    assert "api_version" not in genai_stub["http_options"]


def test_no_key_falls_back_to_vertex(genai_stub, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    GoogleVertexProvider._new_client(dict(RUNTIME))
    assert genai_stub["vertexai"] is True
    assert genai_stub["project"] == "ac215-aaron"
    assert genai_stub["http_options"]["api_version"] == "v1"
    assert "api_key" not in genai_stub


def test_neither_a_key_nor_a_project_is_an_error(genai_stub, monkeypatch):
    """It must not quietly build a client that cannot authenticate."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    runtime = dict(RUNTIME)
    runtime.pop("google_project_id")
    with pytest.raises(ProviderError) as e:
        GoogleVertexProvider._new_client(runtime)
    assert "GEMINI_API_KEY" in str(e.value)


def test_the_timeout_and_retries_apply_to_both(genai_stub, monkeypatch):
    for key in ("not-a-real-key", None):
        genai_stub.clear()
        if key:
            monkeypatch.setenv("GEMINI_API_KEY", key)
        else:
            monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        GoogleVertexProvider._new_client(dict(RUNTIME))
        assert genai_stub["http_options"]["timeout"] == 90000
        assert genai_stub["http_options"]["retry_options"]["attempts"] == 2

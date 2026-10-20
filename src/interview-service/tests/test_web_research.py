"""Google Search grounding contract tests with fake responses; no cloud calls."""

import hashlib
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from interviewer.ports import ProviderError
from interviewer.web_research import (
    MAX_FINDING_TEXT,
    MAX_FINDINGS,
    MAX_QUERY,
    MAX_SEARCH_HTML,
    MAX_SEARCH_QUERIES,
    MAX_SOURCES,
    MAX_SUMMARY,
    GoogleWebResearch,
    research_passages,
)


@pytest.fixture
def session():
    return {
        "session_id": "session-current", "mode": "live",
        "application": "PRIVATE-APPLICATION-DO-NOT-SEND",
        "turns": [{"text": "PRIVATE-TRANSCRIPT-DO-NOT-SEND"}],
        "runtime_snapshot": {
            "planner_model": "gemini-3.8-flash", "reasoning_effort": "medium",
            "google_project_id": "test-project", "google_location": "global",
            "google_api_version": "v1", "timeout_seconds": 23, "max_retries": 2,
            "max_output_tokens": 14000,
            "include_thoughts": False,
        },
    }


@pytest.fixture
def research_request():
    return {
        "query": "Industrial software implementation repeatability",
        "expected_information": "Public primary sources about repeatable onboarding and limits.",
        "rationale": "PRIVATE-REASON-DO-NOT-SEND",
        "target_ids": ["PRIVATE-TARGET-ID"], "condition_ids": ["PRIVATE-CONDITION-ID"],
    }


def response(text="Repeatable onboarding can reduce implementation effort."):
    return {
        "response_id": "response-safe",
        "usage_metadata": {"prompt_token_count": 19, "candidates_token_count": 12,
                           "total_token_count": 31, "extra_secret": "do-not-persist"},
        "candidates": [{
            "finish_reason": "STOP", "content": {"parts": [{"text": text}]},
            "grounding_metadata": {
                "grounding_chunks": [{"web": {
                    "uri": "https://example.org/original", "title": "Primary source",
                }}],
                "grounding_supports": [{
                    "segment": {"part_index": 0, "start_index": 0,
                                "end_index": len(text.encode("utf-8")), "text": text},
                    "grounding_chunk_indices": [0],
                }],
                "web_search_queries": ["industrial software onboarding"],
                "search_entry_point": {"rendered_content": "<div>Search suggestions</div>"},
            },
        }],
    }


class Client:
    def __init__(self, result):
        self.result = result
        self.calls = []
        self.closed = False
        self.models = SimpleNamespace(generate_content=self.generate_content)

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def close(self):
        self.closed = True


def research(session, research_request, result=None):
    client = Client(response() if result is None else result)
    adapter = GoogleWebResearch({"planner_model": "changed-unpinned-model"}, client)
    return adapter.research(session, research_request), adapter, client


def metadata(result):
    return result["candidates"][0]["grounding_metadata"]


def test_import_does_not_load_optional_sdk():
    source = str(Path(__file__).resolve().parents[1] / "src")
    program = f"import sys; sys.path.insert(0, {source!r}); import interviewer.web_research; "
    program += "assert 'google.genai' not in sys.modules"
    subprocess.run([sys.executable, "-c", program], check=True, capture_output=True, text=True)


def test_request_minimization_pinned_runtime_and_single_search_call(session, research_request):
    original = deepcopy((session, research_request))
    result, adapter, client = research(session, research_request)
    assert len(client.calls) == 1
    call = client.calls[0]
    assert json.loads(call["contents"]) == {
        "query": research_request["query"], "expected_information": research_request["expected_information"],
    }
    assert "PRIVATE-" not in json.dumps(call)
    assert call["model"] == "gemini-3.8-flash"
    config = call["config"]
    assert config["tools"] == [{"google_search": {}}]
    assert config["thinking_config"] == {"thinking_level": "MEDIUM", "include_thoughts": False}
    assert config["automatic_function_calling"] == {"disable": True}
    assert config["max_output_tokens"] == 14000
    assert adapter.last_call["max_output_tokens"] == 14000
    assert adapter.last_call["output_budget_source"] == "max_output_tokens"
    assert adapter.last_call["adapter_version"] == "1.1.0"
    assert adapter.last_call["finish_reason"] == "STOP"
    assert not {"response_schema", "response_json_schema", "response_mime_type"}.intersection(config)
    assert adapter.last_call["operation"] == "research"
    assert adapter.last_call["status"] == "succeeded"
    assert adapter.last_call["prompt_source"] == "adapter_default"
    assert adapter.last_call["grounding_status"] == "grounded"
    assert adapter.last_call["usage"] == {
        "prompt_token_count": 19, "candidates_token_count": 12, "total_token_count": 31,
    }
    assert adapter.last_call["response_id"] == "response-safe"
    assert adapter.last_call["latency_seconds"] >= 0
    assert "do-not-persist" not in json.dumps(adapter.last_call)
    assert result["session_id"] == session["session_id"]
    assert (session, research_request) == original
    assert not client.closed


def test_research_specific_model_and_output_budget_are_pinned(session, research_request):
    session["runtime_snapshot"].update(research_model="pinned-research-model", research_max_output_tokens=512)
    _, adapter, client = research(session, research_request)
    assert client.calls[0]["model"] == "pinned-research-model"
    assert client.calls[0]["config"]["max_output_tokens"] == 512
    assert adapter.last_call["output_budget_source"] == "research_max_output_tokens"


def test_medium_thinking_research_uses_saved_shared_budget_without_mutating_snapshot(session, research_request):
    # The failed live artifact reported 2827 thinking + 482 visible tokens;
    # neither this test nor those counts establish its unrecorded finish reason.
    raw = response()
    raw["usage_metadata"].update(thoughts_token_count=2827, candidates_token_count=482)
    before = deepcopy(session)
    _, adapter, client = research(session, research_request, raw)
    assert client.calls[0]["config"]["max_output_tokens"] == session["runtime_snapshot"]["max_output_tokens"] == 14000
    assert client.calls[0]["config"]["thinking_config"]["thinking_level"] == "MEDIUM"
    assert adapter.last_call["usage"]["thoughts_token_count"] == 2827
    assert len(client.calls) == 1
    assert session == before


@pytest.mark.parametrize("cap", [256, 8192, 32768, 64000])
def test_explicit_research_cap_remains_authoritative(session, research_request, cap):
    session["runtime_snapshot"]["research_max_output_tokens"] = cap
    _, adapter, client = research(session, research_request)
    assert client.calls[0]["config"]["max_output_tokens"] == cap
    assert adapter.last_call["max_output_tokens"] == cap


@pytest.mark.parametrize("cap", [255, 64001, None, True, 1.5])
def test_invalid_budget_does_not_fall_back_or_make_a_call(session, research_request, cap):
    session["runtime_snapshot"]["research_max_output_tokens"] = cap
    client = Client(response())
    with pytest.raises(ProviderError, match="output token limit"):
        GoogleWebResearch({}, client).research(session, research_request)
    assert client.calls == []


def test_legacy_budgetless_fixture_has_explicit_auditable_default(session, research_request):
    session["runtime_snapshot"].pop("max_output_tokens")
    _, adapter, client = research(session, research_request)
    assert client.calls[0]["config"]["max_output_tokens"] == 14000
    assert adapter.last_call["output_budget_source"] == "adapter_default"


def test_saved_research_prompt_is_used_and_identified(session, research_request):
    prompt = "Pinned generic research policy from this session."
    session["prompts_snapshot"] = {"investigation_research.txt": prompt}
    _, adapter, client = research(session, research_request)
    assert client.calls[0]["config"]["system_instruction"] == prompt
    assert adapter.last_call["prompt_source"] == "session_snapshot"
    assert adapter.last_call["prompt_sha256"] == hashlib.sha256(prompt.encode()).hexdigest()
    session["prompts_snapshot"]["investigation_research.txt"] = ""
    with pytest.raises(ProviderError, match="saved research prompt is invalid"):
        adapter.research(session, research_request)
    assert len(client.calls) == 1


def test_legacy_default_matches_shipped_research_prompt():
    from interviewer.web_research import SYSTEM_PROMPT

    prompt = Path(__file__).resolve().parents[1] / "prompts" / "investigation_research.txt"
    assert prompt.read_text() == SYSTEM_PROMPT


def test_sdk_accepts_search_only_request_and_grounding_response(session, research_request):
    types = pytest.importorskip("google.genai.types")
    raw = response()
    raw["usage_metadata"].pop("extra_secret")
    typed = types.GenerateContentResponse.model_validate(raw)
    result, _, client = research(session, research_request, typed)
    config = types.GenerateContentConfig.model_validate(client.calls[0]["config"])
    assert config.tools[0].google_search is not None
    assert config.response_schema is None
    assert result["grounding_status"] == "grounded"
    assert result["findings"][0]["text"] == raw["candidates"][0]["content"]["parts"][0]["text"]


def test_findings_use_utf8_offsets_in_original_parts_and_exclude_thoughts(session, research_request):
    raw = response()
    text = "前言。 Repeatable work helps. 未验证。"
    supported = "Repeatable work helps."
    start = len("前言。 ".encode("utf-8"))
    raw["candidates"][0]["content"]["parts"] = [
        {"text": "SECRET-THOUGHT", "thought": True}, {"text": text},
    ]
    metadata(raw)["grounding_supports"] = [{
        "segment": {"part_index": 1, "start_index": start,
                    "end_index": start + len(supported.encode("utf-8")), "text": supported},
        "grounding_chunk_indices": [0],
    }]
    result, _, _ = research(session, research_request, raw)
    assert result["summary"] == text
    assert result["response_parts"] == [{"part_index": 1, "text": text}]
    assert "SECRET-THOUGHT" not in json.dumps(result)
    assert result["findings"][0]["segment"] == {
        "part_index": 1, "start_index": start, "end_index": start + len(supported),
        "text": supported,
    }
    passage = research_passages(result, session["session_id"])[0]
    assert passage["text"] == supported
    assert passage["grounding_segment"] == result["findings"][0]["segment"]
    assert "未验证" not in passage["text"]


def test_proto_omitted_zero_offsets_and_camel_case_metadata(session, research_request):
    raw = {
        "candidates": [{"content": {"parts": [{"text": "Hello"}]}, "finishReason": "STOP",
                        "groundingMetadata": {
                            "groundingChunks": [{"web": {"uri": "https://example.org"}}],
                            "groundingSupports": [{"segment": {"endIndex": 5}, "groundingChunkIndices": [0]}],
                            "webSearchQueries": ["Hello"],
                        }}],
    }
    result, _, _ = research(session, research_request, raw)
    assert result["findings"][0]["segment"] == {
        "part_index": 0, "start_index": 0, "end_index": 5, "text": "Hello",
    }


@pytest.mark.parametrize("segment", [
    {"start_index": -1, "end_index": 3},
    {"start_index": False, "end_index": 3},
    {"start_index": 1, "end_index": 3},  # Splits a multibyte character.
    {"end_index": 999},
    {"end_index": 3, "text": "mismatched"},
    {"part_index": 1, "end_index": 3},
    {"part_index": True, "end_index": 3},
    {"start_index": 3, "end_index": 3},
    {"start_index": 0},
])
def test_malformed_or_unsupported_segments_never_become_findings(session, research_request, segment):
    raw = response("中abc")
    metadata(raw)["grounding_supports"][0]["segment"] = segment
    result, _, _ = research(session, research_request, raw)
    assert result["grounding_status"] == "ungrounded"
    assert result["findings"] == []
    assert research_passages(result, session["session_id"]) == []


@pytest.mark.parametrize("indices", [[], [-1], [1], [True], ["0"], [0, 1], [0] * (MAX_SOURCES + 1)])
def test_invalid_grounding_references_fail_closed(session, research_request, indices):
    raw = response()
    metadata(raw)["grounding_supports"][0]["grounding_chunk_indices"] = indices
    result, _, _ = research(session, research_request, raw)
    assert result["grounding_status"] == "ungrounded"


def test_original_source_indexes_and_multiple_sources_are_preserved(session, research_request):
    raw = response()
    redirect = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/token"
    metadata(raw)["grounding_chunks"] = [
        {"web": {"uri": "javascript:alert(1)"}},
        {"web": {"uri": redirect, "title": "Google redirect"}},
        {"web": {"uri": "https://publisher.example/paper", "title": "Paper"}},
    ]
    metadata(raw)["grounding_supports"][0]["grounding_chunk_indices"] = [2, 1, 2]
    result, _, _ = research(session, research_request, raw)
    assert [source["grounding_chunk_index"] for source in result["sources"]] == [1, 2]
    assert result["sources"][0]["url"] == redirect
    assert result["sources"][0]["url_kind"] == "google_search_redirect"
    finding = result["findings"][0]
    assert finding["grounding_chunk_indices"] == [2, 1, 2]
    assert len(finding["source_ids"]) == 2
    passage = research_passages(result, session["session_id"])[0]
    assert passage["source_ids"] == finding["source_ids"]
    assert passage["grounding_chunk_indices"] == [2, 1, 2]
    assert [source["grounding_chunk_index"] for source in passage["sources"]] == [2, 1]


@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "data:text/html,bad", "/relative", "https://",
    "https://user:password@example.org/path", "https://example.org/path\nsecret",
    "https://example.org/path\x7f", "https://example.org:wrong/path",
    "https://example.org\\@elsewhere.example/", "https://example.org/a b",
])
def test_unsafe_urls_are_not_citable(session, research_request, url):
    raw = response()
    metadata(raw)["grounding_chunks"][0]["web"]["uri"] = url
    result, _, _ = research(session, research_request, raw)
    assert result["sources"] == []
    assert result["findings"] == []
    assert result["grounding_status"] == "ungrounded"


@pytest.mark.parametrize("raw", [
    {}, {"candidates": []},
    {"candidates": [{"content": {"parts": [{"text": "Unsupported generated claim."}]}}]},
])
def test_missing_grounding_is_explicitly_ungrounded(session, research_request, raw):
    result, adapter, _ = research(session, research_request, raw)
    assert result["grounding_status"] == "ungrounded"
    assert result["findings"] == []
    assert research_passages(result, session["session_id"]) == []
    assert adapter.last_call["status"] == "succeeded"


def test_metadata_without_support_and_nonweb_sources_are_not_evidence(session, research_request):
    raw = response()
    metadata(raw)["grounding_chunks"] = [{"retrieved_context": {"uri": "gs://private/data"}}]
    result, _, _ = research(session, research_request, raw)
    assert not result["sources"] and not result["findings"]
    raw = response()
    metadata(raw)["grounding_supports"] = []
    result, _, _ = research(session, research_request, raw)
    assert result["sources"] and not result["findings"]
    assert research_passages(result, session["session_id"]) == []


def test_output_is_bounded_without_fabricating_or_truncating_findings(session, research_request):
    raw = response("A" * (MAX_SUMMARY + 20))
    base_support = {"segment": {"start_index": 0, "end_index": 1, "text": "A"}, "grounding_chunk_indices": [0]}
    metadata(raw)["grounding_chunks"] *= MAX_SOURCES + 1
    metadata(raw)["grounding_supports"] = [deepcopy(base_support) for _ in range(MAX_FINDINGS + 1)]
    metadata(raw)["web_search_queries"] = ["safe"] * (MAX_SEARCH_QUERIES + 1)
    result, _, _ = research(session, research_request, raw)
    assert len(result["summary"]) == MAX_SUMMARY
    assert len(result["sources"]) == MAX_SOURCES
    assert len(result["findings"]) == MAX_FINDINGS
    assert len(result["search_queries"]) == MAX_SEARCH_QUERIES
    assert all(finding["text"] == "A" for finding in result["findings"])
    for segment in (
        {"start_index": MAX_SUMMARY, "end_index": MAX_SUMMARY + 1, "text": "A"},
        {"start_index": 0, "end_index": MAX_FINDING_TEXT + 1},
    ):
        metadata(raw)["grounding_supports"] = [{"segment": segment, "grounding_chunk_indices": [0]}]
        result, _, _ = research(session, research_request, raw)
        assert result["findings"] == []


def test_search_suggestions_are_retained_exactly_as_untrusted_html(session, research_request):
    raw = response()
    html = '<div onclick="alert(1)"><script>untrusted()</script>Search</div>'
    metadata(raw)["search_entry_point"]["rendered_content"] = html
    result, _, _ = research(session, research_request, raw)
    assert result["search_entry_point_html"] == html
    assert any("untrusted" in item and "sandbox" in item for item in result["limitations"])
    metadata(raw)["search_entry_point"]["rendered_content"] = "X" * (MAX_SEARCH_HTML + 1)
    result, _, _ = research(session, research_request, raw)
    assert result["search_entry_point_html"] == ""
    assert any("HTML was omitted" in item for item in result["limitations"])


def test_passages_remain_frozen_derived_context_with_session_ownership(session, research_request):
    result, _, _ = research(session, research_request)
    before = deepcopy(result)
    passages = research_passages(result, session["session_id"])
    assert passages == research_passages(result, session["session_id"])
    passage = passages[0]
    assert passage["session_id"] == session["session_id"]
    assert passage["scope"] == "shared_knowledge"
    assert passage["original_or_derived"] == "derived"
    assert passage["retrieval_mode"] == "google_search_grounding"
    assert passage["score"] is None
    assert passage["publication_date"] is None
    assert "not a source-page quote or applicant proof" in passage["interpretation_limit"]
    assert passage["research_id"].startswith("research_")
    assert len(passage["research_id"].removeprefix("research_")) == 32
    assert passage["source_id"].startswith(passage["research_id"])
    assert len(passage["content_hash"]) == 64
    assert result == before
    passages[0]["sources"][0]["title"] = "mutated external copy"
    assert result == before
    with pytest.raises(ValueError, match="different or missing session"):
        research_passages(result, "another-session")
    second, _, _ = research(session, research_request)
    assert second["research_id"] != result["research_id"]
    assert second["sources"][0]["source_id"] != result["sources"][0]["source_id"]


@pytest.mark.parametrize("mutation", ["text", "index", "source", "part"])
def test_tampered_frozen_research_cannot_be_exported(session, research_request, mutation):
    result, _, _ = research(session, research_request)
    if mutation == "text":
        result["findings"][0]["text"] = "Invented company fact."
    elif mutation == "index":
        result["findings"][0]["grounding_chunk_indices"] = [99]
    elif mutation == "source":
        result["sources"][0]["url"] = "javascript:bad()"
    else:
        result["response_parts"][0]["text"] = "Different text."
    with pytest.raises(ValueError):
        research_passages(result, session["session_id"])


@pytest.mark.parametrize("mutation", ["demo", "id", "query", "information", "thoughts", "tokens"])
def test_invalid_request_never_calls_provider_or_reuses_previous_call_metadata(session, research_request, mutation):
    adapter = GoogleWebResearch({}, Client(response()))
    adapter.research(session, research_request)
    if mutation == "demo":
        session["mode"] = "demo"
    elif mutation == "id":
        session["session_id"] = ""
    elif mutation == "query":
        research_request["query"] = "X" * (MAX_QUERY + 1)
    elif mutation == "information":
        research_request["expected_information"] = ""
    elif mutation == "thoughts":
        session["runtime_snapshot"]["include_thoughts"] = True
    else:
        session["runtime_snapshot"]["research_max_output_tokens"] = True
    with pytest.raises(ProviderError):
        adapter.research(session, research_request)
    assert len(adapter.client.calls) == 1
    assert adapter.last_call == {}


@pytest.mark.parametrize("finish_reason", ["MAX_TOKENS", "SAFETY", "MALFORMED_FUNCTION_CALL"])
def test_incomplete_generation_is_not_accepted(session, research_request, finish_reason):
    raw = response()
    raw["candidates"][0]["finish_reason"] = finish_reason
    client = Client(raw)
    adapter = GoogleWebResearch({}, client)
    with pytest.raises(ProviderError, match="did not finish a complete response"):
        adapter.research(session, research_request)
    assert adapter.last_call["status"] == "failed"
    assert adapter.last_call["finish_reason"] == finish_reason
    assert adapter.last_call["max_output_tokens"] == 14000
    # Even a response with otherwise valid supported segments must be rejected.
    assert metadata(raw)["grounding_supports"]
    assert "grounding_status" not in adapter.last_call
    assert len(client.calls) == 1


def test_unknown_finish_reason_is_sanitized_without_accepting_partial_grounding(session, research_request):
    raw = response()
    raw["candidates"][0]["finish_reason"] = "SECRET-UNTRUSTED-REASON"
    client = Client(raw)
    adapter = GoogleWebResearch({}, client)
    with pytest.raises(ProviderError) as exc:
        adapter.research(session, research_request)
    assert adapter.last_call["finish_reason"] == "UNRECOGNIZED"
    assert "SECRET" not in str(exc.value)
    assert "SECRET" not in json.dumps(adapter.last_call)
    assert len(client.calls) == 1


@pytest.mark.parametrize("failure", [False, True])
def test_owned_client_is_closed_and_failures_are_sanitized(session, research_request, monkeypatch, failure):
    client = Client(RuntimeError("SECRET raw provider failure") if failure else response())
    runtime_used = []

    def new_client(runtime):
        runtime_used.append(deepcopy(runtime))
        return client

    monkeypatch.setattr(GoogleWebResearch, "_new_client", staticmethod(new_client))
    adapter = GoogleWebResearch({"google_project_id": "unselected"})
    if failure:
        with pytest.raises(ProviderError) as error:
            adapter.research(session, research_request)
        assert "SECRET" not in str(error.value)
        assert "SECRET" not in json.dumps(adapter.last_call)
        assert adapter.last_call["status"] == "failed"
        assert adapter.last_call["error_type"] == "RuntimeError"
    else:
        adapter.research(session, research_request)
    assert client.closed
    assert runtime_used == [session["runtime_snapshot"]]
    assert len(client.calls) == 1


def test_vertex_client_uses_adc_project_timeout_and_retry_settings(session, monkeypatch):
    genai = pytest.importorskip("google.genai")
    calls = []
    sentinel = object()

    def new_client(**kwargs):
        calls.append(kwargs)
        return sentinel

    monkeypatch.setattr(genai, "Client", new_client)
    assert GoogleWebResearch._new_client(session["runtime_snapshot"]) is sentinel
    assert calls == [{
        "vertexai": True, "project": "test-project", "location": "global",
        "http_options": {"api_version": "v1", "timeout": 23000, "retry_options": {"attempts": 3}},
    }]

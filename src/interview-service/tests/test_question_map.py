"""Proposal-only question maps: fake SDK responses, no credentials or network."""

import hashlib
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from interviewer.google_provider import _google_json_schema
from interviewer.question_map import QuestionMap, QuestionMapService

APPLICATION = "We build quoting software. Two shops are testing unpaid pilots."
TEAM = "Two founders have manufacturing and software experience."


def proposal():
    return {
        "title": "Quotation workflow questions",
        "summary": "The proposal reports unpaid pilots; customer value remains untested.",
        "evidence": [{"id": "E1", "quote": "Two shops are testing unpaid pilots.",
                      "source": "application"}],
        "hypotheses": [{"id": "H1", "statement": "The draft workflow might reduce estimating effort.",
                        "evidence_ids": ["E1"], "uncertainty": "No measured effort is supplied."}],
        "questions": [{"id": "Q1", "text": "How do pilot estimators currently prepare a quote?",
                       "hypothesis_ids": ["H1"], "evidence_ids": ["E1"],
                       "rationale": "Establish the reported workflow before testing effort savings."}],
    }


def runtime():
    return {"planner_model": "gemini-explicit-test", "google_project_id": "test-project",
            "google_location": "global", "max_retries": 4, "reasoning_effort": "high",
            "max_output_tokens": 24000, "api_key": "SECRET-DO-NOT-SAVE"}


def fake_service(tmp_path, output=None, exception=None, response=None):
    calls, runtimes, closed = [], [], []

    def generate_content(**request):
        calls.append(request)
        pending = json.loads(next(tmp_path.glob("qm_*.json")).read_text())
        assert pending["status"] == "pending"
        assert pending["input"]["application"] == APPLICATION
        assert pending["effective_runtime"]["max_retries"] == 0
        if exception:
            raise exception
        return response or SimpleNamespace(
            parsed=deepcopy(output if output is not None else proposal()), candidates=[],
            response_id="response-test", usage_metadata={"total_token_count": 123},
        )

    def factory(effective):
        runtimes.append(deepcopy(effective))
        return SimpleNamespace(models=SimpleNamespace(generate_content=generate_content),
                               close=lambda: closed.append(True))

    return QuestionMapService(runtime(), tmp_path, factory), calls, runtimes, closed


def test_one_call_pins_runtime_preserves_inputs_and_persists_valid_map(tmp_path):
    service, calls, runtimes, closed = fake_service(tmp_path)
    original = runtime()
    record = service.create(APPLICATION, TEAM, "Test profile")
    assert record["status"] == "ready"
    assert record["result"] == proposal()
    assert record["input"] == {"application": APPLICATION, "team_context": TEAM,
                               "profile_name": "Test profile"}
    assert record["model"] == "gemini-explicit-test"
    assert record["hypothesis_status"] == "provisional"
    assert record["evidence_provenance"] == "founder_reported_unverified"
    assert record["basis"] == "proposal_only"
    assert len(calls) == len(runtimes) == len(closed) == 1
    assert runtimes[0]["timeout_seconds"] == 120
    assert runtimes[0]["max_retries"] == 0
    assert runtimes[0]["max_output_tokens"] == 6000
    assert runtimes[0]["reasoning_effort"] == "low"
    assert original == runtime()
    assert calls[0]["model"] == record["model"]
    config = calls[0]["config"]
    assert record["prompt_snapshot"] == config["system_instruction"]
    assert record["prompt_sha256"] == hashlib.sha256(
        config["system_instruction"].encode("utf-8")
    ).hexdigest()
    assert config["thinking_config"] == {"thinking_level": "LOW", "include_thoughts": False}
    assert config["automatic_function_calling"] == {"disable": True}
    assert config["response_json_schema"] == _google_json_schema(QuestionMap)
    assert "tools" not in config
    assert "provisional" in config["system_instruction"]
    assert json.loads(calls[0]["contents"]) == record["input"]
    assert record["call"]["provider_status"] == "succeeded"
    assert record["call"]["validation_status"] == "accepted"
    assert record["call"]["usage"] == {"total_token_count": 123}
    assert service.get(record["id"]) == record
    record["result"]["title"] = "Mutated caller copy"
    assert service.get(record["id"])["result"]["title"] == proposal()["title"]
    assert len(calls) == 1  # GET is a file read, never a retry/model call.
    assert len(list(tmp_path.iterdir())) == 1  # No incomplete temporary files.
    assert "SECRET-DO-NOT-SAVE" not in next(tmp_path.glob("*.json")).read_text()


@pytest.mark.parametrize("mutation", [
    lambda p: p["evidence"][0].update(quote="We have paying customers."),
    lambda p: p["evidence"][0].update(source="team_context"),
    lambda p: p["evidence"].append(deepcopy(p["evidence"][0])),
    lambda p: p["hypotheses"][0].update(evidence_ids=["E404"]),
    lambda p: p["questions"][0].update(hypothesis_ids=["H404"]),
    lambda p: p["questions"][0].update(evidence_ids=["E404"]),
    lambda p: p["questions"][0].update(evidence_ids=["E1", "E1"]),
    lambda p: p["questions"][0].update(hypothesis_ids=["H1", "H1"]),
    lambda p: p["hypotheses"][0].update(id="Q1"),
    lambda p: p["hypotheses"][0].update(uncertainty="  "),
    lambda p: p["evidence"][0].update(quote=" "),
])
def test_semantic_boundary_validation_rejects_bad_quotes_ids_or_refs_without_repair(tmp_path, mutation):
    output = proposal()
    mutation(output)
    service, calls, _, closed = fake_service(tmp_path, output=output)
    record = service.create(APPLICATION, TEAM)
    assert record["status"] == "error"
    assert record["result"] is None
    assert record["response"] is not None  # Typed rejected proposal is retained separately.
    assert record["call"]["provider_status"] == "succeeded"
    assert record["call"]["validation_status"] == "rejected"
    assert "No repair or fallback" in record["error"]
    assert service.get(record["id"]) == record
    assert len(calls) == len(closed) == 1


@pytest.mark.parametrize("mutation", [
    lambda p: p.update(questions=[]),
    lambda p: p.update(questions=p["questions"] * 9),
    lambda p: p["hypotheses"][0].update(status="verified"),
    lambda p: p["questions"][0].update(hypothesis_ids=[]),
    lambda p: p["evidence"][0].update(source="web_research"),
])
def test_schema_failures_saved_without_partial_result(tmp_path, mutation):
    output = proposal()
    mutation(output)
    service, calls, _, _ = fake_service(tmp_path, output=output)
    record = service.create(APPLICATION)
    assert record["status"] == "error"
    assert record["result"] is None
    assert record["response"] is None
    assert record["call"]["error_type"] == "ValidationError"
    assert len(calls) == 1


def test_provider_failure_preserves_safe_metadata_without_error_body_or_retry(tmp_path):
    class QuotaError(Exception):
        code = 429
        status = "RESOURCE_EXHAUSTED"

    service, calls, _, closed = fake_service(tmp_path, exception=QuotaError("token=SECRET-ERROR-BODY"))
    record = service.create(APPLICATION)
    assert record["status"] == "error"
    assert record["call"]["provider_error_code"] == 429
    assert record["call"]["provider_error_status"] == "RESOURCE_EXHAUSTED"
    assert record["call"]["provider_status"] == "failed"
    assert record["call"]["validation_status"] == "not_run"
    assert "HTTP 429" in record["error"]
    assert "SECRET-ERROR-BODY" not in json.dumps(record)
    assert service.get(record["id"]) == record
    assert len(calls) == len(closed) == 1


def test_visible_json_fallback_ignores_thought_parts(tmp_path):
    response = SimpleNamespace(parsed=None, candidates=[SimpleNamespace(
        finish_reason="STOP", content=SimpleNamespace(parts=[
            SimpleNamespace(text="DO-NOT-SAVE-THOUGHT", thought=True),
            SimpleNamespace(text=json.dumps(proposal()), thought=False),
        ]),
    )])
    service, calls, _, _ = fake_service(tmp_path, response=response)
    record = service.create(APPLICATION)
    assert record["status"] == "ready"
    assert record["call"]["finish_reason"] == "STOP"
    assert "DO-NOT-SAVE-THOUGHT" not in json.dumps(record)
    assert len(calls) == 1


def test_nonstop_response_is_not_accepted_even_with_valid_parsed_output(tmp_path):
    response = SimpleNamespace(parsed=proposal(), candidates=[SimpleNamespace(finish_reason="MAX_TOKENS")])
    service, calls, _, _ = fake_service(tmp_path, response=response)
    record = service.create(APPLICATION)
    assert record["status"] == "error"
    assert record["call"]["finish_reason"] == "MAX_TOKENS"
    assert record["result"] is None
    assert len(calls) == 1


def test_team_source_exact_quotes_are_valid(tmp_path):
    output = proposal()
    output["evidence"][0].update(source="team_context", quote=TEAM)
    service, _, _, _ = fake_service(tmp_path, output=output)
    assert service.create(APPLICATION, TEAM)["status"] == "ready"


@pytest.mark.parametrize("identity", ["../secret", "qm_../secret", "qm_short", "", None])
def test_get_rejects_invalid_id_without_client_or_filesystem_write(tmp_path, identity):
    service, calls, _, _ = fake_service(tmp_path)
    with pytest.raises(ValueError, match="identifier"):
        service.get(identity)
    assert not calls
    assert not list(tmp_path.iterdir())


def test_missing_get_no_model_call(tmp_path):
    service, calls, _, _ = fake_service(tmp_path)
    with pytest.raises(FileNotFoundError):
        service.get("qm_" + "1" * 32)
    assert not calls


def test_client_setup_failure_is_saved_without_raw_credentials(tmp_path):
    def failing_factory(_runtime):
        raise RuntimeError("ADC secret details")

    service = QuestionMapService(runtime(), tmp_path, failing_factory)
    record = service.create(APPLICATION)
    assert record["status"] == "error"
    assert record["call"]["provider_status"] == "not_called"
    assert "ADC secret" not in json.dumps(record)
    assert service.get(record["id"]) == record


def test_invalid_input_and_missing_selected_model_do_not_call_provider(tmp_path):
    service, calls, _, _ = fake_service(tmp_path)
    with pytest.raises(ValueError):
        service.create(" ")
    with pytest.raises(ValueError):
        service.create("x" * 30001)
    with pytest.raises(ValueError, match="selected model"):
        QuestionMapService({}, tmp_path)
    assert not calls
    assert not list(tmp_path.iterdir())

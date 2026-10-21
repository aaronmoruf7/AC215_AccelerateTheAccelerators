import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import pytest

from interviewer.corpus_release import ReleaseError


@pytest.fixture
def checker():
    spec = importlib.util.spec_from_file_location("corpus_checks_test", Path(__file__).parents[1] / "scripts/corpus_checks.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def passage(source_id="FUND01", **overrides):
    return {
        "chunk_id": "chunk_actual", "source_id": source_id, "scope": "shared_knowledge",
        "text": "Bookings and recognized revenue measure different things.",
        "original_or_derived": "original", "url": "https://example.org/metrics",
        "corpus_release_id": "test-v1", "corpus_release_digest": "digest",
        **overrides,
    }


class SearchOnlyService:
    """No ingestion, provider or model interfaces: run_checks can only search."""

    corpus_release_id = "test-v1"
    corpus_release_digest = "digest"
    info = {"mode": "sentence_transformers", "embedding_model": "fixture-real-mode"}

    def __init__(self, chunks):
        self.chunks = chunks
        self.calls = []

    def search(self, query, **filters):
        self.calls.append({"query": query, **filters})
        return deepcopy(self.chunks)


def test_searches_competitive_corpus_and_checks_actual_passage(checker):
    service = SearchOnlyService([passage("OTHER"), passage()])
    result = checker.run_checks(service, checks=[checker.CHECKS[0]])
    assert result["passed"] and result["paid_llm_calls"] == 0
    assert result["queries"][0]["first_suitable_rank"] == 2
    assert result["summary"]["mean_reciprocal_rank"] == 0.5
    assert "allowed_source_ids" not in service.calls[0]
    assert service.calls[0]["corpus_release_id"] == "test-v1"
    assert result["queries"][0]["chunks"][1]["text"] == passage()["text"]


@pytest.mark.parametrize("chunk", [
    passage(text="A completely unrelated paragraph.", title="Bookings revenue gross"),
    passage("OTHER"),
    passage(original_or_derived="derived"),
    passage(url=None),
])
def test_source_id_or_title_alone_cannot_pass(checker, chunk):
    result = checker.run_checks(SearchOnlyService([chunk]), checks=[checker.CHECKS[0]])
    assert not result["passed"]
    assert not result["queries"][0]["checks"]["expected_original_passage_with_anchors"]


@pytest.mark.parametrize("overrides,failed_check", [
    ({"scope": "program_guidance"}, "scope_and_profile_isolated"),
    ({"session_id": "other-private-session"}, "scope_and_profile_isolated"),
    ({"corpus_release_id": "another-release"}, "release_isolated"),
    ({"corpus_release_digest": "changed"}, "release_isolated"),
])
def test_scope_private_and_release_leakage_fail_even_with_relevant_text(checker, overrides, failed_check):
    result = checker.run_checks(SearchOnlyService([passage(**overrides)]), checks=[checker.CHECKS[0]])
    assert not result["passed"]
    assert not result["queries"][0]["checks"][failed_check]


def test_other_profile_guidance_fails(checker):
    chunk = passage("YC05", scope="program_guidance", profile_id="other",
                    text="All founders attend the ten minute Zoom interview.")
    result = checker.run_checks(SearchOnlyService([chunk]), checks=[checker.CHECKS[-1]])
    assert not result["passed"]
    assert not result["queries"][0]["checks"]["scope_and_profile_isolated"]


def test_empty_results_are_failed_development_evidence(checker):
    result = checker.run_checks(SearchOnlyService([]), checks=[checker.CHECKS[0]])
    assert result["status"] == "needs_review"
    assert result["summary"]["passed"] == 0
    assert result["queries"][0]["chunks"] == []


def test_rejects_hash_unpinned_and_source_allowlist(checker):
    service = SearchOnlyService([])
    service.info = {"mode": "offline_demo_hash"}
    with pytest.raises(ReleaseError, match="real"):
        checker.run_checks(service)
    service.info = {"mode": "sentence_transformers"}
    service.corpus_release_id = None
    with pytest.raises(ReleaseError, match="verified"):
        checker.run_checks(service)
    service.corpus_release_id = "test-v1"
    check = {**checker.CHECKS[0], "filters": {"allowed_source_ids": ["FUND01"]}}
    with pytest.raises(ReleaseError, match="allowlist"):
        checker.run_checks(service, checks=[check])
    with pytest.raises(ReleaseError, match="At least one"):
        checker.run_checks(service, checks=[])


def test_all_development_queries_search_without_source_prefilter(checker):
    service = SearchOnlyService([])
    result = checker.run_checks(service)
    assert len(result["queries"]) == 10
    assert all("allowed_source_ids" not in row for row in service.calls)
    assert all(row["scope"] == "shared_knowledge" for row in service.calls[:-1])
    assert service.calls[-1]["scope"] == "program_guidance"


@pytest.mark.parametrize("text", [
    "The terrifying question is a company's right to exist. Founder-market fit supplies a positive indicator.",
    "Do people care enough about the problem? Positive indicators should be assessed without confirmation bias.",
    "Does the product change behavior? Retained users are positive indicators of continued use.",
    "Will customers pay enough? Test the asking price and value exchange to resolve this terrifying question.",
])
def test_pmf_check_accepts_four_question_framework_passages(checker, text):
    check = next(row for row in checker.CHECKS if row["name"] == "four_questions_for_product_market_fit")
    result = checker.run_checks(SearchOnlyService([passage("INV01", text=text)]), checks=[check])
    assert result["passed"]


def test_pmf_check_rejects_other_archetype_framework_even_with_expected_source_id(checker):
    check = next(row for row in checker.CHECKS if row["name"] == "four_questions_for_product_market_fit")
    text = "Hair on fire, hard fact and future vision describe different product market fit paths for customer problems."
    result = checker.run_checks(SearchOnlyService([passage("INV01", text=text)]), checks=[check])
    assert not result["passed"]
    assert not result["queries"][0]["checks"]["expected_original_passage_with_anchors"]


def test_cli_replays_real_embeddings_and_persists_failures_without_secrets(checker, monkeypatch, tmp_path):
    calls = []
    service = SearchOnlyService([])

    def replay(*args, **kwargs):
        calls.append(kwargs)
        return service, {"corpus_release_id": "test-v1"}

    monkeypatch.setattr(checker, "replay_release", replay)
    output = tmp_path / "checks.json"
    secret = "postgresql://user:private-password@private-host/db"
    code = checker.main(["--release", str(tmp_path / "releases/test.json"),
                         "--database-url", secret, "--output", str(output)])
    assert code == 2
    assert calls[0]["demo"] is False
    assert json.loads(output.read_text())["status"] == "needs_review"
    assert "private-password" not in output.read_text()
    assert "private-host" not in output.read_text()
    with pytest.raises(ReleaseError, match="already exists"):
        checker.run_from_release(release="unused", database_url=secret, output=output)


def test_cli_sanitizes_driver_failure(checker, monkeypatch, tmp_path, capsys):
    def fail(*args, **kwargs):
        raise RuntimeError("postgresql://user:private-password@private-host/db")

    monkeypatch.setattr(checker, "replay_release", fail)
    output = tmp_path / "checks.json"
    assert checker.main(["--release", "unused", "--output", str(output)]) == 2
    assert "private-password" not in capsys.readouterr().out
    assert not output.exists()

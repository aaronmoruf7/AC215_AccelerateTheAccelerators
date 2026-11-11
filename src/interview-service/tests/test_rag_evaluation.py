import importlib.util
import json
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic import ValidationError

from interviewer.rag_evaluation import (
    EvaluationError,
    RetrievalSuite,
    evaluate_retrieval,
    load_suite,
    render_markdown,
    sha256,
    validate_labels,
)

ROOT = Path(__file__).parents[1]


@pytest.fixture
def suite():
    return load_suite(ROOT / "config/rag_evaluation.yaml")[0]


def chunk(suite, source="FUND01", identity="chunk_a", **changes):
    text = "Bookings and recognized revenue differ from gross merchandise volume."
    return {
        "chunk_id": identity, "source_id": source, "title": "Metrics",
        "url": "https://example.org/metrics", "text": text, "content_hash": sha256(text),
        "source_content_hash": "f" * 64, "scope": "shared_knowledge", "session_id": None,
        "original_or_derived": "original", "score": 0.6,
        "corpus_release_id": suite.corpus_release_id,
        "corpus_release_digest": suite.corpus_release_digest, **changes,
    }


class SearchOnly:
    def __init__(self, suite, responses):
        self.corpus_release_id = suite.corpus_release_id
        self.corpus_release_digest = suite.corpus_release_digest
        self.info = {"mode": "sentence_transformers", "engine": "sqlite",
                     "embedding_model": "fixture", "dimension": 384}
        self.responses = responses
        self.calls = []

    def search(self, query, **filters):
        self.calls.append({"query": query, **filters})
        return deepcopy(self.responses[len(self.calls) - 1])


def subset(suite, count=1):
    return suite.model_copy(update={"cases": suite.cases[:count]})


def test_source_rank_metrics_count_misses_and_keep_unjudged_results(suite):
    suite = subset(suite, 2)
    service = SearchOnly(suite, [
        [chunk(suite, "OTHER"), chunk(suite, identity="chunk_b")],
        [],
    ])
    result = evaluate_retrieval(service, suite)
    assert result["summary"]["source_hit_at_k"] == {"1": 0.0, "3": 0.5, "5": 0.5}
    assert result["summary"]["source_mrr_at_k"] == {"1": 0.0, "3": 0.25, "5": 0.25}
    assert result["status"] == "needs_review"
    assert result["queries"][0]["passages"][0]["source_relevance"] == "unjudged"
    assert result["queries"][0]["passages"][1]["text"] == chunk(suite)["text"]
    assert "allowed_source_ids" not in service.calls[0]
    assert "sectors" not in service.calls[0]


def test_labelled_source_hit_does_not_claim_passage_semantic_relevance(suite):
    suite = subset(suite)
    unrelated = "This unrelated paragraph happens to be from the labelled document."
    service = SearchOnly(suite, [[chunk(suite, text=unrelated, content_hash=sha256(unrelated))]])
    result = evaluate_retrieval(service, suite)
    assert result["summary"]["source_hit_at_k"]["1"] == 1
    assert result["summary"]["queries_with_anchor_suitable_passage"] == 0


def test_derived_card_cannot_masquerade_as_labelled_original(suite):
    suite = subset(suite)
    result = evaluate_retrieval(SearchOnly(suite, [[chunk(suite, original_or_derived="derived")]]), suite)
    assert result["summary"]["source_mrr_at_k"]["5"] == 0
    assert result["queries"][0]["passages"][0]["source_relevance"] == "unjudged"


@pytest.mark.parametrize("changes", [
    {"session_id": "foreign-private-session"},
    {"scope": "venture_private"},
    {"corpus_release_id": "different"},
    {"corpus_release_digest": "e" * 64},
    {"content_hash": "wrong"},
    {"url": "https://user:secret@example.org/private"},
    {"url": "javascript:alert(1)"},
    {"score": float("nan")},
])
def test_invalid_or_foreign_context_is_rejected_not_serialized(suite, changes):
    suite = subset(suite)
    with pytest.raises(EvaluationError):
        evaluate_retrieval(SearchOnly(suite, [[chunk(suite, **changes)]]), suite)


def test_program_profile_is_scoped_and_checked(suite):
    suite = suite.model_copy(update={"cases": [suite.cases[-1]]})
    row = chunk(suite, "YC05", scope="program_guidance", profile_id="wrong")
    service = SearchOnly(suite, [[row]])
    with pytest.raises(EvaluationError, match="isolation"):
        evaluate_retrieval(service, suite)
    assert service.calls[0]["profile_id"] == "yc_public_guidance"


def test_hash_or_unpinned_service_is_not_semantic_evaluation(suite):
    service = SearchOnly(suite, [])
    service.info["mode"] = "offline_demo_hash"
    with pytest.raises(EvaluationError, match="real"):
        evaluate_retrieval(service, suite)
    service.info["mode"] = "sentence_transformers"
    service.corpus_release_digest = "different"
    with pytest.raises(EvaluationError, match="pinned"):
        evaluate_retrieval(service, suite)
    assert not service.calls


def test_fixture_schema_forbids_source_prefilters_and_duplicate_cases(suite):
    payload = suite.model_dump()
    payload["cases"][0]["allowed_source_ids"] = ["FUND01"]
    with pytest.raises(ValidationError):
        RetrievalSuite.model_validate(payload)
    payload = suite.model_dump()
    payload["cases"].append(deepcopy(payload["cases"][0]))
    with pytest.raises(ValidationError, match="unique"):
        RetrievalSuite.model_validate(payload)


def test_labels_must_exist_in_release_and_match_scope(suite):
    suite = subset(suite)
    verified = {"manifest": {"release_id": suite.corpus_release_id,
                            "release_digest": suite.corpus_release_digest}, "documents": []}
    with pytest.raises(EvaluationError, match="original source"):
        validate_labels(suite, verified)
    verified["documents"] = [{"source_id": "FUND01", "scope": "program_guidance",
                              "original_or_derived": "original"}]
    with pytest.raises(EvaluationError, match="scope"):
        validate_labels(suite, verified)
    verified["documents"][0]["scope"] = "shared_knowledge"
    validate_labels(suite, verified)


def test_markdown_lists_all_results_with_safe_bounded_excerpts(suite):
    suite = subset(suite)
    text = "<script>alert(1)</script> " + " ".join(f"word{i}" for i in range(100))
    rows = [chunk(suite, identity=f"chunk_{i}", text=text, content_hash=sha256(text)) for i in range(5)]
    result = evaluate_retrieval(SearchOnly(suite, [rows]), suite)
    result.update(labels_sha256="a" * 64, evaluator_sha256="b" * 64)
    markdown = render_markdown(result, demo_case=suite.cases[0].case_id)
    excerpts = [line[2:] for line in markdown.splitlines() if line.startswith("> ")]
    assert sum(len(line.split()) for line in excerpts) == 25
    assert "<script>" not in markdown and "&lt;script&gt;" in markdown
    assert all(row["chunk_id"] in markdown and row["content_hash"] in markdown for row in rows)
    assert text not in markdown


@pytest.fixture
def cli():
    spec = importlib.util.spec_from_file_location("rag_evaluation_cli", ROOT / "scripts/rag_evaluation.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cli_preregisters_before_replay_retains_misses_and_no_secrets(cli, monkeypatch, tmp_path, suite):
    verified = {"manifest": {"release_id": suite.corpus_release_id,
                            "release_digest": suite.corpus_release_digest},
                "documents": [{"source_id": label.source_id, "scope": case.scope,
                               "profile_id": case.profile_id, "original_or_derived": "original"}
                              for case in suite.cases for label in case.source_labels]}
    output = tmp_path / "run"
    monkeypatch.setattr(cli, "verify_release", lambda *a, **kw: verified)

    def replay(*args, **kwargs):
        assert (output / "preregistration.json").is_file()
        assert (output / "labels.yaml").read_bytes() == (ROOT / "config/rag_evaluation.yaml").read_bytes()
        assert cli.os.environ["HF_HUB_OFFLINE"] == "1"
        assert kwargs["demo"] is False
        return SearchOnly(suite, [[] for _ in suite.cases]), {"source_fetches": 0}

    monkeypatch.setattr(cli, "replay_release", replay)
    monkeypatch.setattr(cli.importlib.metadata, "version", lambda _: "test-version")
    args = ["--release", str(tmp_path / "release.json"), "--labels", str(ROOT / "config/rag_evaluation.yaml"),
            "--output-dir", str(output), "--database-url", "postgresql://user:secret@private.example/db"]
    assert cli.main(args) == 2
    result = json.loads((output / "results.json").read_text())
    assert result["summary"]["source_hit_at_k"]["5"] == 0
    assert result["summary"]["queries"] == 10
    assert not (output / "failure.json").exists()
    original = (output / "results.json").read_bytes()
    assert cli.main(args) == 2
    assert (output / "results.json").read_bytes() == original
    assert "secret" not in original.decode() and "private.example" not in original.decode()


def test_cli_transport_failure_is_safe_and_keeps_registration(cli, monkeypatch, tmp_path, suite, capsys):
    monkeypatch.setattr(cli, "verify_release", lambda *a, **kw: {})
    monkeypatch.setattr(cli, "validate_labels", lambda *a, **kw: None)

    def fail(*args, **kwargs):
        raise RuntimeError("postgresql://user:secret@private.example/db")

    monkeypatch.setattr(cli, "replay_release", fail)
    output = tmp_path / "failure"
    assert cli.main(["--release", str(tmp_path / "release.json"),
                     "--labels", str(ROOT / "config/rag_evaluation.yaml"),
                     "--output-dir", str(output)]) == 2
    assert (output / "preregistration.json").exists()
    assert (output / "failure.json").exists()
    assert not (output / "results.json").exists()
    assert "secret" not in (output / "failure.json").read_text() + capsys.readouterr().out

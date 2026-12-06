import json

import pytest

from interviewer.ingest import extract_html
from interviewer.retrieval import RetrievalService, chunk_document


@pytest.fixture
def retrieval(tmp_path):
    return RetrievalService(f"sqlite:///{tmp_path / 'retrieval.db'}", "hash", tmp_path)


def doc(source_id, scope="shared_knowledge", **kwargs):
    return {
        "source_id": source_id,
        "scope": scope,
        "title": source_id,
        "text": "Customer interview prototype evidence learning progress",
        **kwargs,
    }


def test_scope_profile_and_allowlist_boundaries(retrieval):
    retrieval.ingest_documents(
        [
            doc("YC", "program_guidance", profile_id="yc"),
            doc("TS", "program_guidance", profile_id="techstars"),
            doc("GEN"),
        ]
    )
    assert [
        x["source_id"] for x in retrieval.search("customer", "program_guidance", profile_id="yc")
    ] == ["YC"]
    assert (
        retrieval.search("customer", "program_guidance", profile_id="yc", allowed_source_ids=["TS"])
        == []
    )
    assert retrieval.search("customer", "shared_knowledge", allowed_source_ids=[]) == []
    with pytest.raises(ValueError):
        retrieval.search("customer", "program_guidance")


def test_private_session_isolation_and_idempotence(retrieval):
    retrieval.ingest_private("alice", "Customer Alice secret prototype", "application")
    retrieval.ingest_private("bob", "Customer Bob secret prototype", "application")
    retrieval.ingest_private("alice", "Customer Alice secret prototype", "application")
    alice = retrieval.search("prototype", "venture_private", session_id="alice")
    assert len(alice) == 1 and "Alice" in alice[0]["text"]
    assert retrieval.search("prototype", "shared_knowledge") == []
    with pytest.raises(ValueError):
        retrieval.search("prototype", "venture_private")
    with pytest.raises(ValueError):
        retrieval.ingest_documents([doc("private", "venture_private")])


def test_content_update_deactivates_old_chunks_and_preserves_metadata(retrieval):
    retrieval.ingest_documents([doc("A", text="Prototype old claim", url="https://example.org/a")])
    old_id = retrieval.search("prototype", "shared_knowledge")[0]["chunk_id"]
    retrieval.ingest_documents(
        [doc("A", text="Prototype corrected claim", url="https://example.org/a")]
    )
    result = retrieval.search("prototype", "shared_knowledge")
    assert len(result) == 1 and result[0]["chunk_id"] != old_id
    assert result[0]["url"] == "https://example.org/a"
    assert result[0]["retrieval_mode"] == "offline_demo_hash"
    assert "old claim" not in result[0]["text"]


def test_sector_filter_retains_general_fallback(retrieval):
    retrieval.ingest_documents(
        [
            doc("BIO", sectors=["biotech"]),
            doc("HW", sectors=["hardware"]),
            doc("GEN", sectors=["general"]),
        ]
    )
    assert {
        x["source_id"]
        for x in retrieval.search("prototype", "shared_knowledge", sectors=["hardware"])
    } == {"HW", "GEN"}


def test_chunk_ids_and_locators_are_stable():
    document = doc(
        "PDF", sections=[{"page": 3, "section": "Testing", "text": "Test evidence " * 40}]
    )
    first = chunk_document(document, words_per_chunk=30)
    assert first == chunk_document(document, words_per_chunk=30)
    assert first[0]["page"] == 3 and first[0]["span"]["word_start"] == 0
    assert first[1]["span"]["word_start"] == 30


def test_yc05_embedded_json_and_title_only_rejection():
    import html

    body = (
        "<h1>Interview</h1><p>" + "Customers and progress in a ten minute interview. " * 15 + "</p>"
    )
    payload = f"<div data-page='{html.escape(json.dumps({'props': {'htmlContent': body}}), quote=True)}'></div>".encode()
    sections = extract_html(
        payload, {"source_id": "YC05", "title": "Interview Guide", "extractor": "yc_embedded_json"}
    )
    assert "ten minute" in sections[0]["text"]
    with pytest.raises(ValueError, match="data-page"):
        extract_html(
            b"<h1>YC Interviews</h1>", {"title": "YC Guide", "extractor": "yc_embedded_json"}
        )


def test_unknown_backend_and_scope_fail(retrieval):
    with pytest.raises(ValueError):
        RetrievalService("sqlite:///:memory:", "fake")
    with pytest.raises(ValueError):
        retrieval.search("query", "all_private_sessions")

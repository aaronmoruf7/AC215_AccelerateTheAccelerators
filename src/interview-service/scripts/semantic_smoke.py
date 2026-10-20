"""Test real local embeddings with source snapshots; no paid LLM call is made."""

import json
import os
from pathlib import Path

from interviewer.retrieval import RetrievalService


def main():
    os.environ.setdefault(
        "SENTENCE_TRANSFORMERS_HOME", str(Path("data/cache/embeddings").resolve())
    )
    os.environ.setdefault("HF_HOME", str(Path("data/cache/huggingface").resolve()))
    retrieval = RetrievalService(
        os.getenv("DATABASE_URL", "sqlite:///data/runtime/semantic.sqlite"), "sentence_transformers"
    )
    ingestion = {"sources": retrieval.ingest_snapshots(), "cards": retrieval.ingest_cards()}
    query = "What evidence distinguishes a working hardware prototype from a fulfilled customer delivery?"
    hits = retrieval.search(query, scope="shared_knowledge", sectors=["hardware"], top_k=3)
    output = Path("evidence/semantic_retrieval.json")
    output.parent.mkdir(exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "query": query,
                "backend": retrieval.info,
                "ingestion": ingestion,
                "chunks": hits,
                "limitation": "Real local embeddings; PostgreSQL is exercised only when DATABASE_URL points to PostgreSQL.",
            },
            indent=2,
        )
        + "\n"
    )
    print(
        json.dumps(
            {
                "backend": retrieval.info,
                "ingestion": ingestion,
                "hits": [{"source_id": h["source_id"], "score": h["score"]} for h in hits],
                "artifact": str(output),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

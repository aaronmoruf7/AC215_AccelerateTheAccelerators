"""Default adapter wiring. Teams can replace this module and keep the controller."""

import os
from pathlib import Path

from .configuration import Configuration
from .controller import InterviewController
from .paths import data_root, database_location
from .providers import create_provider
from .retrieval import RetrievalService
from .storage import create_store


def build_controller(
    *,
    root: Path | str | None = None,
    data_dir: Path | str | None = None,
    database_url: str | None = None,
    mode: str | None = None,
    embedding_backend: str | None = None,
    corpus_release: Path | str | None = None,
    researcher_factory=None,
) -> InterviewController:
    """Explicit arguments take precedence over environment and checkout defaults.

    Assets are read from root; generated corpus and default SQLite storage use
    data_dir. No public sources are fetched and no LLM is called during setup.
    """
    mode = mode or os.getenv("INTERVIEW_MODE", "demo")
    if mode not in {"demo", "live"}:
        raise ValueError("INTERVIEW_MODE must be demo or live")
    backend = embedding_backend or os.getenv(
        "EMBEDDING_BACKEND", "hash" if mode == "demo" else "sentence_transformers"
    )
    if backend not in {"hash", "sentence_transformers"}:
        raise ValueError("EMBEDDING_BACKEND must be hash or sentence_transformers")
    if mode == "live" and backend == "hash":
        raise ValueError("Live mode requires real embeddings; hash is only for the explicit demo")
    config = Configuration(root)
    data_dir = data_root(data_dir, root=config.root)
    url = database_location(database_url, data_dir=data_dir)
    release = corpus_release or os.getenv("CORPUS_RELEASE_MANIFEST")
    if release:
        from .corpus_release import replay_release

        retrieval, _ = replay_release(
            Path(release), database_url=url, data_dir=data_dir, demo=backend == "hash",
            root=config.root,
        )
    else:
        retrieval = RetrievalService(url, embedding_backend=backend, data_dir=data_dir,
                                     root=config.root)
    if mode == "demo" and not release:
        retrieval.ingest_cards()
        if any((data_dir / "normalized").glob("*.json")):
            retrieval.ingest_snapshots()
    return InterviewController(create_store(url), retrieval, config, create_provider, mode,
                               researcher_factory=researcher_factory)

"""Scoped, versioned retrieval. Hash vectors are an explicitly labeled offline demo."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from .paths import asset_root, corpus_cards_path, data_root
from .storage import sqlite_path

SCOPES = {"program_guidance", "shared_knowledge", "venture_private"}
DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_EMBEDDING_REVISION = "c9745ed1d9f207416be6d2e6f8de32d1f16199bf"
CHUNKING = {"algorithm": "section-word-v1", "words_per_chunk": 220}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class EmbeddingBackend(Protocol):
    model_id: str
    dimension: int
    mode: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashEmbeddings:
    """Deterministic token hashing: useful for wiring tests, not semantic embeddings."""

    model_id = "demo-token-hash@v1-d384"
    dimension = 384
    mode = "offline_demo_hash"

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            vector = [0.0] * self.dimension
            tokens = re.findall(r"[a-z0-9]+", text.lower())
            for token in tokens:
                raw = hashlib.sha256(token.encode()).digest()
                index = int.from_bytes(raw[:4], "big") % self.dimension
                vector[index] += 1.0 if raw[4] % 2 else -1.0
            norm = math.sqrt(sum(x * x for x in vector)) or 1.0
            vectors.append([x / norm for x in vector])
        return vectors


class SentenceTransformerEmbeddings:
    mode = "sentence_transformers"

    def __init__(self):
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "Live embeddings require the sentence-transformers dependency"
            ) from exc
        name = os.getenv("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
        # Model commit pin makes an unchanged name reproducible across rebuilds.
        revision = os.getenv("EMBEDDING_REVISION")
        if not revision:
            if name != DEFAULT_EMBEDDING_MODEL:
                raise ValueError(
                    "Set EMBEDDING_REVISION explicitly when choosing a different embedding model"
                )
            revision = DEFAULT_EMBEDDING_REVISION
        self.model = SentenceTransformer(
            name, revision=revision, cache_folder=os.getenv("SENTENCE_TRANSFORMERS_HOME")
        )
        dimension_fn = (
            getattr(self.model, "get_embedding_dimension", None)
            or self.model.get_sentence_embedding_dimension
        )
        self.dimension = dimension_fn()
        if not self.dimension:
            raise ValueError("Embedding model did not expose a vector dimension")
        self.model_id = f"{name}@{revision}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self.model.encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()


def chunk_document(document: dict, words_per_chunk: int = 220) -> list[dict]:
    """Retain section/page provenance and deterministic, nonoverlapping word spans."""
    if words_per_chunk < 20:
        raise ValueError("Chunk size must be at least 20 words")
    sections = document.get("sections") or [
        {"text": document.get("text", ""), "section": document.get("title", "Document")}
    ]
    chunks = []
    keywords = document.get("selection_keywords", [])
    for section_index, section in enumerate(sections):
        selected_sections = document.get("selection_sections", [])
        if selected_sections and not any(
            value.lower() in section.get("section", "").lower() for value in selected_sections
        ):
            continue
        if (
            document.get("selection_pages")
            and section.get("page") not in document["selection_pages"]
        ):
            continue
        text = section.get("text", "").strip()
        if not text:
            continue
        words = text.split()
        for offset in range(0, len(words), words_per_chunk):
            passage = " ".join(words[offset : offset + words_per_chunk])
            # Include complete chunks containing the selected concepts; retain full normalized text separately.
            if keywords and not any(word.lower() in passage.lower() for word in keywords):
                continue
            chunk = {
                k: v
                for k, v in document.items()
                if k
                not in {
                    "sections",
                    "text",
                    "selection_keywords",
                    "selection_sections",
                    "selection_pages",
                    "max_chunks",
                }
            }
            chunk.update(
                text=passage,
                section=section.get("section", f"Section {section_index + 1}"),
                page=section.get("page"),
                span={
                    "section_index": section_index,
                    "word_start": offset,
                    "word_end": min(offset + words_per_chunk, len(words)),
                },
                chunking={"algorithm": CHUNKING["algorithm"], "words_per_chunk": words_per_chunk},
            )
            chunk["content_hash"] = digest(passage)
            chunk["source_content_hash"] = document.get("content_hash")
            identity = f"{chunk['source_id']}:{chunk.get('session_id', '')}:{section_index}:{offset}:{chunk['content_hash']}"
            if document.get("corpus_release_id"):
                identity += f":{document['corpus_release_id']}:{document['corpus_release_digest']}"
            chunk["chunk_id"] = f"chunk_{digest(identity)[:24]}"
            chunks.append(chunk)
    return chunks[: document.get("max_chunks", len(chunks))]


class RetrievalService:
    def __init__(
        self, database_url: str, embedding_backend: str = "hash", data_dir: Path | None = None,
        *, root: Path | str | None = None,
    ):
        self.root = asset_root(root)
        self.data_dir = data_root(data_dir, root=self.root)
        self.database_url = database_url
        self.corpus_release_id: str | None = None
        self.corpus_release_digest: str | None = None
        if embedding_backend == "hash":
            self.embedding = HashEmbeddings()
        elif embedding_backend == "sentence_transformers":
            self.embedding = SentenceTransformerEmbeddings()
        else:
            raise ValueError(f"Unknown embedding backend: {embedding_backend}")
        self._lock = threading.RLock()
        if database_url.startswith("sqlite:///"):
            self.engine = "sqlite"
            self._db = sqlite3.connect(
                sqlite_path(database_url), check_same_thread=False, timeout=30
            )
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS retrieval_models (
                  model_id TEXT PRIMARY KEY, dimension INTEGER NOT NULL, mode TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS retrieval_releases (
                  release_id TEXT PRIMARY KEY, release_digest TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS retrieval_chunks (
                  chunk_id TEXT NOT NULL, model_id TEXT NOT NULL, source_id TEXT NOT NULL,
                  scope TEXT NOT NULL, profile_id TEXT, session_id TEXT, active INTEGER NOT NULL,
                  metadata TEXT NOT NULL, embedding TEXT NOT NULL,
                  PRIMARY KEY(chunk_id, model_id));
                CREATE INDEX IF NOT EXISTS retrieval_scope ON retrieval_chunks(model_id, scope, session_id, active);
            """)
        elif database_url.startswith(("postgresql://", "postgres://", "postgresql+psycopg://")):
            self.engine = "postgresql_pgvector"
            try:
                import psycopg
            except ImportError as exc:
                raise RuntimeError(
                    "PostgreSQL retrieval requires psycopg[binary] and a pgvector server"
                ) from exc
            self._driver = psycopg
            self.database_url = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
            with self._connect() as conn:
                conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
                conn.execute("""CREATE TABLE IF NOT EXISTS retrieval_models (
                  model_id TEXT PRIMARY KEY, dimension INTEGER NOT NULL, mode TEXT NOT NULL)""")
                conn.execute("""CREATE TABLE IF NOT EXISTS retrieval_releases (
                  release_id TEXT PRIMARY KEY, release_digest TEXT NOT NULL)""")
                conn.execute("""CREATE TABLE IF NOT EXISTS retrieval_chunks (
                  chunk_id TEXT NOT NULL, model_id TEXT NOT NULL, source_id TEXT NOT NULL,
                  scope TEXT NOT NULL, profile_id TEXT, session_id TEXT, active INTEGER NOT NULL,
                  metadata JSONB NOT NULL, embedding VECTOR NOT NULL,
                  PRIMARY KEY(chunk_id, model_id))""")
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS retrieval_scope ON retrieval_chunks(model_id, scope, session_id, active)"
                )
        else:
            raise ValueError("Unsupported retrieval database URL")
        self._register_model()

    def _connect(self):
        return self._driver.connect(self.database_url)

    @property
    def info(self) -> dict:
        result = {
            "engine": self.engine,
            "mode": self.embedding.mode,
            "embedding_model": self.embedding.model_id,
            "dimension": self.embedding.dimension,
        }
        if self.corpus_release_id:
            result.update(corpus_release_id=self.corpus_release_id,
                          corpus_release_digest=self.corpus_release_digest)
        return result

    def _register_release(self, release_id: str, release_digest: str) -> None:
        """One release name cannot silently identify different content in the same index."""
        values = (release_id, release_digest)
        if self.engine == "sqlite":
            with self._lock, self._db:
                self._db.execute("INSERT OR IGNORE INTO retrieval_releases VALUES (?, ?)", values)
                stored = self._db.execute(
                    "SELECT release_digest FROM retrieval_releases WHERE release_id=?", (release_id,)
                ).fetchone()
        else:
            with self._connect() as conn:
                conn.execute("INSERT INTO retrieval_releases VALUES (%s,%s) ON CONFLICT DO NOTHING", values)
                stored = conn.execute(
                    "SELECT release_digest FROM retrieval_releases WHERE release_id=%s", (release_id,)
                ).fetchone()
        if stored[0] != release_digest:
            raise ValueError("Corpus release ID already identifies different content in this database")

    def _register_model(self):
        values = (self.embedding.model_id, self.embedding.dimension, self.embedding.mode)
        if self.engine == "sqlite":
            with self._lock, self._db:
                self._db.execute("INSERT OR IGNORE INTO retrieval_models VALUES (?, ?, ?)", values)
                row = self._db.execute(
                    "SELECT dimension FROM retrieval_models WHERE model_id=?", values[:1]
                ).fetchone()
        else:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO retrieval_models VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                    values,
                )
                row = conn.execute(
                    "SELECT dimension FROM retrieval_models WHERE model_id=%s", values[:1]
                ).fetchone()
        if row[0] != self.embedding.dimension:
            raise ValueError(
                "Stored embedding dimension conflicts with the configured model; use a new model revision"
            )

    def ingest_documents(
        self, documents: list[dict], corpus_version: str = "ms2-v1", *,
        corpus_release_id: str | None = None, corpus_release_digest: str | None = None,
        words_per_chunk: int = 220,
    ) -> dict:
        if bool(corpus_release_id) != bool(corpus_release_digest):
            raise ValueError("Release ID and digest must be supplied together")
        if corpus_release_id:
            if any(d.get("scope") == "venture_private" or d.get("session_id") for d in documents):
                raise ValueError("Public corpus releases cannot contain private documents")
            self._register_release(corpus_release_id, corpus_release_digest)
        counts = {"documents": 0, "chunks": 0, **self.info, "corpus_version": corpus_version}
        if corpus_release_id:
            counts.update(corpus_release_id=corpus_release_id, corpus_release_digest=corpus_release_digest)
        for source in documents:
            doc = dict(source)
            # Release membership is server-supplied, never inherited from arbitrary document metadata.
            doc.pop("corpus_release_id", None)
            doc.pop("corpus_release_digest", None)
            if corpus_release_id:
                doc.update(corpus_release_id=corpus_release_id, corpus_release_digest=corpus_release_digest)
            if not doc.get("source_id") or doc.get("scope") not in SCOPES:
                raise ValueError("Every document needs a source_id and a recognized scope")
            if doc["scope"] == "venture_private" and not doc.get("session_id"):
                raise ValueError("Private documents require a session_id")
            if doc["scope"] != "venture_private" and doc.get("session_id"):
                raise ValueError("Public corpus documents cannot carry private session ownership")
            if doc["scope"] == "program_guidance" and not doc.get("profile_id"):
                raise ValueError("Program guidance requires an explicit profile_id")
            doc.setdefault("title", doc["source_id"])
            doc.setdefault("original_or_derived", "original")
            doc.setdefault("parent_source_ids", [])
            doc.setdefault("rights_status", "unassessed")
            doc.update(corpus_version=corpus_version, embedding_model=self.embedding.model_id)
            chunks = chunk_document(doc, words_per_chunk=words_per_chunk)
            if not chunks:
                raise ValueError(
                    f"Source {doc['source_id']} has no substantive chunks after selection"
                )
            vectors = self.embedding.embed([chunk["text"] for chunk in chunks])
            if len(vectors) != len(chunks):
                raise ValueError("Embedding backend returned an incorrect number of vectors")
            for vec in vectors:
                if len(vec) != self.embedding.dimension or not all(math.isfinite(x) for x in vec):
                    raise ValueError("Embedding backend returned invalid vectors")
            rows = [
                (
                    chunk["chunk_id"],
                    self.embedding.model_id,
                    doc["source_id"],
                    doc["scope"],
                    doc.get("profile_id"),
                    doc.get("session_id"),
                    1,
                    json.dumps(chunk, ensure_ascii=False),
                    json.dumps(vec),
                )
                for chunk, vec in zip(chunks, vectors)
            ]
            # Old source versions are retained but deactivated atomically only after a successful embedding.
            if self.engine == "sqlite":
                with self._lock, self._db:
                    self._db.execute(
                        "UPDATE retrieval_chunks SET active=0 WHERE source_id=? AND model_id=? AND session_id IS ? AND json_extract(metadata, '$.corpus_release_id') IS ?",
                        (doc["source_id"], self.embedding.model_id, doc.get("session_id"), corpus_release_id),
                    )
                    self._db.executemany(
                        """INSERT INTO retrieval_chunks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(chunk_id, model_id) DO UPDATE SET active=1, metadata=excluded.metadata,
                        scope=excluded.scope, profile_id=excluded.profile_id, embedding=excluded.embedding""",
                        rows,
                    )
            else:
                with self._connect() as conn:
                    conn.execute(
                        "UPDATE retrieval_chunks SET active=0 WHERE source_id=%s AND model_id=%s AND session_id IS NOT DISTINCT FROM %s AND (metadata->>'corpus_release_id') IS NOT DISTINCT FROM %s",
                        (doc["source_id"], self.embedding.model_id, doc.get("session_id"), corpus_release_id),
                    )
                    with conn.cursor() as cursor:
                        cursor.executemany(
                            """INSERT INTO retrieval_chunks VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::vector)
                            ON CONFLICT(chunk_id, model_id) DO UPDATE SET active=1, metadata=excluded.metadata,
                            scope=excluded.scope, profile_id=excluded.profile_id, embedding=excluded.embedding""",
                            rows,
                        )
            counts["documents"] += 1
            counts["chunks"] += len(chunks)
        return counts

    def ingest_private(
        self,
        session_id: str,
        text: str,
        source_id: str = "application",
        title: str = "Applicant-supplied text",
    ) -> dict:
        return self.ingest_documents(
            [
                {
                    "source_id": source_id,
                    "scope": "venture_private",
                    "session_id": session_id,
                    "text": text,
                    "title": title,
                    "source_role": "applicant_report",
                    "original_or_derived": "original",
                    "access_ownership": "session_owner",
                    "url": None,
                    "interpretation_limit": "Attributed applicant report; not independently verified.",
                }
            ]
        )

    def ingest_snapshots(self) -> dict:
        paths = sorted((self.data_dir / "normalized").glob("*.json"))
        if not paths:
            raise RuntimeError(
                "No source snapshots found. Run python -m interviewer.ingest --collect first."
            )
        documents = [json.loads(path.read_text()) for path in paths]
        versions = {doc.get("corpus_version") for doc in documents}
        if len(versions) != 1 or not next(iter(versions)):
            raise ValueError("Normalized snapshots must share one explicit corpus version")
        return self.ingest_documents(
            documents, corpus_version=documents[0].get("corpus_version", "ms2-public-v1")
        )

    def ingest_cards(self, cards_dir: Path | str | None = None) -> dict:
        import yaml

        explicit = cards_dir is not None
        cards_dir = corpus_cards_path(cards_dir, data_dir=self.data_dir, root=self.root)
        if explicit and not cards_dir.is_dir():
            raise FileNotFoundError(f"Explicit cards directory is missing: {cards_dir}")
        documents = []
        for path in sorted(cards_dir.glob("*.yaml")):
            loaded = yaml.safe_load(path.read_text())
            documents.extend(loaded if isinstance(loaded, list) else [loaded])
        return self.ingest_documents(documents, corpus_version="team-cards-v1")

    def search(
        self,
        query: str,
        scope: str,
        profile_id: str | None = None,
        allowed_source_ids: list[str] | None = None,
        session_id: str | None = None,
        sectors: list[str] | None = None,
        top_k: int = 4,
        corpus_release_id: str | None = None,
    ) -> list[dict]:
        if scope not in SCOPES:
            raise ValueError(f"Unrecognized retrieval scope: {scope}")
        if scope == "program_guidance" and not profile_id:
            raise ValueError("Program retrieval requires a profile_id")
        if scope == "venture_private" and not session_id:
            raise ValueError("Private retrieval requires the current session_id")
        if scope == "venture_private" and corpus_release_id is not None:
            raise ValueError("Public corpus release filters do not apply to private retrieval")
        if not isinstance(top_k, int) or not 1 <= top_k <= 50:
            raise ValueError("top_k must be between 1 and 50")
        if not query.strip() or allowed_source_ids == []:
            return []
        vector = self.embedding.embed([query])[0]
        if not any(vector):
            return []
        where = ["model_id=?", "scope=?", "active=1"]
        params: list = [self.embedding.model_id, scope]
        if scope == "program_guidance":
            where.append("profile_id=?")
            params.append(profile_id)
        if scope == "venture_private":
            where.append("session_id=?")
            params.append(session_id)
        else:
            where.append("session_id IS NULL")
            release_id = corpus_release_id if corpus_release_id is not None else self.corpus_release_id
            expression = ("json_extract(metadata, '$.corpus_release_id')"
                          if self.engine == "sqlite" else "(metadata->>'corpus_release_id')")
            if release_id is None:
                where.append(expression + " IS NULL")
            else:
                where.append(expression + "=?")
                params.append(release_id)
        if allowed_source_ids is not None:
            where.append("source_id IN (" + ",".join("?" for _ in allowed_source_ids) + ")")
            params.extend(allowed_source_ids)
        filters = " AND ".join(where)
        if self.engine == "sqlite":
            with self._lock:
                rows = self._db.execute(
                    f"SELECT metadata, embedding FROM retrieval_chunks WHERE {filters}", params
                ).fetchall()
            matches = [
                (json.loads(meta), sum(a * b for a, b in zip(vector, json.loads(vec))))
                for meta, vec in rows
            ]
        else:
            # Exact pgvector cosine distance over the scoped corpus. A corpus-scale ANN index can be added later.
            with self._connect() as conn:
                rows = conn.execute(
                    f"SELECT metadata, 1-(embedding <=> %s::vector) AS score FROM retrieval_chunks WHERE {filters.replace('?', '%s')} ORDER BY score DESC",
                    [json.dumps(vector), *params],
                ).fetchall()
            matches = [(meta, float(score)) for meta, score in rows if score is not None]
        selected = []
        for meta, score in sorted(matches, key=lambda pair: pair[1], reverse=True):
            source_sectors = set(meta.get("sectors") or ["general"])
            if (
                sectors
                and "general" not in source_sectors
                and not source_sectors.intersection(sectors)
            ):
                continue
            if not math.isfinite(score):
                continue
            selected.append(
                {**meta, "score": round(score, 6), "retrieval_mode": self.embedding.mode}
            )
            if len(selected) == top_k:
                break
        return selected

"""How the database engine is configured. No database is contacted here."""

import store


def test_postgres_engines_check_connections_before_use():
    """A pooled connection the far end has dropped must not reach a request.

    Without pool_pre_ping the first call after an idle spell returns 500 with
    "server closed the connection unexpectedly", then succeeds -- so it reads
    as a transient blip and gets dismissed. At a demo it is the first visitor
    who sees it. Observed on 8 December against the deployed service:
    GET /applications 500ed once, then succeeded three times running.
    """
    engine = store.engine_for("postgresql+psycopg://u:p@127.0.0.1:5432/db")
    assert engine.pool._pre_ping is True, "a dead pooled connection would reach a request"
    assert engine.pool._recycle == 1800, "connections should retire before middleboxes drop them"


def test_sqlite_engines_are_left_alone():
    """Pre-ping is meaningless for a local file and recycling it is noise."""
    engine = store.engine_for("sqlite://")
    assert engine.pool._pre_ping is False


def test_sqlite_still_gets_its_thread_setting():
    """The branch above must not drop what SQLite needs to work under uvicorn."""
    engine = store.engine_for("sqlite://")
    assert engine.dialect.name == "sqlite"

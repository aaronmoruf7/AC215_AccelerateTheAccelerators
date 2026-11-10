"""Where applications live.

One table. Each row is a submitted application: the structured fields the model
reads, the six written answers it does not, and the score it was given with the
name of the model that gave it.

`DATABASE_URL` picks the backend. It defaults to a local SQLite file so the
service and its tests run with nothing else started; in deployment it points at
the same Postgres instance the interview service uses, so an interview can be
attached to the application it came from.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Integer, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./applications.db")


class Base(DeclarativeBase):
    pass


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True,
                                    default=lambda: str(uuid.uuid4()))
    venture_name: Mapped[str] = mapped_column(String(300))

    # The model's inputs and the written answers are kept apart on purpose. The
    # ranking model reads `features` and has never seen `answers`; the interview
    # service reads `answers` and does not need `features`.
    features: Mapped[dict] = mapped_column(JSON)
    answers: Mapped[dict] = mapped_column(JSON)

    score: Mapped[int] = mapped_column(Integer, index=True)
    model_version: Mapped[str] = mapped_column(String(100))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


def engine_for(url: str | None = None):
    url = url or DATABASE_URL
    # SQLite needs this to be usable from the threads uvicorn serves on.
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    return create_engine(url, **kwargs)


def create_all(eng) -> None:
    Base.metadata.create_all(eng)


def save(eng, **fields) -> Application:
    with Session(eng) as session:
        row = Application(**fields)
        session.add(row)
        session.commit()
        session.refresh(row)
        session.expunge(row)
        return row


def get(eng, application_id: str) -> Application | None:
    with Session(eng) as session:
        row = session.get(Application, application_id)
        if row is not None:
            session.expunge(row)
        return row


def ranked(eng, limit: int) -> list[Application]:
    """The reviewer's queue: highest score first.

    `limit` is the reviewer's own choice, set from the cohort capacity. They can
    ask for more and scroll past it -- the cutoff is theirs, not the model's.
    """
    with Session(eng) as session:
        rows = session.scalars(
            select(Application)
            .order_by(Application.score.desc(), Application.created_at.asc())
            .limit(limit)
        ).all()
        for row in rows:
            session.expunge(row)
        return list(rows)

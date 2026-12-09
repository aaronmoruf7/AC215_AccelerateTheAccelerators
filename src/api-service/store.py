"""Where applications live.

The applications table stores each submitted application: the structured fields the model
reads, the six written answers it does not, and the score it was given with the
name of the model that gave it. A separate application_interviews table stores
the durable link and immutable reservation request for the interview service.

`DATABASE_URL` picks the backend. It defaults to a local SQLite file so the
service and its tests run with nothing else started; in deployment it points at
the same Postgres instance the interview service uses, so an interview can be
attached to the application it came from.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, create_engine, select, update
from sqlalchemy.exc import IntegrityError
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
    # service reads exact `answers` and an explicitly allowlisted projection of
    # founder-reported sector/team fields, never scores or the full feature set.
    features: Mapped[dict] = mapped_column(JSON)
    answers: Mapped[dict] = mapped_column(JSON)

    score: Mapped[int] = mapped_column(Integer, index=True)
    model_version: Mapped[str] = mapped_column(String(100))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )


class InterviewLink(Base):
    """A committed local identity exists before any upstream HTTP request.

    The application uniqueness constraint is the cross-worker race guard. The
    immutable payload and reservation key also survive a lost upstream response.
    """

    __tablename__ = "application_interviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True,
                                    default=lambda: str(uuid.uuid4()))
    application_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("applications.id"), unique=True, nullable=False,
    )
    profile_id: Mapped[str] = mapped_column(String(100))
    reservation_key: Mapped[str] = mapped_column(String(200), unique=True)
    reservation_payload: Mapped[dict] = mapped_column(JSON)
    session_id: Mapped[str | None] = mapped_column(String(200), unique=True, nullable=True)
    reservation_error: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
    )


class InterviewLinkConflict(ValueError):
    pass


def interview_link(eng, interview_id: str) -> InterviewLink | None:
    with Session(eng) as session:
        row = session.get(InterviewLink, interview_id)
        if row is not None:
            session.expunge(row)
        return row


def interview_for_application(eng, application_id: str) -> InterviewLink | None:
    with Session(eng) as session:
        row = session.scalar(select(InterviewLink).where(InterviewLink.application_id == application_id))
        if row is not None:
            session.expunge(row)
        return row


def reserve_interview_link(eng, application_id: str, profile_id: str, payload: dict) -> tuple[InterviewLink, bool]:
    """Insert once, or return the winning concurrent insert without changing it."""
    with Session(eng) as session:
        row = session.scalar(select(InterviewLink).where(InterviewLink.application_id == application_id))
        created = False
        if row is None:
            row = InterviewLink(application_id=application_id, profile_id=profile_id,
                                reservation_key=f"application:{application_id}",
                                reservation_payload=payload)
            session.add(row)
            try:
                session.commit()
                created = True
            except IntegrityError:
                session.rollback()
                row = session.scalar(select(InterviewLink).where(InterviewLink.application_id == application_id))
                if row is None:
                    raise
        if row.profile_id != profile_id:
            raise InterviewLinkConflict("This application already has an interview with a different profile.")
        session.refresh(row)
        session.expunge(row)
        return row, created


def bind_interview_session(eng, interview_id: str, session_id: str) -> InterviewLink:
    with Session(eng) as session:
        # Conditional update prevents a late competing response from replacing
        # an already-bound identity, including on SQLite without row locks.
        try:
            session.execute(update(InterviewLink).where(
                InterviewLink.id == interview_id, InterviewLink.session_id.is_(None),
            ).values(session_id=session_id, reservation_error=None))
            session.commit()
        except IntegrityError:
            session.rollback()
            raise InterviewLinkConflict("The upstream session is already mapped to another application.") from None
        row = session.get(InterviewLink, interview_id)
        if row is None or row.session_id != session_id:
            raise InterviewLinkConflict("The interview reservation returned a conflicting session identity.")
        session.expunge(row)
        return row


def record_reservation_error(eng, interview_id: str, error: dict) -> InterviewLink:
    with Session(eng) as session:
        # A late failed request must not hide another worker's successful bind.
        session.execute(update(InterviewLink).where(
            InterviewLink.id == interview_id, InterviewLink.session_id.is_(None),
        ).values(reservation_error=error))
        session.commit()
    return interview_link(eng, interview_id)


def engine_for(url: str | None = None):
    url = url or DATABASE_URL
    # SQLite needs this to be usable from the threads uvicorn serves on.
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    if not url.startswith("sqlite"):
        # Check the connection is alive before handing it out of the pool.
        #
        # Without this, the first request after an idle spell returns 500:
        #
        #   psycopg.OperationalError: consuming input failed: server closed
        #   the connection unexpectedly
        #
        # The pool keeps connections indefinitely, but the far end does not --
        # Postgres, the Cloud SQL proxy, and anything between them all drop
        # idle TCP connections. SQLAlchemy then hands out a dead one and the
        # failure surfaces as a server error to whoever happened to be first.
        # Observed on 8 December: GET /applications 500ed once, then succeeded
        # three times in a row. That is the shape of the bug -- it clears
        # itself, so it looks transient and is not.
        #
        # pool_pre_ping issues a cheap liveness check and transparently
        # replaces a dead connection. pool_recycle retires connections before
        # the usual middlebox idle timeouts, so most of the time the ping has
        # nothing to find.
        kwargs["pool_pre_ping"] = True
        kwargs["pool_recycle"] = 1800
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

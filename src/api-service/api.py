"""The application and ranking API.

Two stakeholders, and every endpoint here belongs to a step in
`docs/user-flows.md`:

    POST /applications          founder step 2 -- submits, and is scored at once
    GET  /applications          reviewer step 2 -- opens the queue, ranked
    GET  /applications/{id}     reviewer step 3 -- opens one to read it

Scoring happens inside the submit request on purpose. A HistGradientBoosting
prediction takes milliseconds, so there is nothing to hand to a background job;
by the time any reviewer looks, every application already has a number. Training
is the opposite -- hours of work that has to leave the request entirely.

What this service does not do: decide. It records the reviewer's decision and
ranks what is in front of them. The ranking tells a reviewer where to spend an
expensive interview; it does not pick a cohort.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from contextlib import asynccontextmanager

import store
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from interview_gateway import InterviewGateway
from interview_routes import create_interview_router
from reviewer_auth import create_reviewer_auth_router
from schema import ApplicationIn, ApplicationOut, QueueRow
from scoring import MODEL_VARIANT, Scorer

# One line per event, to stdout. On Cloud Run stdout is collected by Cloud
# Logging with no client library, which is the whole of our monitoring story --
# see docs/ms3-plan.md step 15.
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("api-service")

state: dict[str, object] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load the model and open the database once, at startup.

    If the model is missing the service still starts and still serves /health, so
    a deployment problem shows up as a readable error on one endpoint rather than
    a container that will not boot.
    """
    state["engine"] = store.engine_for()
    store.create_all(state["engine"])
    log.info("database ready url=%s", store.DATABASE_URL.split("@")[-1])
    try:
        state["scorer"] = Scorer.load()
    except Exception as exc:
        state["scorer"] = None
        state["scorer_error"] = str(exc)
        log.error("model not loaded: %s", exc)
    interview_gateway = InterviewGateway()
    state["interview_gateway"] = interview_gateway
    try:
        yield
    finally:
        interview_gateway.close()


app = FastAPI(
    title="Accelerate the Accelerators -- application API",
    description=(
        "Applications in, scores out. A score is a reading order for reviewers, "
        "not an admission decision."
    ),
    version="0.1.0",
    lifespan=lifespan,
)


def scorer() -> Scorer:
    got = state.get("scorer")
    if got is None:
        raise HTTPException(503, f"model unavailable: {state.get('scorer_error', 'not loaded')}")
    return got


def engine():
    return state["engine"]


app.include_router(create_interview_router(engine, lambda: state["interview_gateway"]))
app.include_router(create_reviewer_auth_router())


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """One log line per request: route, status, duration.

    No request body is logged. The six written answers are a founder's own words.
    """
    began = time.perf_counter()
    response = await call_next(request)
    log.info(
        "%s %s -> %d in %.1fms",
        request.method, request.url.path, response.status_code,
        (time.perf_counter() - began) * 1000,
    )
    return response


@app.get("/health", tags=["ops"])
def health() -> dict:
    """Is the service up, and is a model loaded?

    The first thing to check when something has stopped working.
    """
    got = state.get("scorer")
    return {
        "status": "ok",
        "model_loaded": got is not None,
        "model_variant": getattr(got, "variant", None) or MODEL_VARIANT,
        "n_features": len(got.feature_order) if got else None,
    }


@app.post("/applications", response_model=ApplicationOut, status_code=201, tags=["founder"])
def submit(application: ApplicationIn, sc: Scorer = Depends(scorer)) -> ApplicationOut:
    """A founder submits. Scored immediately, stored, and the record returned.

    This is the only endpoint in the system where the model is exposed.

    The founder never sees this score -- it is returned so the submitting client
    can confirm the application was received and recorded. What a founder learns
    is whether they are invited to an interview.
    """
    features = application.as_features()
    score = sc.score(features)

    row = store.save(
        engine(),
        venture_name=application.venture_name,
        features=features,
        answers=application.answers.model_dump(),
        score=score,
        model_version=sc.variant,
    )
    log.info("application stored id=%s score=%d", row.id, row.score)

    return ApplicationOut(
        id=row.id,
        venture_name=row.venture_name,
        score=row.score,
        model_version=row.model_version,
        created_at=row.created_at.isoformat(),
    )


@app.get("/applications", response_model=list[QueueRow], tags=["reviewer"])
def queue(
    limit: int = Query(
        default=20, ge=1, le=1000,
        description="How many to show. The reviewer sets this from the cohort "
                    "capacity, and can ask for more to look further down.",
    )
) -> list[QueueRow]:
    """The reviewer's queue: highest score first.

    The cutoff is the reviewer's, not the model's. Nothing here gates anything --
    the ranking says where to read first.
    """
    rows = store.ranked(engine(), limit)
    return [
        QueueRow(
            rank=i,
            id=row.id,
            venture_name=row.venture_name,
            score=row.score,
            created_at=row.created_at.isoformat(),
        )
        for i, row in enumerate(rows, start=1)
    ]


@app.get("/applications/{application_id}", tags=["reviewer"])
def read_one(application_id: str) -> dict:
    """One application in full: its score, and the six answers in the founder's words."""
    row = store.get(engine(), application_id)
    if row is None:
        raise HTTPException(404, "no such application")
    return {
        "id": row.id,
        "venture_name": row.venture_name,
        "score": row.score,
        "model_version": row.model_version,
        "created_at": row.created_at.isoformat(),
        "answers": row.answers,
        "features": row.features,
    }

"""Application-owned interview identity and explicit interview lifecycle routes."""

from __future__ import annotations

from typing import Literal

import store
from fastapi import APIRouter, HTTPException, Response
from interview_gateway import InterviewServiceError, application_text
from interview_context import application_context
from pydantic import BaseModel, ConfigDict, Field


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InterviewIn(RequestModel):
    application_id: str = Field(min_length=1, max_length=36)
    profile_id: str = Field(default="generic_accelerator_demo", min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")


class RevisionIn(RequestModel):
    expected_revision: int = Field(ge=0)


class AnswerIn(RevisionIn):
    client_message_id: str = Field(min_length=8, max_length=100)
    answer: str = Field(default="", max_length=20000)
    skip: bool = False


class InterviewOut(BaseModel):
    id: str
    application_id: str
    profile_id: str
    created_at: str
    reservation_status: Literal["pending", "reserved"]
    session_id: str | None
    session: dict | None = None
    reservation_error: dict | None = None
    ui_links: dict[str, str] | None = None


class ReportOut(BaseModel):
    id: str
    application_id: str
    session_id: str
    revision: int
    status: Literal["finished"]
    report: dict
    evaluations: dict


class ReviewerOut(BaseModel):
    id: str
    application_id: str
    session_id: str
    revision: int
    reviewer: dict


def view(link, session=None, ui_links=None):
    return InterviewOut(
        id=link.id, application_id=link.application_id, profile_id=link.profile_id,
        created_at=link.created_at.isoformat(), reservation_status="reserved" if link.session_id else "pending",
        session_id=link.session_id, session=session, reservation_error=link.reservation_error,
        ui_links=ui_links,
    )


def create_interview_router(engine, gateway):
    """Resolvers keep test transports and deployment lifecycle outside routes."""
    router = APIRouter(prefix="/interviews", tags=["interviews"])

    def linked_view(link, session=None):
        return view(link, session, gateway().ui_links(link.session_id))

    def link_for(interview_id):
        link = store.interview_link(engine(), interview_id)
        if link is None:
            raise HTTPException(404, "No such interview")
        return link

    def reserved_link(interview_id):
        link = link_for(interview_id)
        if not link.session_id:
            raise HTTPException(409, {"interview_id": link.id, "code": "reservation_pending",
                                      "message": "The interview link is saved but has no upstream session yet. Repeat POST /interviews with the same application and profile to retry reservation explicitly."})
        return link

    def translate(exc, interview_id):
        raise HTTPException(exc.status_code, {"interview_id": interview_id, **exc.public()}) from None

    @router.post("", response_model=InterviewOut, status_code=201)
    def create(body: InterviewIn, response: Response):
        application = store.get(engine(), body.application_id)
        if application is None:
            raise HTTPException(404, "No such application")
        existing = store.interview_for_application(engine(), application.id)
        if existing and existing.profile_id != body.profile_id:
            raise HTTPException(409, "This application already has an interview with a different profile.")
        if not existing and body.profile_id not in gateway().allowed_profiles:
            raise HTTPException(422, "Unsupported interview profile; no interview link was created.")
        try:
            payload = existing.reservation_payload if existing else {
                "profile_id": body.profile_id, "application": application_text(application.answers),
                **application_context(application), "clock_mode": "elapsed_target",
                "idempotency_key": f"application:{application.id}",
            }
            link, created = store.reserve_interview_link(engine(), application.id, body.profile_id, payload)
        except store.InterviewLinkConflict as exc:
            raise HTTPException(409, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        response.status_code = 201 if created else 200
        session = None
        if not link.session_id:
            try:
                session = gateway().reserve(link.reservation_payload)
                link = store.bind_interview_session(engine(), link.id, session["session_id"])
            except InterviewServiceError as exc:
                link = store.record_reservation_error(engine(), link.id, exc.public())
            except store.InterviewLinkConflict:
                raise HTTPException(409, {"interview_id": link.id, "code": "reservation_conflict",
                                          "message": "The existing interview mapping was preserved after a conflicting reservation response."}) from None
        return linked_view(link, session)

    @router.get("/{interview_id}", response_model=InterviewOut)
    def read(interview_id: str):
        link = link_for(interview_id)
        if not link.session_id:
            return linked_view(link)
        try:
            return linked_view(link, gateway().read(link.session_id))
        except InterviewServiceError as exc:
            translate(exc, link.id)

    def action(interview_id, name, body):
        link = reserved_link(interview_id)
        try:
            return linked_view(link, gateway().act(link.session_id, name, body.model_dump()))
        except InterviewServiceError as exc:
            translate(exc, link.id)

    @router.post("/{interview_id}/prepare", response_model=InterviewOut)
    def prepare(interview_id: str, body: RevisionIn):
        return action(interview_id, "prepare", body)

    @router.post("/{interview_id}/start", response_model=InterviewOut)
    def start(interview_id: str, body: RevisionIn):
        return action(interview_id, "start", body)

    @router.post("/{interview_id}/answers", response_model=InterviewOut)
    def answer(interview_id: str, body: AnswerIn):
        return action(interview_id, "answers", body)

    @router.post("/{interview_id}/retry", response_model=InterviewOut)
    def retry(interview_id: str, body: RevisionIn):
        return action(interview_id, "retry", body)

    @router.post("/{interview_id}/finish", response_model=InterviewOut)
    def finish(interview_id: str, body: RevisionIn):
        return action(interview_id, "finish", body)

    @router.get("/{interview_id}/report", response_model=ReportOut)
    def report(interview_id: str) -> dict:
        link = reserved_link(interview_id)
        try:
            value = gateway().report(link.session_id)
            return ReportOut(id=link.id, application_id=link.application_id,
                             session_id=link.session_id, revision=value["revision"], status="finished",
                             report=value["report"], evaluations=value["evaluations"])
        except InterviewServiceError as exc:
            translate(exc, link.id)

    @router.get("/{interview_id}/reviewer", response_model=ReviewerOut)
    def reviewer(interview_id: str):
        link = reserved_link(interview_id)
        try:
            value = gateway().reviewer(link.session_id)
            return ReviewerOut(id=link.id, application_id=link.application_id,
                               session_id=link.session_id, revision=value["revision"],
                               reviewer=value)
        except InterviewServiceError as exc:
            translate(exc, link.id)

    return router

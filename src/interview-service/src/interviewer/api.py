"""Optional HTTP/UI boundary; embed the router or inject a team-owned controller."""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .controller import InterviewController
from .models import AnswerRequest, CreateSession, ReserveSession, RevisionRequest
from .storage import StorageConflict


class QuestionMapRequest(BaseModel):
    application: str = Field(min_length=30, max_length=30000)
    team_context: str = Field(default="", max_length=10000)
    profile_name: str = Field(default="", max_length=200)


class InterviewRoute(APIRoute):
    """Translate domain failures locally without changing a host app's handlers."""

    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request):
            try:
                return await original(request)
            except StorageConflict as exc:
                return JSONResponse(status_code=409, content={"detail": str(exc)})
            except KeyError:
                return JSONResponse(status_code=404, content={"detail": "Session not found"})
            except ValueError as exc:
                return JSONResponse(status_code=422, content={"detail": str(exc)[:400]})

        return handler


def controller_health(controller: InterviewController) -> dict:
    retrieval = controller.retrieval
    data_dir = getattr(retrieval, "data_dir", None)
    url = getattr(retrieval, "database_url", "")
    provider = controller.config.runtime.get("provider", "openai")
    return {
        "status": "ok",
        "mode": controller.mode,
        "reasoning_provider": "scripted_demo" if controller.mode == "demo" else provider,
        "orchestration": "legacy" if controller.mode == "demo" else controller.config.runtime.get("orchestration", "legacy"),
        "storage": "postgresql" if url.startswith("postgres") else (
            "sqlite" if url.startswith("sqlite") else "injected"
        ),
        "retrieval": getattr(retrieval, "info", {}),
        "api_key_configured": bool(os.getenv("OPENAI_API_KEY")),
        "authentication": {
            "method": "none" if controller.mode == "demo" else (
                "application_default_credentials" if provider == "google_vertex" else "api_key"
            ),
            "credentials_verified": False,
            "google_project_configured": bool(controller.config.runtime.get("google_project_id")),
        },
        "decisions_experiment": "off",
        "source_snapshots_present": bool(
            data_dir and any((Path(data_dir) / "normalized").glob("*.json"))
        ),
    }


def create_router(controller: InterviewController | None = None) -> APIRouter:
    """Routes have no prefix; the host chooses it with include_router(prefix=...).

    With an injected controller the host owns its construction/lifecycle. Without
    one, resolve request.app.state.controller as set by create_app's lifespan.
    """
    router = APIRouter(route_class=InterviewRoute)

    def resolve(request: Request) -> InterviewController:
        return controller if controller is not None else request.app.state.controller

    def question_maps(request: Request):
        # This optional draft service has its own records and never changes an
        # interview's pinned runtime, accepted evidence, or review contract.
        from .paths import data_root
        from .question_map import QuestionMapService

        service = getattr(request.app.state, "question_map_service", None)
        if service is None:
            ctl = resolve(request)
            directory = getattr(ctl.retrieval, "data_dir", None) or data_root(root=ctl.config.root)
            service = QuestionMapService(ctl.config.runtime, Path(directory) / "runtime/question-maps")
            request.app.state.question_map_service = service
        return service

    @router.post("/question-maps", status_code=201)
    def create_question_map(body: QuestionMapRequest, request: Request):
        ctl = resolve(request)
        if ctl.mode != "live" or ctl.config.runtime.get("provider") != "google_vertex":
            return JSONResponse(status_code=409, content={"detail":
                "Question maps require live Vertex Gemini mode. No model request was made."})
        return question_maps(request).create(**body.model_dump())

    @router.get("/question-maps/{map_id}")
    def get_question_map(map_id: str, request: Request):
        try:
            return question_maps(request).get(map_id)
        except (KeyError, FileNotFoundError):
            return JSONResponse(status_code=404, content={"detail": "Question map not found"})

    @router.get("/health")
    def health(request: Request):
        ctl = resolve(request)
        return {**controller_health(ctl), "contrast_demo_available":
                ctl.mode == "demo" and bool(getattr(request.app.state, "demo_routes_enabled", False))}

    @router.get("/profiles")
    def profiles(request: Request):
        return list(resolve(request).config.profiles.values())

    @router.post("/sessions", status_code=201)
    def create(body: CreateSession, request: Request, defer_prepare: bool = False):
        return resolve(request).create(body, defer_prepare=defer_prepare)

    @router.post("/session-reservations", status_code=201)
    def reserve(body: ReserveSession, request: Request, response: Response):
        state, created = resolve(request).reserve(body)
        response.status_code = 201 if created else 200
        return state

    @router.get("/sessions/{session_id}")
    def get(session_id: str, request: Request):
        return resolve(request).get(session_id)

    @router.post("/sessions/{session_id}/prepare")
    def prepare(session_id: str, body: RevisionRequest, request: Request):
        return resolve(request).prepare(session_id, body.expected_revision)

    @router.get("/sessions/{session_id}/reviewer")
    def reviewer(session_id: str, request: Request):
        return resolve(request).reviewer(session_id)

    @router.get("/sessions/{session_id}/report")
    def report(session_id: str, request: Request):
        return resolve(request).get_report(session_id)

    @router.post("/sessions/{session_id}/start")
    def start(session_id: str, body: RevisionRequest, request: Request):
        return resolve(request).start(session_id, body.expected_revision)

    @router.post("/sessions/{session_id}/answers")
    def answer(session_id: str, body: AnswerRequest, request: Request):
        return resolve(request).answer(session_id, body)

    @router.post("/sessions/{session_id}/retry")
    def retry(session_id: str, body: RevisionRequest, request: Request):
        return resolve(request).retry(session_id, body.expected_revision)

    @router.post("/sessions/{session_id}/finish")
    def finish(session_id: str, body: RevisionRequest, request: Request):
        return resolve(request).finish(session_id, body.expected_revision)

    @router.get("/sessions/{session_id}/trace")
    def trace(session_id: str, request: Request):
        ctl = resolve(request)
        return {"session": ctl.get(session_id), "revisions": ctl.store.history(session_id)}

    @router.get("/sessions/{session_id}/evaluations")
    def evaluations(session_id: str, request: Request):
        return resolve(request).evaluations(session_id)

    @router.get("/sessions/{session_id}/graph")
    def graph(
        session_id: str, request: Request,
        revision: int | None = Query(default=None, ge=0), target_id: str | None = None,
    ):
        return resolve(request).graph(session_id, revision, target_id)

    @router.get("/sessions/{session_id}/evolution")
    def evolution(
        session_id: str, request: Request,
        revision: int | None = Query(default=None, ge=0),
        baseline_revision: int | None = Query(default=None, ge=0),
        target_id: str | None = None,
    ):
        return resolve(request).evolution(session_id, revision, baseline_revision, target_id)

    @router.get("/sessions/{session_id}/explanations")
    def explain(
        session_id: str,
        request: Request,
        kind: Literal["question", "answer", "target", "finish"] = "question",
        record_id: str | None = None,
    ):
        return resolve(request).explain(session_id, kind, record_id)

    return router


def create_app(
    controller: InterviewController | None = None,
    *,
    include_ui: bool | None = None,
    include_demo_routes: bool | None = None,
    **controller_options,
) -> FastAPI:
    """Build a standalone app. Remaining options are passed to build_controller.

    The default UI is enabled only when assets exist and INTERVIEWER_UI is not
    'off'. Explicit include_ui=True requires the assets. No files are created on
    import; adapter setup occurs at startup unless a controller was supplied.
    """
    if controller is not None and controller_options:
        raise ValueError("Pass a controller or controller options, not both")

    @asynccontextmanager
    async def lifespan(app):
        if controller is None:
            from .bootstrap import build_controller

            app.state.controller = build_controller(**controller_options)
        else:
            app.state.controller = controller
        yield

    app = FastAPI(
        title="Accelerator Interviewer",
        version="0.1.0",
        lifespan=lifespan,
        description="Local interview demo with evidence-linked review. No automated admissions decisions.",
    )
    app.include_router(create_router(), prefix="/api")

    @app.get("/health", include_in_schema=False)
    def health(request: Request):
        return controller_health(request.app.state.controller)

    static = Path(__file__).parent / "static"
    if include_ui is None:
        include_ui = (
            os.getenv("INTERVIEWER_UI", "on") != "off" and (static / "index.html").is_file()
        )
    if include_demo_routes is None:
        include_demo_routes = include_ui
    app.state.demo_routes_enabled = bool(include_demo_routes)
    if include_demo_routes:
        from .demo_api import create_demo_router

        app.include_router(create_demo_router(), prefix="/api")
    if include_ui:
        if not (static / "index.html").is_file():
            raise ValueError("UI assets are absent; use include_ui=False for an API-only app")
        app.mount("/static", StaticFiles(directory=static), name="static")

        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(static / "index.html")

        @app.get("/question-map", include_in_schema=False)
        def question_map_page():
            return FileResponse(static / "question-map.html")

    return app


def create_headless_app() -> FastAPI:
    """Uvicorn factory entry point: interviewer.api:create_headless_app --factory."""
    return create_app(include_ui=False)


app = create_app()

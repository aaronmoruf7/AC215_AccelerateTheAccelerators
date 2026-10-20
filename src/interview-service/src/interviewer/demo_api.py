"""Optional synthetic demonstrations, separate from the reusable interview API."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .controller import InterviewController


def create_demo_router(controller: InterviewController | None = None) -> APIRouter:
    # Imported here so teams can omit this whole module and still use core routes.
    from .api import InterviewRoute

    router = APIRouter(route_class=InterviewRoute, tags=["scripted-demonstrations"])

    @router.post("/demos/contrasting-answers", status_code=201)
    def contrasting_answers(request: Request):
        ctl = controller if controller is not None else request.app.state.controller
        if ctl.mode != "demo":
            return JSONResponse(status_code=403, content={
                "detail": "Contrasting-answer fixtures are available only in scripted demo mode. No live model was called."
            })
        from .contrast_demo import run_contrast_demo

        return run_contrast_demo(ctl)

    return router

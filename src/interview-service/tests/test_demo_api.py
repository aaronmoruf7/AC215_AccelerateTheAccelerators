from fastapi import FastAPI
from fastapi.testclient import TestClient

from interviewer.api import create_app, create_router
from interviewer.demo_api import create_demo_router


def test_demo_routes_are_separate_from_headless_and_embedded_core(controller):
    with TestClient(create_app(controller, include_ui=False)) as client:
        assert client.post("/api/demos/contrasting-answers").status_code == 404
        assert client.get("/api/health").json()["contrast_demo_available"] is False
    host = FastAPI()
    host.include_router(create_router(controller), prefix="/interviews")
    with TestClient(host) as client:
        assert client.post("/interviews/demos/contrasting-answers").status_code == 404


def test_explicit_demo_router_can_be_mounted_without_ui(controller):
    host = FastAPI()
    host.include_router(create_demo_router(controller), prefix="/fixtures")
    with TestClient(host) as client:
        response = client.post("/fixtures/demos/contrasting-answers")
        assert response.status_code == 201
        assert response.json()["passed"] is True
        for branch in response.json()["branches"]:
            assert controller.get(branch["session_id"])["mode"] == "demo"


def test_live_mode_rejects_fixture_route_before_any_provider_or_storage_call(controller, monkeypatch):
    controller.mode = "live"

    def unexpected(*args, **kwargs):
        raise AssertionError("Live guard must execute before generating or persisting fixtures")

    monkeypatch.setattr(controller.store, "create", unexpected)
    controller.provider_factory = unexpected
    with TestClient(create_app(controller, include_ui=False, include_demo_routes=True)) as client:
        response = client.post("/api/demos/contrasting-answers")
        assert response.status_code == 403
        assert client.get("/api/health").json()["contrast_demo_available"] is False

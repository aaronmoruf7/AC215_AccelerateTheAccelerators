"""Focused drafts are optional, credential-free to read, and separate from interviews."""

from fastapi.testclient import TestClient

from interviewer.api import create_app


class FakeMaps:
    def __init__(self):
        self.calls = []
        self.record = {"id": "qm_" + "a" * 32, "status": "ready", "result": {}}

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.record

    def get(self, map_id):
        if map_id != self.record["id"]:
            raise KeyError(map_id)
        return self.record


def test_draft_post_requires_explicit_live_vertex_mode(controller):
    app = create_app(controller, include_ui=False)
    service = app.state.question_map_service = FakeMaps()
    with TestClient(app) as client:
        response = client.post("/api/question-maps", json={"application": "A synthetic business proposal for reviewing."})
        assert response.status_code == 409
        assert not service.calls


def test_draft_routes_do_not_mutate_interviews_or_generate_on_get(controller):
    controller.mode = "live"
    controller.config.runtime["provider"] = "google_vertex"
    app = create_app(controller, include_ui=False)
    service = app.state.question_map_service = FakeMaps()
    with TestClient(app) as client:
        payload = {"application": "A synthetic business proposal for reviewing.", "team_context": "Two founders."}
        response = client.post("/api/question-maps", json=payload)
        assert response.status_code == 201
        assert service.calls == [{**payload, "profile_name": ""}]
        assert client.get("/api/question-maps/" + service.record["id"]).json() == service.record
        assert len(service.calls) == 1
        assert client.get("/api/question-maps/missing").status_code == 404
        assert client.get("/question-map").status_code == 404
        assert client.post("/api/question-maps", json={"application": "short"}).status_code == 422

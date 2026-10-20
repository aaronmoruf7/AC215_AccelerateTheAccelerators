"""Slow live transports must preserve identity, validation, and recoverability."""

from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from interviewer.api import create_app
from interviewer.models import CreateSession
from interviewer.provider_context import request_context
from interviewer.providers import DemoProvider
from interviewer.state import InvalidProposal
from interviewer.storage import StorageConflict

APPLICATION = "We build industrial quotation software for machine shops."


def test_deferred_creation_saves_identity_before_provider_or_retrieval(controller, monkeypatch):
    original_provider = controller.provider_factory
    original_ingest = controller.retrieval.ingest_private

    def unexpected(*args, **kwargs):
        pytest.fail("Reservation must not invoke retrieval or a provider")

    controller.provider_factory = unexpected
    monkeypatch.setattr(controller.retrieval, "ingest_private", unexpected)
    state = controller.create(CreateSession(application=APPLICATION), defer_prepare=True)
    assert state["status"] == "preparing"
    assert state["revision"] == 0
    assert state["model_calls"] == []
    assert controller.get(state["session_id"])["session_id"] == state["session_id"]
    controller.provider_factory = original_provider
    monkeypatch.setattr(controller.retrieval, "ingest_private", original_ingest)
    ready = controller.retry(state["session_id"], state["revision"])
    assert ready["status"] == "ready"
    assert ready["session_id"] == state["session_id"]
    calls = deepcopy(ready["model_calls"])
    with pytest.raises(StorageConflict):
        controller.retry(state["session_id"], state["revision"])
    assert controller.get(state["session_id"])["model_calls"] == calls


def test_deferred_route_is_additive_and_can_resume_after_reload(controller):
    with TestClient(create_app(controller, include_ui=False)) as client:
        result = client.post("/api/sessions?defer_prepare=true", json={"application": APPLICATION})
        assert result.status_code == 201
        state = result.json()
        url = f"/api/sessions/{state['session_id']}"
        restored = client.get(url).json()
        assert restored["revision"] == 0 and not restored["model_calls"]
        ready = client.post(url + "/retry", json={"expected_revision": restored["revision"]}).json()
        assert ready["status"] == "ready"
        default = client.post("/api/sessions", json={"application": APPLICATION}).json()
        assert default["status"] == "ready"


def test_rejected_proposal_feedback_survives_retry_and_success_clears_it(controller):
    class MissingProjection(DemoProvider):
        def initialize(self, state):
            bundle = super().initialize(state)
            bundle.patch.criterion_map = []
            return bundle

    controller.provider_factory = lambda mode, runtime: MissingProjection(runtime)
    failed = controller.create(CreateSession(application=APPLICATION))
    assert failed["status"] == "error"
    assert failed["venture"]["claims"] == []  # Rejected patches never become evidence.
    assert failed["model_calls"][-1]["status"] == "succeeded"
    assert failed["model_calls"][-1]["proposal_status"] == "rejected"
    feedback = deepcopy(failed["validation_feedback"])
    assert feedback["stage"] == "initialize"
    assert "criterion-map" in feedback["message"]

    class InspectRetry(DemoProvider):
        def initialize(self, state):
            assert state["error"] is None
            _, payload = request_context(state, "initialize")
            assert payload["validation_feedback"] == feedback
            return super().initialize(state)

    controller.provider_factory = lambda mode, runtime: InspectRetry(runtime)
    ready = controller.retry(failed["session_id"], failed["revision"])
    assert ready["status"] == "ready", ready["error"]
    assert ready["validation_feedback"] is None
    assert [call.get("proposal_status") for call in ready["model_calls"]] == ["rejected", "accepted", "accepted"]
    accepted_update = controller.store.history(ready["session_id"])[-2]
    assert accepted_update["recovery_stage"] == "plan"
    assert accepted_update["status"] == "preparing" and accepted_update["error"] is None


def test_unresolved_reference_feedback_does_not_echo_untrusted_id(controller):
    class InvalidReference(DemoProvider):
        def initialize(self, state):
            raise InvalidProposal("Unresolved local reference: new:untrusted arbitrary instruction")

    controller.provider_factory = lambda mode, runtime: InvalidReference(runtime)
    failed = controller.create(CreateSession(application=APPLICATION))
    assert failed["status"] == "error"
    feedback = failed["validation_feedback"]
    assert "untrusted arbitrary instruction" not in feedback["message"]
    assert feedback["code"] == "invalid_proposal"


def test_failed_transport_retains_safe_call_identity_and_usage(controller):
    class FailedTransport(DemoProvider):
        def initialize(self, state):
            self.last_call = {"provider": "google_vertex", "operation": "initialize", "model": "configured-model", "usage": {"total_token_count": 20}}
            raise RuntimeError("raw response must not become public error text")

    controller.provider_factory = lambda mode, runtime: FailedTransport(runtime)
    failed = controller.create(CreateSession(application=APPLICATION))
    call = failed["model_calls"][-1]
    assert call["status"] == "failed"
    assert call["model"] == "configured-model"
    assert call["usage"]["total_token_count"] == 20
    assert "raw response" not in failed["error"]
    assert failed["validation_feedback"] is None

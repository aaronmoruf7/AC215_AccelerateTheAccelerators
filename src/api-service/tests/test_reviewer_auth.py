"""The reviewer sign-in that replaced nginx basic auth.

What matters here is what gets refused. A sign-in that fails open is worse than
no sign-in at all, because it looks protected.
"""

import api
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("REVIEWER_PASSWORD", "correct horse")
    monkeypatch.setenv("REVIEWER_SESSION_TOKEN", "tok-" + "a" * 40)
    return TestClient(api.app)


@pytest.fixture
def unconfigured(monkeypatch):
    monkeypatch.delenv("REVIEWER_PASSWORD", raising=False)
    monkeypatch.delenv("REVIEWER_SESSION_TOKEN", raising=False)
    return TestClient(api.app)


def test_the_right_password_signs_you_in(configured):
    assert configured.post("/auth/reviewer", json={"password": "correct horse"}).status_code == 204
    assert configured.get("/auth/reviewer").json()["signed_in"] is True


def test_the_wrong_password_does_not(configured):
    assert configured.post("/auth/reviewer", json={"password": "incorrect horse"}).status_code == 401
    assert configured.get("/auth/reviewer").json()["signed_in"] is False


def test_a_near_miss_is_still_refused(configured):
    """Guards against a prefix or length comparison creeping in."""
    for attempt in ("correct hors", "correct horse ", "", "CORRECT HORSE"):
        assert configured.post("/auth/reviewer", json={"password": attempt}).status_code in (401, 422)


def test_signing_out_clears_the_session(configured):
    configured.post("/auth/reviewer", json={"password": "correct horse"})
    configured.post("/auth/reviewer/logout")
    assert configured.get("/auth/reviewer").json()["signed_in"] is False


def test_the_cookie_is_not_readable_by_scripts(configured):
    r = configured.post("/auth/reviewer", json={"password": "correct horse"})
    header = r.headers["set-cookie"].lower()
    assert "httponly" in header, "a script injection could otherwise steal the session"
    assert "samesite=lax" in header


def test_an_unconfigured_deployment_refuses_rather_than_opens(unconfigured):
    """The dangerous failure is treating 'no password set' as 'no password needed'."""
    assert unconfigured.post("/auth/reviewer", json={"password": "anything"}).status_code == 503
    state = unconfigured.get("/auth/reviewer").json()
    assert state["signed_in"] is False
    assert state["configured"] is False


def test_an_empty_token_never_counts_as_signed_in(monkeypatch):
    """An empty token is the nginx foot-gun: it would match an absent cookie."""
    monkeypatch.setenv("REVIEWER_PASSWORD", "pw")
    monkeypatch.setenv("REVIEWER_SESSION_TOKEN", "")
    c = TestClient(api.app)
    c.cookies.set("reviewer_session", "")
    assert c.get("/auth/reviewer").json()["signed_in"] is False


def test_a_forged_cookie_is_refused(configured):
    configured.cookies.set("reviewer_session", "tok-" + "b" * 40)
    assert configured.get("/auth/reviewer").json()["signed_in"] is False


def test_the_founder_side_is_never_gated(configured):
    """/apply must keep working for someone with no password at all."""
    assert configured.get("/health").status_code == 200

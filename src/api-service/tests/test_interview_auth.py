"""Credential-free checks for optional outbound IAM; no Google API requests."""

import api
import httpx
import pytest
from interview_auth import BoundedGoogleRequest, InterviewIdentity
from interview_gateway import InterviewGateway, InterviewServiceError

URL = "https://private-interview.example.run.app"
TOKEN = "syntheticheader.syntheticpayload.syntheticsignature"


def session():
    return {"session_id": "session_test", "revision": 0, "status": "preparing"}


def test_local_mode_does_not_acquire_credentials_or_send_authorization():
    def forbidden(audience):
        raise AssertionError("Local mode must not acquire credentials")

    seen = []
    def transport(request):
        seen.append(request)
        return httpx.Response(200, json=session())

    identity = InterviewIdentity("http://localhost:8002", mode="none", token_provider=forbidden)
    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        gateway = InterviewGateway("http://localhost:8002", client, identity=identity)
        assert gateway.read("session_test") == session()
    assert "authorization" not in seen[0].headers


def test_iam_uses_exact_audience_and_own_service_token_for_each_request():
    audiences, requests = [], []
    def tokens(audience):
        audiences.append(audience)
        return TOKEN
    def transport(request):
        requests.append(request)
        return httpx.Response(200, json=session())

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        for audience in [URL, "https://another-service.example.run.app"]:
            identity = InterviewIdentity(URL, mode="iam", audience=audience, token_provider=tokens)
            gateway = InterviewGateway(URL, client, identity=identity)
            gateway.read("session_test")
            gateway.act("session_test", "retry", {"expected_revision": 0})
    assert audiences == [URL, URL, "https://another-service.example.run.app", "https://another-service.example.run.app"]
    assert all(request.headers["Authorization"] == f"Bearer {TOKEN}" for request in requests)
    assert len(requests) == 4


@pytest.mark.parametrize("mode,audience,url", [
    ("typo", None, URL), ("iam", None, URL),
    ("iam", URL, "http://private-interview.example.run.app"),
    ("iam", "https://user:secret@example.run.app", URL),
    ("iam", URL + "/api", URL), ("iam", URL + "?key=secret", URL),
    ("none", URL, URL),
])
def test_invalid_auth_configuration_fails_before_any_credential_request(mode, audience, url):
    with pytest.raises(ValueError):
        InterviewIdentity(url, mode=mode, audience=audience,
                          token_provider=lambda _: pytest.fail("No credentials during configuration"))


@pytest.mark.parametrize("token", [None, "", "not-a-jwt", "header.payload.signature\r\nInjected: secret"])
def test_invalid_tokens_fail_closed_without_http_or_token_disclosure(token):
    identity = InterviewIdentity(URL, mode="iam", audience=URL, token_provider=lambda _: token)
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail("No unauthenticated fallback"))) as client:
        gateway = InterviewGateway(URL, client, identity=identity)
        with pytest.raises(InterviewServiceError) as caught:
            gateway.read("session_test")
    assert caught.value.status_code == 503
    assert caught.value.code == "interview_identity_unavailable"
    assert "Injected" not in str(caught.value.public())


def test_credential_failure_is_sanitized_and_does_not_call_upstream():
    def unavailable(_):
        raise RuntimeError("SECRET credential path and token details")
    identity = InterviewIdentity(URL, mode="iam", audience=URL, token_provider=unavailable)
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail("No HTTP on credential failure"))) as client:
        gateway = InterviewGateway(URL, client, identity=identity)
        with pytest.raises(InterviewServiceError) as caught:
            gateway.act("session_test", "answers", {"expected_revision": 0, "client_message_id": "answer-001", "answer": "exact"})
    assert caught.value.status_code == 503
    assert "SECRET" not in str(caught.value.public())


@pytest.mark.parametrize("status", [401, 403, 307])
def test_rejection_or_redirect_never_refreshes_repeats_or_forwards_token_elsewhere(status):
    calls, requests = [], []
    def token(audience):
        calls.append(audience)
        return TOKEN
    def transport(request):
        requests.append(request)
        return httpx.Response(status, headers={"Location": "https://unrelated.example/path"},
                              json={"detail": "SECRET upstream authentication detail"})
    identity = InterviewIdentity(URL, mode="iam", audience=URL, token_provider=token)
    with httpx.Client(transport=httpx.MockTransport(transport), follow_redirects=True) as client:
        gateway = InterviewGateway(URL, client, identity=identity)
        with pytest.raises(InterviewServiceError) as caught:
            gateway.act("session_test", "prepare", {"expected_revision": 0})
    assert len(calls) == len(requests) == 1
    assert requests[0].url.host == "private-interview.example.run.app"
    assert caught.value.status_code == 502
    assert "SECRET" not in str(caught.value.public())


def test_google_credential_transport_has_bounded_timeout():
    seen = []
    request = BoundedGoogleRequest(lambda *args, **kwargs: seen.append(kwargs))
    request("http://metadata.invalid")
    request("http://metadata.invalid", timeout=120)
    request("http://metadata.invalid", timeout=1)
    assert [row["timeout"] for row in seen] == [5, 5, 1]


def test_health_does_not_acquire_identity_or_contact_interview(client):
    identity = InterviewIdentity(URL, mode="iam", audience=URL,
                                  token_provider=lambda _: pytest.fail("Health must not mint an identity token"))
    with httpx.Client(transport=httpx.MockTransport(lambda _: pytest.fail("Health must not call upstream"))) as http:
        api.state["interview_gateway"] = InterviewGateway(URL, http, identity=identity)
        assert client.get("/health").status_code == 200

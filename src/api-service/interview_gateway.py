"""Bounded HTTP adapter; never retries mutations or exposes upstream error bodies."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

import httpx
from interview_auth import InterviewIdentity, InterviewIdentityError
from interview_ui_links import build_ui_links, validate_ui_base
from schema import FreeText


@dataclass
class InterviewServiceError(Exception):
    status_code: int
    code: str
    message: str

    def public(self) -> dict:
        return {"code": self.code, "message": self.message}


def application_text(answers: dict) -> str:
    """Label all six original answers without trimming, paraphrasing or scoring."""
    parts = []
    for name, field in FreeText.model_fields.items():
        value = answers.get(name)
        if not isinstance(value, str):
            raise ValueError("The saved application does not contain all six written answers.")
        parts.append(f"{name}\n{field.description}\nAnswer:\n{value}")
    text = "\n\n".join(parts)
    if len(text) > 30000:
        raise ValueError("The combined written answers exceed the interview's 30,000-character limit; the original application is unchanged.")
    return text


class InterviewGateway:
    def __init__(self, base_url: str | None = None, client: httpx.Client | None = None,
                 *, identity: InterviewIdentity | None = None):
        self.base_url = (base_url or os.getenv("INTERVIEW_SERVICE_URL", "http://localhost:8002")).rstrip("/")
        parsed = urlsplit(self.base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("INTERVIEW_SERVICE_URL must be an HTTP(S) base URL without credentials, query or fragment.")
        self.allowed_profiles = frozenset(value.strip() for value in os.getenv(
            "INTERVIEW_ALLOWED_PROFILE_IDS", "generic_accelerator_demo,yc_public_guidance",
        ).split(",") if value.strip())
        if not self.allowed_profiles or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value) for value in self.allowed_profiles):
            raise ValueError("INTERVIEW_ALLOWED_PROFILE_IDS must name at least one valid installed interview profile.")
        self.identity = identity or InterviewIdentity(self.base_url)
        self.ui_base_url = validate_ui_base(os.getenv("INTERVIEW_UI_BASE_URL"))
        if self.identity.mode == "iam" and parsed.scheme != "https":
            raise ValueError("IAM interview requests require HTTPS; no identity token will be sent over HTTP.")
        self.client = client or httpx.Client(follow_redirects=False, trust_env=False)
        self.owns_client = client is None
        self.mutation_timeout = httpx.Timeout(connect=5, read=300, write=15, pool=5)
        self.read_timeout = httpx.Timeout(connect=5, read=30, write=15, pool=5)

    def close(self):
        if self.owns_client:
            self.client.close()

    def ui_links(self, session_id: str | None) -> dict[str, str] | None:
        return build_ui_links(self.ui_base_url, session_id)

    def _request(self, method: str, path: str, payload: dict | None = None) -> dict:
        try:
            headers = self.identity.headers()
        except InterviewIdentityError:
            raise InterviewServiceError(503, "interview_identity_unavailable", "Service authentication for the interview service is unavailable. No upstream request or unauthenticated fallback was made.") from None
        try:
            response = self.client.request(
                method, self.base_url + path, json=payload,
                timeout=self.read_timeout if method == "GET" else self.mutation_timeout,
                follow_redirects=False, headers=headers,
            )
        except httpx.TimeoutException:
            raise InterviewServiceError(504, "interview_timeout", "The interview service did not respond in time. The saved step may still be running; read its state before taking another action.") from None
        except httpx.RequestError:
            raise InterviewServiceError(503, "interview_unavailable", "The interview service is unavailable. The application and interview link remain saved.") from None
        if response.status_code not in {200, 201}:
            status, code, message = {
                401: (502, "interview_identity_rejected", "The interview service rejected service authentication. Check the configured audience and invoker permissions; no automatic retry was made."),
                403: (502, "interview_identity_rejected", "The interview service rejected service authentication. Check the configured audience and invoker permissions; no automatic retry was made."),
                409: (409, "interview_conflict", "The interview state conflicts with this request. Read the saved interview before continuing; unfinished reports are not available."),
                422: (422, "interview_invalid_request", "The interview service rejected the request. Check its profile, input limits and required revision or message ID."),
            }.get(response.status_code, (502, "interview_upstream_error", "The interview service could not complete this request. No automatic retry or alternative provider was used."))
            raise InterviewServiceError(status, code, message)
        try:
            value = response.json()
        except ValueError:
            raise InterviewServiceError(502, "interview_invalid_response", "The interview service returned an invalid response.") from None
        if not isinstance(value, dict):
            raise InterviewServiceError(502, "interview_invalid_response", "The interview service returned an invalid response.")
        return value

    @staticmethod
    def _session(value: dict, expected_id: str | None = None) -> dict:
        sid = value.get("session_id")
        revision = value.get("revision")
        if (not isinstance(sid, str) or not 1 <= len(sid) <= 200
                or (expected_id is not None and sid != expected_id)
                or isinstance(revision, bool) or not isinstance(revision, int) or revision < 0
                or value.get("status") not in {"preparing", "ready", "active", "processing", "error", "finished"}):
            raise InterviewServiceError(502, "interview_invalid_response", "The interview service returned an invalid session identity or state.")
        return value

    def reserve(self, payload: dict) -> dict:
        value = self._session(self._request("POST", "/api/session-reservations", payload))
        fields = ("profile_id", "application", "team_context", "sector", "stage", "clock_mode")
        if any(value.get(key) != payload.get(key) for key in fields):
            raise InterviewServiceError(502, "interview_reservation_mismatch", "The interview service returned a reservation for different inputs. The local link remains pending; no conflicting session was linked.")
        return value

    def read(self, session_id: str) -> dict:
        return self._session(self._request("GET", f"/api/sessions/{quote(session_id, safe='')}"), session_id)

    def act(self, session_id: str, action: str, payload: dict) -> dict:
        if action not in {"prepare", "start", "answers", "retry", "finish"}:
            raise ValueError("Unknown interview action")
        return self._session(self._request("POST", f"/api/sessions/{quote(session_id, safe='')}/{action}", payload), session_id)

    def report(self, session_id: str) -> dict:
        value = self._session(self._request("GET", f"/api/sessions/{quote(session_id, safe='')}/report"), session_id)
        if value.get("status") != "finished" or not isinstance(value.get("report"), dict) or not isinstance(value.get("evaluations"), dict):
            raise InterviewServiceError(502, "interview_invalid_response", "The interview service returned an invalid completed report.")
        return value

    def reviewer(self, session_id: str) -> dict:
        value = self._session(self._request(
            "GET", f"/api/sessions/{quote(session_id, safe='')}/reviewer",
        ), session_id)
        if value.get("schema_version") != "1.0.0" or not isinstance(value.get("summary"), dict):
            raise InterviewServiceError(502, "interview_invalid_response", "The interview service returned an unsupported reviewer view.")
        return value

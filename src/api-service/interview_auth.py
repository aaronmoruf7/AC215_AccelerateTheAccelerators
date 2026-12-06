"""Optional outbound Cloud Run identity; no credential lookup during startup.

Inbound access is enforced by Cloud Run's Invoker IAM check on the private API
deployment. This module never treats a request header as an authenticated user.
"""

from __future__ import annotations

import os
import re
from urllib.parse import urlsplit


class InterviewIdentityError(Exception):
    """Deliberately carries no raw credential or metadata-server exception."""


class BoundedGoogleRequest:
    """Bound each credential transport request, retaining shorter SDK timeouts."""

    def __init__(self, request, timeout=5.0):
        self.request = request
        self.timeout = timeout

    def __call__(self, *args, **kwargs):
        requested = kwargs.get("timeout")
        kwargs["timeout"] = min(requested, self.timeout) if isinstance(requested, (int, float)) and requested > 0 else self.timeout
        return self.request(*args, **kwargs)


def fetch_google_id_token(audience: str) -> str:
    # The cloud extra is optional for local use. Imports and credential discovery
    # happen only when an explicit upstream request requires IAM authentication.
    from google.auth.transport.requests import Request
    from google.oauth2 import id_token
    from requests import Session

    with Session() as session:
        request = BoundedGoogleRequest(Request(session=session))
        return id_token.fetch_id_token(request, audience)


class InterviewIdentity:
    def __init__(self, base_url: str, *, mode: str | None = None,
                 audience: str | None = None, token_provider=None):
        self.mode = mode if mode is not None else os.getenv("INTERVIEW_AUTH_MODE", "none")
        self.audience = audience if audience is not None else os.getenv("INTERVIEW_TOKEN_AUDIENCE")
        self.token_provider = token_provider or fetch_google_id_token
        if self.mode not in {"none", "iam"}:
            raise ValueError("INTERVIEW_AUTH_MODE must be none or iam; no authentication fallback is available.")
        if self.mode == "iam":
            target = urlsplit(base_url)
            aud = urlsplit(self.audience or "")
            if target.scheme != "https":
                raise ValueError("IAM interview requests require an HTTPS INTERVIEW_SERVICE_URL.")
            if (aud.scheme != "https" or not aud.hostname or aud.username or aud.password
                    or aud.query or aud.fragment or aud.path not in {"", "/"}):
                raise ValueError("IAM mode requires INTERVIEW_TOKEN_AUDIENCE to be the HTTPS receiving service URL, without credentials, path, query or fragment.")
            self.audience = self.audience.rstrip("/")
        elif self.audience:
            raise ValueError("INTERVIEW_TOKEN_AUDIENCE requires INTERVIEW_AUTH_MODE=iam; it will not be silently ignored.")

    def headers(self) -> dict[str, str]:
        if self.mode == "none":
            return {}
        try:
            token = self.token_provider(self.audience)
            if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token):
                raise ValueError("Invalid identity token")
        except Exception:
            raise InterviewIdentityError("Service identity is unavailable.") from None
        return {"Authorization": f"Bearer {token}"}

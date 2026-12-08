"""The reviewer's sign-in, so the browser does not have to ask.

Until now `/review` was behind HTTP basic auth in nginx. That worked and cost
nothing to build, but it is the browser's own pop-up: it cannot carry the
product's name, cannot say "that password was wrong", and cannot log out
without closing the browser. It also cannot be styled, so the first thing a
reviewer saw of the product was a grey system box.

This moves the check into the application, while keeping the thing that made
basic auth safe: nginx still refuses the request. The difference is what it
looks for.

    POST /auth/reviewer {"password": ...}   -> sets the session cookie
    POST /auth/reviewer/logout              -> clears it
    GET  /auth/reviewer                     -> says whether the cookie is good

**This is a shared password, not accounts.** One secret, every reviewer, no
identity. That is exactly what basic auth gave us, so nothing is weakened --
but it also means this cannot say *which* reviewer decided something, and it
should not be mistaken for a login system. Real accounts are a different piece
of work and are not pretended at here.

Why an opaque shared token rather than a signed session: nginx is still the
thing that turns requests away, and it has to be able to recognise a valid
cookie by itself, with no call into this service on every request. A signed
token would need nginx to verify a signature, which plain nginx cannot do. So
the cookie carries a long random value that both sides are given, and it is
compared in constant time here.
"""

from __future__ import annotations

import hmac
import logging
import os

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

log = logging.getLogger("api-service")

COOKIE = "reviewer_session"
# Matches the Kubernetes manifest. Absent means sign-in is not configured, and
# every protected route stays closed rather than silently opening.
PASSWORD_ENV = "REVIEWER_PASSWORD"
TOKEN_ENV = "REVIEWER_SESSION_TOKEN"


class Credentials(BaseModel):
    password: str = Field(min_length=1, max_length=400)


def _configured() -> tuple[str, str] | None:
    password = os.getenv(PASSWORD_ENV) or ""
    token = os.getenv(TOKEN_ENV) or ""
    if not password or not token:
        return None
    return password, token


def is_signed_in(request: Request) -> bool:
    """Does this request carry a valid reviewer cookie?

    Used by this service for its own checks. nginx performs the same comparison
    on the edge, so a request that gets here has usually already passed it --
    this is the second lock, not the only one.
    """
    pair = _configured()
    if pair is None:
        return False
    _, token = pair
    got = request.cookies.get(COOKIE) or ""
    return bool(got) and hmac.compare_digest(got, token)


def create_reviewer_auth_router() -> APIRouter:
    router = APIRouter(prefix="/auth/reviewer", tags=["reviewer"])

    @router.post("", status_code=204)
    def sign_in(body: Credentials, response: Response, request: Request) -> Response:
        pair = _configured()
        if pair is None:
            # Refuse rather than let anyone in. A missing secret is a deployment
            # fault, and the safe reading of it is "closed".
            log.error("reviewer sign-in attempted but %s/%s are not set", PASSWORD_ENV, TOKEN_ENV)
            raise HTTPException(503, "Reviewer sign-in is not configured on this deployment.")
        password, token = pair
        # Constant time: a timing difference here leaks the password one
        # character at a time.
        if not hmac.compare_digest(body.password, password):
            log.info("reviewer sign-in refused")
            raise HTTPException(401, "That password is not right.")
        response.set_cookie(
            COOKIE, token,
            httponly=True,      # JavaScript cannot read it, so a script injection cannot steal it
            samesite="lax",     # not sent on cross-site POSTs
            secure=request.url.scheme == "https",  # the deployment is bare-IP HTTP today; see README
            max_age=12 * 60 * 60,
            path="/",
        )
        log.info("reviewer signed in")
        response.status_code = 204
        return response

    @router.post("/logout", status_code=204)
    def sign_out(response: Response) -> Response:
        response.delete_cookie(COOKIE, path="/")
        response.status_code = 204
        return response

    @router.get("")
    def status(request: Request) -> dict:
        """Lets the page decide what to show without guessing from a 401."""
        return {"signed_in": is_signed_in(request), "configured": _configured() is not None}

    return router

"""Optional browser handoff, independent of the server-to-server API address."""

from __future__ import annotations

from urllib.parse import urlencode, urlsplit


def validate_ui_base(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlsplit(value)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in {"", "/"}
            or any(char.isspace() or ord(char) < 32 for char in value)):
        raise ValueError(
            "INTERVIEW_UI_BASE_URL must be an HTTP(S) browser origin, without "
            "a path prefix, credentials, query or fragment. The standalone UI "
            "serves its assets and API at the origin root."
        )
    return value.rstrip("/") + "/"


def build_ui_links(base_url: str | None, session_id: str | None) -> dict[str, str] | None:
    """No new session, inference, or private upstream address in browser links."""
    if not base_url or not session_id:
        return None
    return {
        role: base_url + "?" + urlencode({"session": session_id, "view": role})
        for role in ("interview", "reviewer")
    }

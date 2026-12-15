"""Refuse cross-site state-changing requests (CSRF): a page on another origin must not start designs or parses on
this localhost server. GETs pass untouched; requests without an Origin (curl, tests) are allowed."""
from typing import Final, Optional, Sequence
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from src.api.errors import HTTP_FORBIDDEN, HTTP_UNSUPPORTED_MEDIA_TYPE, respond

STATE_CHANGING_METHODS: Final[frozenset[str]] = frozenset({"POST", "PUT", "PATCH", "DELETE"})
BODY_METHODS: Final[frozenset[str]] = frozenset({"POST", "PUT", "PATCH"})
JSON_MEDIA_TYPE: Final[str] = "application/json"
CROSS_SITE: Final[str] = "cross-site"
CROSS_SITE_MESSAGE: Final[str] = "Requests from another site are not accepted."
NOT_JSON_MESSAGE: Final[str] = "Send the request body as application/json."


def host_allowed(host: str, patterns: Sequence[str]) -> bool:
    """The TrustedHostMiddleware rule: an exact host, `*`, or a `*.domain` suffix."""
    return any(p == "*" or host == p or (p.startswith("*.") and host.endswith(p[1:])) for p in patterns)


def _origin_host(origin: str) -> Optional[str]:
    """The Origin header's host without the port; None for `null` or anything unparsable."""
    try:
        return urlsplit(origin).hostname
    except ValueError:
        return None


def refusal(method: str, headers: Headers, allowed_hosts: Sequence[str]) -> Optional[tuple[int, str]]:
    """(status, message) when the request must be refused, else None."""
    if method not in STATE_CHANGING_METHODS:
        return None
    if headers.get("sec-fetch-site", "").lower() == CROSS_SITE:
        return HTTP_FORBIDDEN, CROSS_SITE_MESSAGE
    origin = headers.get("origin")
    if origin is not None:
        host = _origin_host(origin)
        if host is None or not host_allowed(host, allowed_hosts):
            return HTTP_FORBIDDEN, CROSS_SITE_MESSAGE
    media_type = headers.get("content-type", "").split(";")[0].strip().lower()
    if method in BODY_METHODS and media_type != JSON_MEDIA_TYPE:  # a cross-site form can only send text/plain etc.
        return HTTP_UNSUPPORTED_MEDIA_TYPE, NOT_JSON_MESSAGE
    return None


class CrossSiteGuardMiddleware:
    def __init__(self, app: ASGIApp, allowed_hosts: Sequence[str]) -> None:
        self.app: ASGIApp = app
        self.allowed_hosts: tuple[str, ...] = tuple(allowed_hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            refused = refusal(scope["method"], Headers(scope=scope), self.allowed_hosts)
            if refused is not None:
                status, message = refused
                code = "forbidden" if status == HTTP_FORBIDDEN else "unsupported_media_type"
                await respond(status, code, message)(scope, receive, send)
                return
        await self.app(scope, receive, send)

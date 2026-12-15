"""Refuse cross-site state-changing requests (CSRF): a page on another origin must not start designs or parses on
this localhost server. GETs pass untouched; requests without an Origin (curl, tests) are allowed.

The Origin must be this server's own origin: its host and port equal the request's Host header (default ports
filled in), so a page served from another local port is refused too. No CORS headers are ever sent, so a
cross-origin page cannot send `application/json`, which is why non-JSON bodies are refused.
"""
from typing import Final, NamedTuple, Optional, Sequence
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from src.api.errors import HTTP_FORBIDDEN, HTTP_UNSUPPORTED_MEDIA_TYPE, ErrorCode, respond

STATE_CHANGING_METHODS: Final[frozenset[str]] = frozenset({"POST", "PUT", "PATCH", "DELETE"})
BODY_METHODS: Final[frozenset[str]] = frozenset({"POST", "PUT", "PATCH"})
JSON_MEDIA_TYPE: Final[str] = "application/json"
CROSS_SITE: Final[str] = "cross-site"
CROSS_SITE_MESSAGE: Final[str] = "Requests from another site are not accepted."
NOT_JSON_MESSAGE: Final[str] = "Send the request body as application/json."
DEFAULT_PORTS: Final[dict[str, int]] = {"http": 80, "https": 443, "ws": 80, "wss": 443}


class Refusal(NamedTuple):
    status: int
    code: ErrorCode
    message: str


def split_authority(authority: str, scheme: str = "http") -> Optional[tuple[str, int]]:
    """(host, port) of a `host[:port]` authority, IPv6-aware (`[::1]:8000` → ("::1", 8000)), the scheme's default
    port when none is given; None when it cannot be parsed."""
    try:
        parts = urlsplit(f"//{authority}")
        host, port = parts.hostname, parts.port  # .port raises ValueError for a bad port
    except ValueError:
        return None
    if not host:
        return None
    resolved = port if port is not None else DEFAULT_PORTS.get(scheme)
    return None if resolved is None else (host, resolved)


def host_allowed(host: str, patterns: Sequence[str]) -> bool:
    """The TrustedHostMiddleware rule: an exact host, `*`, or a `*.domain` suffix."""
    return any(p == "*" or host == p or (p.startswith("*.") and host.endswith(p[1:])) for p in patterns)


def _same_origin(origin: str, host_header: str, request_scheme: str) -> bool:
    try:
        parts = urlsplit(origin)
    except ValueError:
        return False
    if parts.scheme not in DEFAULT_PORTS or parts.path or parts.query:  # `null` and junk land here
        return False
    origin_end = split_authority(parts.netloc, parts.scheme)
    return origin_end is not None and origin_end == split_authority(host_header, request_scheme)


def _has_body(headers: Headers) -> bool:
    return "transfer-encoding" in headers or headers.get("content-length", "0").strip() not in ("", "0")


def refusal(method: str, headers: Headers, scheme: str) -> Optional[Refusal]:
    """Why the request must be refused, or None."""
    if method not in STATE_CHANGING_METHODS:
        return None
    if headers.get("sec-fetch-site", "").lower() == CROSS_SITE:
        return Refusal(HTTP_FORBIDDEN, "forbidden", CROSS_SITE_MESSAGE)
    origin = headers.get("origin")
    if origin is not None and not _same_origin(origin, headers.get("host", ""), scheme):
        return Refusal(HTTP_FORBIDDEN, "forbidden", CROSS_SITE_MESSAGE)
    media_type = headers.get("content-type", "").split(";")[0].strip().lower()
    # An empty body passes (the route decides); a cross-site form can only send text/plain and friends.
    if method in BODY_METHODS and _has_body(headers) and media_type != JSON_MEDIA_TYPE:
        return Refusal(HTTP_UNSUPPORTED_MEDIA_TYPE, "unsupported_media_type", NOT_JSON_MESSAGE)
    return None


class CrossSiteGuardMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app: ASGIApp = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            refused = refusal(scope["method"], Headers(scope=scope), scope.get("scheme", "http"))
            if refused is not None:
                await respond(refused.status, refused.code, refused.message)(scope, receive, send)
                return
        await self.app(scope, receive, send)

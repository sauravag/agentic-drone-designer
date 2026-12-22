"""Serves the built web page (web/dist): `index.html` at `/` and its files under `/assets`.

The page has no addresses of its own (no client-side routing), so nothing else falls back to it: an unknown address,
under `/api` or not, is a 404 in the API's envelope.
"""
import base64
import hashlib
import mimetypes
import re
from pathlib import Path
from typing import Final

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from src.api.settings import WEB_DIR_ENV

INDEX_FILE: Final[str] = "index.html"
ASSETS_DIR: Final[str] = "assets"
# Vite puts a hash of the content in every asset's name, so an asset never changes; the page itself must be re-checked.
ASSET_CACHE: Final[str] = "public, max-age=31536000, immutable"
PAGE_CACHE: Final[str] = "no-cache"
INLINE_SCRIPT: Final[re.Pattern[str]] = re.compile(r"<script>(.*?)</script>", re.DOTALL)  # not `<script src=...>`

mimetypes.add_type("font/woff2", ".woff2")  # Python 3.11 does not know it


class WebPageError(RuntimeError):
    """The configured folder holds no built page."""


def content_security_policy(page: str) -> str:
    """Only this server's own files, plus the page's own inline script (the theme, set before the first paint), which
    is allowed by its hash. `data:` covers small fonts and images the build puts inside the style sheet."""
    hashes = [base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
              for script in INLINE_SCRIPT.findall(page)]
    return "; ".join([
        "default-src 'self'",
        " ".join(["script-src 'self'", *(f"'sha256-{digest}'" for digest in hashes)]),
        "connect-src 'self'",
        "img-src 'self' data: blob:",
        "font-src 'self' data:",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ])


class _Assets(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = ASSET_CACHE
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response


def add_web_page(application: FastAPI, web_dir: Path) -> None:
    index, assets = web_dir / INDEX_FILE, web_dir / ASSETS_DIR
    if not index.is_file() or not assets.is_dir():
        raise WebPageError(f"{WEB_DIR_ENV} is {web_dir}, which holds no built page: run `npm run build` in web/ and "
                           "name its dist folder, or unset it to serve the API alone")
    page: str = index.read_bytes().decode("utf-8")  # bytes: a changed line ending would change the script's hash
    headers: dict[str, str] = {"Content-Security-Policy": content_security_policy(page), "Cache-Control": PAGE_CACHE,
                               "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}

    @application.get("/", include_in_schema=False)
    def web_page() -> HTMLResponse:
        return HTMLResponse(page, headers=headers)

    application.mount(f"/{ASSETS_DIR}", _Assets(directory=assets), name=ASSETS_DIR)

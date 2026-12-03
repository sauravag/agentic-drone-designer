"""Price-list refresh check (spec 5.7): which rows a person should re-research. Read-only: it never rewrites a price.

Three lists: rows older than a named age, catalogue rows still without any estimate (the research backlog, reported
separately and never a failure), and, only when asked, rows whose recorded source URL no longer resolves.

The network step sends HEAD (GET when a server answers 405) to each recorded `source_url` once, one at a time, with a
generic User-Agent, a timeout and no retries; only http/https is ever opened, including across redirects.
"""

import datetime as dt
import http.client
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Final, Optional
from urllib.parse import urlparse

from src.schemas.price_list import PriceRow
from src.tools.cost.parts import catalogue_name, price_part
from src.tools.cost.price_list import PriceList
from src.tools.database.seed_data import build_catalog

__all__ = ["RefreshReport", "STALE_AFTER_DAYS", "URL_DEADLINE_S", "URL_TIMEOUT_S", "USER_AGENT", "check", "format_report",
           "stale_rows", "unpriced_catalogue_rows", "url_problem"]

STALE_AFTER_DAYS: Final[int] = 180  # spec 5.7: a price older than about half a year is re-researched
URL_TIMEOUT_S: Final[float] = 10.0  # per socket operation (connect, each read); one slow retailer must not hang
URL_DEADLINE_S: Final[float] = 20.0  # wall-clock cap per request: a slow-drip server cannot stretch the timeout
USER_AGENT: Final[str] = "price-list-check"  # generic: no user, e-mail or project details leave the machine
ALLOWED_SCHEMES: Final[tuple[str, ...]] = ("http", "https")
METHOD_NOT_ALLOWED: Final[int] = 405
ERROR_STATUS: Final[int] = 400
HEAD: Final[str] = "HEAD"
GET: Final[str] = "GET"


@dataclass(frozen=True)
class RefreshReport:
    stale: tuple[PriceRow, ...]
    unpriced: tuple[str, ...]
    unresolved: tuple[tuple[PriceRow, str], ...]


class RedirectRefused(urllib.error.URLError):
    """A redirect to a non-http(s) address; `reason` says so."""


class _HttpOnlyRedirects(urllib.request.HTTPRedirectHandler):
    """urllib would also follow a redirect to ftp:; the check follows only http(s)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        scheme = urlparse(newurl).scheme
        if scheme not in ALLOWED_SCHEMES:
            raise RedirectRefused(f"redirect to {scheme or 'unknown scheme'}: refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER: Final[urllib.request.OpenerDirector] = urllib.request.build_opener(_HttpOnlyRedirects)


def today() -> dt.date:
    return dt.date.today()


def stale_rows(prices: PriceList, today: dt.date, max_age_days: int) -> tuple[PriceRow, ...]:
    """Rows retrieved more than `max_age_days` days before `today` (exactly the limit is still fresh)."""
    return tuple(r for r in prices.rows if (today - r.retrieved).days > max_age_days)


def unpriced_catalogue_rows(prices: PriceList) -> tuple[str, ...]:
    """Every catalogue row with no estimate at all, as '<table>: <name>'."""
    return tuple(f"{table}: {catalogue_name(part)}"
                 for table, parts in build_catalog().items() for part in parts
                 if price_part(part, prices) is None)


def _open_once(request: urllib.request.Request) -> int:
    with _OPENER.open(request, timeout=URL_TIMEOUT_S) as response:
        return int(response.status)


def _open(request: urllib.request.Request) -> int:
    """Status of the request, or raises what the opener raises; gives up after URL_DEADLINE_S wall-clock seconds."""
    outcome: list[object] = []

    def work() -> None:
        try:
            outcome.append(_open_once(request))
        except BaseException as error:  # handed to the caller's thread below
            outcome.append(error)

    worker = threading.Thread(target=work, daemon=True)  # daemon: a stuck socket never blocks interpreter exit
    worker.start()
    worker.join(URL_DEADLINE_S)
    if not outcome:
        raise TimeoutError(f"no answer within {URL_DEADLINE_S:g} s")
    result = outcome[0]
    if isinstance(result, BaseException):
        raise result
    return int(result)  # type: ignore[call-overload]


def _probe(url: str, method: str) -> Optional[str]:
    request = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    try:
        status = _open(request)
    except urllib.error.HTTPError as error:
        error.close()
        return "METHOD" if error.code == METHOD_NOT_ALLOWED and method == HEAD else f"HTTP {error.code}"
    except urllib.error.URLError as error:
        return str(error.reason)
    except http.client.HTTPException as error:  # malformed status line, invalid URL characters, ...
        return f"{type(error).__name__}: {error}"
    except (OSError, ValueError) as error:  # timeout, reset connection, malformed URL
        return str(error) or type(error).__name__
    return f"HTTP {status}" if status >= ERROR_STATUS else None


def url_problem(url: str) -> Optional[str]:
    """None when the URL answers 2xx/3xx to HEAD (or to GET after a 405); otherwise the reason it does not."""
    if urlparse(url).scheme not in ALLOWED_SCHEMES:
        return "not an http(s) address"
    problem = _probe(url, HEAD)
    return _probe(url, GET) if problem == "METHOD" else problem


def _unresolved(prices: PriceList) -> tuple[tuple[PriceRow, str], ...]:
    """Sequential, one request per distinct URL (several rows may share a page)."""
    verdicts: dict[str, Optional[str]] = {}
    found: list[tuple[PriceRow, str]] = []
    for row in prices.rows:
        if row.source_url not in verdicts:
            verdicts[row.source_url] = url_problem(row.source_url)
        problem = verdicts[row.source_url]
        if problem is not None:
            found.append((row, problem))
    return tuple(found)


def check(prices: PriceList, today: dt.date, max_age_days: int, network: bool) -> RefreshReport:
    return RefreshReport(
        stale=stale_rows(prices, today, max_age_days),
        unpriced=unpriced_catalogue_rows(prices),
        unresolved=_unresolved(prices) if network else (),
    )


def _row_line(row: PriceRow, detail: str) -> str:
    return f"  {row.source_file}:{row.line}  {row.item_key} ({row.vendor})  {detail}"


def format_report(report: RefreshReport) -> str:
    lines = [f"Stale rows (re-research): {len(report.stale)}"]
    lines += [_row_line(r, f"retrieved {r.retrieved.isoformat()}  {r.source_url}") for r in report.stale]
    lines.append(f"Unresolved source URLs: {len(report.unresolved)}")
    lines += [_row_line(r, f"{why}  {r.source_url}") for r, why in report.unresolved]
    lines.append(f"Unpriced catalogue rows (research backlog, not a failure): {len(report.unpriced)}")
    lines += [f"  {item}" for item in report.unpriced]
    return "\n".join(lines)

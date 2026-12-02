"""Refresh check: stale rows, unpriced catalogue rows, dead source URLs; the check never rewrites a price file."""

import datetime as dt
import urllib.error
from pathlib import Path
from typing import Any, Optional

import pytest

from tests.test_price_list import row, write_prices
from src.tools.cost import price_list as price_list_module
from src.tools.cost import refresh
from src.tools.cost.price_list import PriceList, default_price_list, load_price_list, main
from src.tools.cost.refresh import (STALE_AFTER_DAYS, USER_AGENT, check, format_report, stale_rows,
                                    unpriced_catalogue_rows, url_problem)
from src.tools.database.seed_data import build_catalog

TODAY = dt.date(2026, 12, 3)


def prices_retrieved(tmp_path: Path, days_ago: int) -> PriceList:
    retrieved = (TODAY - dt.timedelta(days=days_ago)).isoformat()
    write_prices(tmp_path, [row(retrieved=retrieved)])
    return load_price_list(tmp_path)


def test_rows_older_than_the_limit_are_stale(tmp_path: Path) -> None:
    (tmp_path / "old").mkdir()
    (tmp_path / "edge").mkdir()
    old = prices_retrieved(tmp_path / "old", STALE_AFTER_DAYS + 1)
    edge = prices_retrieved(tmp_path / "edge", STALE_AFTER_DAYS)
    assert len(stale_rows(old, TODAY, STALE_AFTER_DAYS)) == 1
    assert stale_rows(edge, TODAY, STALE_AFTER_DAYS) == ()


def test_unpriced_catalogue_rows_are_listed() -> None:
    everything = unpriced_catalogue_rows(PriceList(rows=()))
    assert len(everything) == sum(len(v) for v in build_catalog().values())
    assert all(": " in item for item in everything)
    assert len(unpriced_catalogue_rows(default_price_list())) < len(everything)


def patch_urlopen(monkeypatch: pytest.MonkeyPatch, outcomes: dict[str, Any]) -> list[Any]:
    """Outcome per (method) -> status int or exception; records each Request."""
    seen: list[Any] = []

    def fake(request: Any) -> int:
        seen.append(request)
        outcome = outcomes[request.get_method()]
        if isinstance(outcome, BaseException):
            raise outcome
        return int(outcome)

    monkeypatch.setattr(refresh, "_open", fake)
    return seen


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://x.test/", code, "msg", None, None)  # type: ignore[arg-type]


def test_network_check_reports_dead_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_urlopen(monkeypatch, {"HEAD": http_error(404)})
    assert url_problem("https://x.test/a") == "HTTP 404"
    patch_urlopen(monkeypatch, {"HEAD": urllib.error.URLError("Name or service not known")})
    assert "Name or service not known" in (url_problem("https://x.test/a") or "")
    patch_urlopen(monkeypatch, {"HEAD": 200})
    assert url_problem("https://x.test/a") is None


def test_head_405_falls_back_to_get_with_generic_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = patch_urlopen(monkeypatch, {"HEAD": http_error(405), "GET": 200})
    assert url_problem("https://x.test/a") is None
    assert [r.get_method() for r in seen] == ["HEAD", "GET"]
    assert all(r.get_header("User-agent") == USER_AGENT for r in seen)


def test_non_http_scheme_is_never_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = patch_urlopen(monkeypatch, {"HEAD": 200})
    assert url_problem("file:///etc/passwd") is not None
    assert seen == []


def test_check_only_touches_the_network_when_asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = patch_urlopen(monkeypatch, {"HEAD": http_error(404)})
    prices = prices_retrieved(tmp_path, 1)
    assert check(prices, TODAY, STALE_AFTER_DAYS, network=False).unresolved == ()
    assert seen == []
    report = check(prices, TODAY, STALE_AFTER_DAYS, network=True)
    assert [(r.item_key, why) for r, why in report.unresolved] == [("CubePilot Here4", "HTTP 404")]
    assert "HTTP 404" in format_report(report)


def run_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, days_ago: int, argv: Optional[list[str]] = None) -> int:
    prices_retrieved(tmp_path, days_ago)
    monkeypatch.setattr(price_list_module, "DEFAULT_PRICE_DIR", tmp_path)
    monkeypatch.setattr(refresh, "today", lambda: TODAY)
    patch_urlopen(monkeypatch, {"HEAD": AssertionError("network used")})
    return main(argv or ["--check"])


def test_cli_exit_codes(capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert run_cli(tmp_path, monkeypatch, 400) == 1
    out = capsys.readouterr().out
    assert "Stale" in out and "avionics.csv:2" in out and "Unpriced" in out
    assert run_cli(tmp_path, monkeypatch, 1) == 0


def test_cli_max_age_days(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert run_cli(tmp_path, monkeypatch, 40, ["--check", "--max-age-days", "30"]) == 1


def test_check_never_rewrites_the_price_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prices_retrieved(tmp_path, 400)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    run_cli(tmp_path, monkeypatch, 400)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_redirect_to_a_non_http_scheme_is_refused() -> None:
    handler = refresh._HttpOnlyRedirects()
    request = refresh.urllib.request.Request("https://x.test/a")
    with pytest.raises(urllib.error.HTTPError):
        handler.redirect_request(request, None, 302, "Found", {}, "ftp://x.test/file")  # type: ignore[arg-type]

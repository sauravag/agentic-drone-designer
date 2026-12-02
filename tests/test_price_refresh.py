"""Refresh check: stale rows, unpriced catalogue rows, dead source URLs; the check never rewrites a price file."""

import datetime as dt
import http.client
import http.server
import threading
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
    with pytest.raises(refresh.RedirectRefused, match="redirect to ftp: refused"):
        handler.redirect_request(request, None, 302, "Found", {}, "ftp://x.test/file")  # type: ignore[arg-type]


def test_malformed_status_line_and_invalid_url_are_reported_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_urlopen(monkeypatch, {"HEAD": http.client.BadStatusLine("junk")})
    assert "BadStatusLine" in (url_problem("https://x.test/a") or "")
    patch_urlopen(monkeypatch, {"HEAD": http.client.InvalidURL("bad char")})
    assert "InvalidURL" in (url_problem("https://x.test/a b") or "")


def test_one_bad_url_does_not_stop_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_prices(tmp_path, [row(source_url="https://x.test/a"), row(vendor="B", product="p2", source_url="https://y.test/b")])
    prices = load_price_list(tmp_path)

    def fake(request: Any) -> int:
        if "x.test" in request.full_url:
            raise http.client.BadStatusLine("junk")
        return 200

    monkeypatch.setattr(refresh, "_open", fake)
    report = check(prices, TODAY, STALE_AFTER_DAYS, network=True)
    assert [r.vendor for r, _ in report.unresolved] == ["IR-Lock"]


def test_non_405_client_error_does_not_fall_back_to_get(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = patch_urlopen(monkeypatch, {"HEAD": http_error(403), "GET": 200})
    assert url_problem("https://x.test/a") == "HTTP 403"
    assert [r.get_method() for r in seen] == ["HEAD"]


def test_a_stuck_server_is_cut_off_by_the_wall_clock_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    release = threading.Event()
    monkeypatch.setattr(refresh, "_open_once", lambda request: release.wait(5) and 200 or 200)
    monkeypatch.setattr(refresh, "URL_DEADLINE_S", 0.1)
    assert "no answer within" in (url_problem("https://x.test/a") or "")
    release.set()


class Handler(http.server.BaseHTTPRequestHandler):
    def _answer(self) -> None:
        routes = {"/ok": (200, None), "/moved": (302, "/ok"), "/ftp": (302, "ftp://example.invalid/f"),
                  "/gone": (404, None)}
        code, location = routes.get(self.path, (404, None))
        self.send_response(code)
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_HEAD = do_GET = _answer

    def log_message(self, *args: Any) -> None:
        return None


@pytest.fixture()
def local_server() -> Any:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_real_opener_follows_a_redirect_and_reports_errors(local_server: str) -> None:
    assert url_problem(f"{local_server}/moved") is None
    assert url_problem(f"{local_server}/gone") == "HTTP 404"


def test_real_opener_refuses_a_redirect_to_ftp_with_its_reason(local_server: str) -> None:
    assert url_problem(f"{local_server}/ftp") == "redirect to ftp: refused"


def test_cli_network_flag_exits_1_for_a_dead_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prices_retrieved(tmp_path, 1)
    monkeypatch.setattr(price_list_module, "DEFAULT_PRICE_DIR", tmp_path)
    monkeypatch.setattr(refresh, "today", lambda: TODAY)
    patch_urlopen(monkeypatch, {"HEAD": http_error(404)})
    assert main(["--check", "--network"]) == 1


def test_cli_exit_codes_for_unloadable_prices_and_bad_arguments(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(price_list_module, "DEFAULT_PRICE_DIR", tmp_path / "missing")
    assert main(["--check"]) == price_list_module.LOAD_FAILURE_EXIT
    assert "price directory not found" in capsys.readouterr().err
    for argv in (["--check", "--max-age-days", "-1"], ["--max-age-days", "5"]):
        with pytest.raises(SystemExit) as exit_info:
            main(argv)
        assert exit_info.value.code == 2

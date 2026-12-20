"""The hand-written web fixture of the run JSON must keep the server's real shapes (a quick run's JSON)."""
import json
from pathlib import Path
from typing import Final

FIXTURES: Final[Path] = Path(__file__).resolve().parent.parent / "web" / "src" / "test" / "fixtures"
FIXTURE: Final[Path] = FIXTURES / "run_detail.json"
JOB_EVENTS: Final[Path] = FIXTURES / "job_events.json"


def test_the_web_fixture_has_the_servers_keys(quick_run):
    client, run_id, _ = quick_run
    real, fixture = client.get(f"/api/runs/{run_id}").json(), json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert set(fixture) == set(real)
    for section in ("summary", "texts", "charts", "tables"):
        assert set(fixture[section]) == set(real[section]), section
    assert set(fixture["summary"]["verdict"]) == set(real["summary"]["verdict"])
    for key in ("kpis", "gates"):
        assert {frozenset(x) for x in fixture["summary"][key]} == {frozenset(real["summary"][key][0])}
    assert {frozenset(f) for f in fixture["files"]} == {frozenset(real["files"][0])}
    assert all(frozenset(c) == frozenset(real["stages"][0]) for c in fixture["stages"])
    assert {frozenset(g) for g in fixture["charts"]["cost_by_group"]} == {frozenset(real["charts"]["cost_by_group"][0])}


def test_the_web_fixture_has_what_the_client_tests_need():
    fixture, events = (json.loads(p.read_text(encoding="utf-8")) for p in (FIXTURE, JOB_EVENTS))
    assert fixture["run_id"] == events[-1]["data"]["run_id"]
    assert any("<img src=x onerror=alert(1)>" in cell for row in fixture["tables"]["bom"]["rows"] for cell in row)
    assert "&lt;img" in fixture["report_markdown"] and "|---" in fixture["report_markdown"]
    assert [c["tone"] for c in fixture["stages"] if c["stage"] == "check"] == ["fail", "ok"]

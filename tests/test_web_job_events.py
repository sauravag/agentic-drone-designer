"""The hand-written web fixture of job events must keep the server's real event shapes."""
import json
from pathlib import Path
from typing import Final, get_args

from src.api.jobs import Job
from src.api.stage_cards import CardTone, StageCard
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.presenters import form_defaults
from tests.api_helpers import api_client, api_settings, job_events

FIXTURE: Final[Path] = Path(__file__).resolve().parent.parent / "web" / "src" / "test" / "fixtures" / "job_events.json"
CARD_TONES: Final[frozenset[str]] = frozenset(get_args(CardTone))
CARD_KEYS: Final[frozenset[str]] = frozenset(StageCard("size", "", "info", "", ()).to_json())


def test_the_web_fixture_has_the_servers_event_shapes(tmp_path, catalog):
    with api_client(api_settings(tmp_path, catalog)) as client:
        job_id = client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW),
                                                "depth": "quick"}).json()["job_id"]
        real = job_events(client, job_id)
    log_job = Job("j")
    log_job.append_log("a progress line", 1.5)  # the server's own log event, built by the same path as a live one
    real = [*real, *((e.kind, dict(e.data)) for e in log_job.events_after(-1) if e.kind == "log")]
    keys_of_kind: dict[str, set[frozenset[str]]] = {}
    for kind, data in real:
        keys_of_kind.setdefault(kind, set()).add(frozenset(data))
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    checked = set()
    for event in fixture:
        kind = event["kind"]
        if kind in keys_of_kind:
            checked.add(kind)
            assert frozenset(event["data"]) in keys_of_kind[kind], f"{kind} keys differ from the server's"
        card = event["data"].get("card") if kind == "stage" else None
        if card is not None:
            assert frozenset(card) == CARD_KEYS and card["tone"] in CARD_TONES
    assert {"queued", "started", "step", "log", "stage", "done"} <= checked and "log" in checked


def test_the_web_fixture_is_gap_free_and_ends_with_done():
    events = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert [e["seq"] for e in events] == list(range(len(events))) and events[-1]["kind"] == "done"


def test_the_web_fixture_has_what_the_client_tests_need():
    events = json.loads(FIXTURE.read_text(encoding="utf-8"))
    kinds = [e["kind"] for e in events]
    assert kinds[:2] == ["queued", "started"]
    assert next(e["seq"] for e in events if e["kind"] == "stage") <= 4
    assert any(e["kind"] == "log" and e["data"]["text"] == "<img src=x onerror=alert(1)>" for e in events)
    cards = [e["data"]["card"] for e in events if e["kind"] == "stage" and e["data"]["card"]]
    checks = {c["title"]: c for c in cards if c["stage"] == "check"}
    assert checks["Design check 1"]["tone"] == "fail" and len(checks["Design check 1"]["notes"]) == 1
    assert checks["Design check 1"]["headline"] == "1 of 5 checks failed: Endurance"
    assert checks["Design check 2"]["tone"] == "ok"
    sizing = [e for e in events if e["kind"] == "stage" and e["data"]["name"] == "sizing.json"]
    assert len(sizing) == 2
    sizes = [e["data"]["text"] for e in events if e["kind"] == "step" and e["data"]["step_id"] == "size"]
    assert sizes[-1].endswith("(attempt 2 of up to 9)")
    flight = next(c for c in cards if c["stage"] == "flight")
    assert flight["tone"] == "ok" and len(flight["lines"]) == 2 and "missed" in flight["lines"][0]["value"]
    viewer = next(e for e in events if e["kind"] == "stage" and e["data"]["name"] == "viewer.html")
    assert viewer["data"]["card"] is None
    assert events[-1]["data"] == {"run_id": "20261219T101500Z-g1-demo", "status": "converged", "message": None,
                                  "status_label": "Works", "elapsed_s": 754.2}

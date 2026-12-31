"""POST /api/runs/{id}/explore: what would make a design lighter, checked on the side pool and saved to its folder."""
import asyncio
import itertools
import json
import math
import threading
import time
from dataclasses import replace
from functools import partial

import pytest

from src.agent.evaluator import Evaluation
from src.agent.explorer import MODEL_ESTIMATE_BASIS_NOTE, TIME_BUDGET_REASON, ExploreOption
from src.api import routes_explore
from src.api.routes_explore import EXPLORE_BUSY, EXPLORE_NEEDS_CONVERGED, EXPLORE_RUN_ACTIVE, SAVE_FAILED
from src.api.routes_runs import UNKNOWN_RUN_MESSAGE
from src.api.run_gate import RunGate
from src.schemas.changes import ChangeSet
from src.ui import agent_service
from src.ui.agent_service import AgentRunView
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.explore_store import EXPLORE_FILE, EXPLORE_MAX_BYTES
from src.ui.option_guard import MAX_OPTIONS
from src.ui.option_text import (ALTERNATIVES_HEADING, CLOSING_HEADING, EXPLORE_FAILURE, NO_ALTERNATIVES,
                                NONE_CLOSE_HEADING, OTHERS_HEADING)
from src.ui.presenters import form_defaults
from tests.api_helpers import copy_run, edit_summary

WAIT_S = 10.0
_RUN_NUMBERS = itertools.count(1)
CARD_KEYS = {"title", "detail", "label", "source", "change"}
HOSTILE = "<img src=x onerror=alert(1)> [x](javascript:alert(1)) \\ *y*"


def _change(label="Shorter", **requirements):
    return ChangeSet.model_validate({"label": label, "requirements": requirements, "assumptions": {}, "knobs": {}})


def _closing(hours=1.5, saved=0.61, **more):
    return ExploreOption("endurance", _change(endurance_hours=hours),
                         Evaluation(True, 2.5, 1, "electric", 0.8, None, ""), 0.25, True, saved, False,
                         basis=MODEL_ESTIMATE_BASIS_NOTE, **more)


def _failing(reason="over the group limit"):
    return ExploreOption("combat_radius", _change("Nearer", combat_radius_km=7.0),
                         Evaluation(False, None, None, None, None, None, reason), 0.3, False, None, False)


FOUND = (_closing(1.5), _failing(), _closing(1.0, 0.9, kit_closed=True, kit_closed_saved_kg=0.31))


@pytest.fixture
def explore_client(quick_run, monkeypatch):
    """The quick run copied to a fresh id per test, a canned explorer and a fresh gate."""
    client, _run_id, run_dir = quick_run
    copy = copy_run(run_dir, f"20261222T{next(_RUN_NUMBERS):06d}Z-explore")
    monkeypatch.setattr(agent_service, "explore", lambda _view, _db: FOUND)
    client.app.state.explore_gate = RunGate()  # plain assignment, as in test_api_chat
    return client, copy


def _explore(client, copy):
    return client.post(f"/api/runs/{copy.name}/explore")


def _options(client, copy):
    response = client.get(f"/api/runs/{copy.name}")
    assert response.status_code == 200, response.text
    return response.json()["options"]


def _wait_for(condition):
    deadline = time.monotonic() + WAIT_S
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def _held_explore(monkeypatch):
    """The canned explorer, waiting inside the pool until `release` is set."""
    started, release = threading.Event(), threading.Event()

    def slow(_view, _db):
        started.set()
        assert release.wait(WAIT_S)
        return FOUND

    monkeypatch.setattr(agent_service, "explore", slow)
    return started, release


def test_explore_answers_saves_and_shows_in_the_run_json(explore_client):
    client, copy = explore_client
    before = _options(client, copy)
    assert before == {"note": None, "explanation": None, "closure": None, "alternatives": None, "can_explore": True}
    response = _explore(client, copy)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"options", "warning", "spoken", "suggestions"} and body["warning"] is None
    assert body["spoken"] == "Alternatives checked: 2 that close, 1 that does not."
    panel = body["options"]["alternatives"]
    assert panel["heading"] == ALTERNATIVES_HEADING and panel["empty"] is None
    assert [card["title"] for card in panel["cards"]] == [
        "Endurance (h) 2 → 1.5: model estimate: MTOW − 0.6 kg",
        "Endurance (h) 2 → 1: model estimate: MTOW − 0.9 kg; kit-closed: MTOW − 0.3 kg"]
    assert panel["cards"][0]["detail"] == ("MTOW 2.5 kg · Group 1 · battery 0.8 kg — checked with sizing + catalog "
                                           f"only ({MODEL_ESTIMATE_BASIS_NOTE})")
    assert all(set(card) == CARD_KEYS and card["source"] == "option" for card in panel["cards"])
    assert panel["cards"][0]["change"] == FOUND[0].change.model_dump(mode="json")
    assert panel["others_heading"] == OTHERS_HEADING and len(panel["others"]) == 1
    assert panel["others"][0].endswith("tried down to 7 — over the group limit")
    saved = json.loads((copy / EXPLORE_FILE).read_text())
    assert saved == {"run_id": copy.name, "options": [option.to_json() for option in FOUND]}
    assert _options(client, copy) == body["options"]


def test_explore_answers_with_a_review_chip_for_the_closing_alternatives_and_no_explore_chip(explore_client):
    client, copy = explore_client
    assert [c["kind"] for c in client.get(f"/api/runs/{copy.name}").json()["suggestions"]] == ["explore"]
    chips = _explore(client, copy).json()["suggestions"]
    assert [c["kind"] for c in chips] == ["review", "review"]  # the two closing options; the explore chip is gone
    assert [c["text"] for c in chips] == [
        "Review: Endurance (h) 2 → 1.5", "Review: Endurance (h) 2 → 1"]
    assert [c["change"] for c in chips] == [FOUND[0].change.model_dump(mode="json"),
                                            FOUND[2].change.model_dump(mode="json")]


def test_a_reopened_run_shows_the_same_chips_as_the_live_result(explore_client):
    client, copy = explore_client
    live = _explore(client, copy).json()["suggestions"]
    assert live  # an empty list on both sides would prove nothing
    assert client.get(f"/api/runs/{copy.name}").json()["suggestions"] == live


def test_an_explored_run_with_nothing_found_hides_the_explore_chip(explore_client, monkeypatch):
    client, copy = explore_client
    monkeypatch.setattr(agent_service, "explore", lambda _view, _db: ())
    assert _explore(client, copy).json()["suggestions"] == []
    assert client.get(f"/api/runs/{copy.name}").json()["suggestions"] == []


def test_a_saved_result_that_is_all_damaged_still_offers_explore(explore_client):
    client, copy = explore_client
    (copy / EXPLORE_FILE).write_text(json.dumps({"run_id": copy.name, "options": [{"closes": True}]}))
    chips = client.get(f"/api/runs/{copy.name}").json()["suggestions"]
    assert [c["kind"] for c in chips] == ["explore"]


def test_it_runs_on_the_side_pool(explore_client, monkeypatch):
    client, copy = explore_client
    names = []
    monkeypatch.setattr(agent_service, "explore",
                        lambda _view, _db: names.append(threading.current_thread().name) or FOUND)
    assert _explore(client, copy).status_code == 200
    assert len(names) == 1 and names[0].startswith("side")


def test_the_run_is_not_loaded_on_the_event_loop(explore_client, monkeypatch):
    """Preflight L2: a blocked loop would stall the live progress streams."""
    client, copy = explore_client
    on_loop = []
    real = routes_explore.load_finished_run

    def watched(*args):
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:
            on_loop.append(False)
        return real(*args)

    monkeypatch.setattr(routes_explore, "load_finished_run", watched)
    assert _explore(client, copy).status_code == 200 and on_loop == [False]


def test_a_second_explore_is_409_while_one_runs(explore_client, monkeypatch):
    client, copy = explore_client
    other = copy_run(copy, f"20261222T{next(_RUN_NUMBERS):06d}Z-other")
    started, release = _held_explore(monkeypatch)
    first = []
    thread = threading.Thread(target=lambda: first.append(_explore(client, copy)))
    thread.start()
    try:
        assert started.wait(WAIT_S)
        for folder in (copy, other):  # one at a time for the whole server
            busy = _explore(client, folder)
            assert busy.status_code == 409 and busy.json()["error"] == "busy"
            assert busy.json()["message"] == EXPLORE_BUSY
        assert _options(client, copy)["alternatives"] is None  # the run still opens meanwhile
    finally:
        release.set()
        thread.join(WAIT_S)
    assert first[0].status_code == 200
    assert _explore(client, other).status_code == 200


async def _abandon(client, copy, ready):
    """POST explore straight to the app, and cancel the request once `ready()`."""
    asked = False

    async def receive():
        nonlocal asked
        if not asked:
            asked = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.Event().wait()  # as a real server's: suspends until the client sends or leaves

    async def send(_message):
        raise AssertionError("an abandoned request was answered")

    path = f"/api/runs/{copy.name}/explore"
    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"}, "http_version": "1.1",
             "method": "POST", "scheme": "http", "path": path, "raw_path": path.encode(), "root_path": "",
             "query_string": b"", "headers": [(b"host", b"testserver")], "server": ("testserver", 80),
             "client": ("test", 1)}
    task = asyncio.create_task(client.app(scope, receive, send))
    deadline = time.monotonic() + WAIT_S
    while not ready():
        assert not task.done() and time.monotonic() < deadline
        await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def _gate_is_free(client):
    gate = client.app.state.explore_gate
    if not gate.claim(routes_explore.EXPLORE_KEY):
        return False
    gate.release(routes_explore.EXPLORE_KEY)
    return True


def test_a_dropped_request_still_saves(explore_client, monkeypatch):
    client, copy = explore_client
    started, release = _held_explore(monkeypatch)
    try:
        asyncio.run(_abandon(client, copy, started.is_set))
        assert not (copy / EXPLORE_FILE).exists() and not _gate_is_free(client)
    finally:
        release.set()
    _wait_for(lambda: _gate_is_free(client))
    assert len(_options(client, copy)["alternatives"]["cards"]) == 2


def test_a_request_dropped_while_it_waits_for_a_worker_still_saves(explore_client):
    """Both side workers are busy (chat, parsing), so the explore is queued when the client leaves."""
    client, copy = explore_client
    release = threading.Event()
    busy = [client.app.state.jobs.run_side(partial(release.wait, WAIT_S)) for _ in range(2)]
    try:
        asyncio.run(_abandon(client, copy, lambda: not _gate_is_free(client)))
    finally:
        release.set()
    assert all(future.result(WAIT_S) for future in busy)
    _wait_for(lambda: _gate_is_free(client))
    assert (copy / EXPLORE_FILE).exists()


@pytest.mark.parametrize("case", ["unknown", "active", "interrupted", "failed", "not_converged", "flight_failed",
                                  "no_sizing"])
def test_runs_that_cannot_be_explored(explore_client, monkeypatch, case):
    client, copy = explore_client
    expected = (409, "not_started", EXPLORE_NEEDS_CONVERGED)
    if case == "unknown":
        (copy / "requirements.json").unlink()
        expected = (404, "not_found", UNKNOWN_RUN_MESSAGE)
    elif case == "active":
        monkeypatch.setattr(client.app.state.jobs, "active_run_id", lambda: copy.name)
        expected = (409, "busy", EXPLORE_RUN_ACTIVE)
    elif case == "interrupted":
        (copy / "run_summary.json").unlink()
    elif case == "no_sizing":
        (copy / "sizing.json").unlink()
    else:
        edit_summary(copy, status={"flight_failed": "converged_sitl_failed"}.get(case, case))
    response = _explore(client, copy)
    assert (response.status_code, response.json()["error"], response.json()["message"]) == expected
    assert not (copy / EXPLORE_FILE).exists() and _gate_is_free(client)
    if case != "unknown":
        assert _options(client, copy)["can_explore"] is False


def test_a_missing_folder_or_a_bad_id_is_404(explore_client):
    client, _copy = explore_client
    for run_id in ("20261222T999999Z-nope", "not-a-run"):
        assert client.post(f"/api/runs/{run_id}/explore").status_code == 404


def test_a_record_that_does_not_validate_is_500(explore_client, monkeypatch, caplog):
    from src.api import finished_run
    client, copy = explore_client

    def broken(_run_dir):
        raise ValueError("secret internals")

    monkeypatch.setattr(finished_run, "load_run_view", broken)
    response = _explore(client, copy)
    assert response.status_code == 500 and response.json()["error"] == "internal"
    assert "secret" not in response.text and "secret internals" in caplog.text


def test_a_finished_run_can_be_explored_while_another_is_designed(explore_client):
    client, copy = explore_client
    active = f"20261222T{next(_RUN_NUMBERS):06d}Z-active"
    entered, release = threading.Event(), threading.Event()

    def runner(_spec, settings, hooks):
        folder = settings.outputs_root / active
        folder.mkdir()
        (folder / "requirements.json").write_text(G1_ELECTRIC_FW.model_dump_json())
        hooks.on_artifact(active, "requirements.json")
        entered.set()
        release.wait(WAIT_S)
        return AgentRunView("converged", run_id=None)

    real = client.app.state.runner
    client.app.state.runner = runner
    try:
        client.post("/api/runs", json={"requirements": form_defaults(G1_ELECTRIC_FW), "depth": "quick"})
        assert entered.wait(WAIT_S)
        designing = client.post(f"/api/runs/{active}/explore")
        assert designing.status_code == 409 and designing.json()["message"] == EXPLORE_RUN_ACTIVE
        assert client.get(f"/api/runs/{active}").json()["options"]["can_explore"] is False
        assert _explore(client, copy).status_code == 200
    finally:
        release.set()
        client.app.state.runner = real


def test_an_unexpected_failure_is_500_in_streamlits_words(explore_client, monkeypatch, caplog):
    client, copy = explore_client

    def boom(*_args):
        raise RuntimeError("secret internals")

    monkeypatch.setattr(agent_service, "explore", boom)
    response = _explore(client, copy)
    assert response.status_code == 500 and response.json()["error"] == "internal"
    assert response.json()["message"] == EXPLORE_FAILURE and "secret" not in response.text
    assert caplog.text.count("RuntimeError: secret internals") == 1
    assert not (copy / EXPLORE_FILE).exists() and _gate_is_free(client)


def test_a_failure_keeps_the_last_saved_result(explore_client, monkeypatch):
    client, copy = explore_client
    before = _explore(client, copy).json()["options"]
    monkeypatch.setattr(agent_service, "explore", lambda *_args: 1 / 0)
    assert _explore(client, copy).status_code == 500
    assert _options(client, copy) == before


def test_a_save_failure_still_answers_with_a_warning(explore_client, monkeypatch, caplog):
    client, copy = explore_client

    def full_disk(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(routes_explore, "write_explored", full_disk)
    response = _explore(client, copy)
    assert response.status_code == 200 and response.json()["warning"] == SAVE_FAILED
    assert SAVE_FAILED == "The alternatives could not be saved to the run folder; details are in the server log."
    assert len(response.json()["options"]["alternatives"]["cards"]) == 2 and "disk full" in caplog.text


def test_an_option_with_nan_is_left_out_of_the_answer_and_the_file(explore_client, monkeypatch, caplog):
    client, copy = explore_client
    monkeypatch.setattr(agent_service, "explore", lambda *_args: (_closing(saved=math.nan), _failing()))
    body = _explore(client, copy).json()
    assert body["options"]["alternatives"]["cards"] == [] and body["warning"] == SAVE_FAILED
    assert not (copy / EXPLORE_FILE).exists()
    (skipped,) = _skip_warnings(caplog)
    assert EXPLORE_FILE not in skipped.getMessage() and "explorer" in skipped.getMessage()  # no file was damaged


def test_found_but_damaged_alternatives_are_not_counted_as_zero(explore_client, monkeypatch):
    client, copy = explore_client
    monkeypatch.setattr(agent_service, "explore", lambda *_args: (_closing(saved=math.nan),))
    body = _explore(client, copy).json()
    assert body["options"]["alternatives"] is None
    assert body["spoken"] == "Alternatives were found but cannot be shown; details are in the server log."


@pytest.mark.parametrize("found, spoken", [
    ((_failing(TIME_BUDGET_REASON),), "0 that close, 0 that do not, 1 not checked."),
    ((_closing(), _failing()), "1 that closes, 1 that does not."),
    ((_closing(), _closing(1.0), _failing(), _failing(), _failing(TIME_BUDGET_REASON), _failing(TIME_BUDGET_REASON)),
     "2 that close, 2 that do not, 2 not checked.")])
def test_an_unchecked_option_is_not_spoken_as_failing(explore_client, monkeypatch, found, spoken):
    client, copy = explore_client
    monkeypatch.setattr(agent_service, "explore", lambda *_args: found)
    assert _explore(client, copy).json()["spoken"] == f"Alternatives checked: {spoken}"


@pytest.mark.parametrize("found, spoken", [
    ((_closing(saved=0.04), _closing(1.0, -0.2), _failing()), "2 that close but none is lighter, 1 that does not."),
    ((_closing(saved=0.0),), "1 that closes but is no lighter, 0 that do not."),
    ((_closing(saved=0.5, kit_closed=True, kit_closed_saved_kg=-0.1),), "1 that closes but is no lighter, 0 that do not."),
    ((_closing(saved=0.0), _closing(1.0, 0.9)), "2 that close, 0 that do not.")])
def test_alternatives_that_are_no_lighter_are_not_spoken_as_a_success(explore_client, monkeypatch, found, spoken):
    client, copy = explore_client
    monkeypatch.setattr(agent_service, "explore", lambda *_args: found)
    assert _explore(client, copy).json()["spoken"] == f"Alternatives checked: {spoken}"


def test_a_skipped_live_option_is_logged_by_its_place_in_the_explorers_list(explore_client, monkeypatch, caplog):
    client, copy = explore_client
    no_lighter = _closing(saved=0.0)
    damaged = replace(no_lighter, result=replace(no_lighter.result, mtow_kg=None))  # shown last, found first
    monkeypatch.setattr(agent_service, "explore", lambda *_args: (damaged, _closing(), _closing(saved=math.nan)))
    assert len(_explore(client, copy).json()["options"]["alternatives"]["cards"]) == 1
    (skipped,) = _skip_warnings(caplog)
    assert "2 of 3: 0 (TypeError), 2 (ValueError)" in skipped.getMessage()


GOOD = _closing().to_json()
NO_MASS = {key: value for key, value in GOOD["result"].items() if key != "mtow_kg"}
DAMAGE = {
    "empty": {}, "not_an_object": 7, "no_change": {k: v for k, v in GOOD.items() if k != "change"},
    "unknown_field": {**GOOD, "change": {**GOOD["change"], "extra": 1}},
    "bad_value": {**GOOD, "change": {**GOOD["change"], "requirements": {"endurance_hours": "long"}}},
    "nan_in_text": {**GOOD, "change": {**GOOD["change"], "requirements": {"endurance_hours": "NaN"}}},
    "infinite_change": {**GOOD, "change": {**GOOD["change"], "requirements": {"endurance_hours": "Infinity"}}},
    "no_result": {k: v for k, v in GOOD.items() if k != "result"}, "result_a_list": {**GOOD, "result": [1]},
    "no_mass": {**GOOD, "result": NO_MASS}, "null_mass": {**GOOD, "result": {**NO_MASS, "mtow_kg": None}},
    "text_mass": {**GOOD, "result": {**NO_MASS, "mtow_kg": "2.5"}},
    "text_saving": {**GOOD, "mtow_saved_kg": "0.6"}, "huge_saving": {**GOOD, "mtow_saved_kg": 10 ** 400},
    "text_closes": {**GOOD, "closes": "no"},
    "other_without_a_reason": {**GOOD, "closes": False, "result": {"mtow_kg": 2.5}},
    "lone_surrogate": {**GOOD, "closes": False, "result": {"reason": "\ud800"}},
}


def _write_alternatives(copy, options):
    (copy / EXPLORE_FILE).write_text(json.dumps({"run_id": copy.name, "options": options}))


def _write_closure(copy, options):
    edit_summary(copy, status="not_converged", explorer_mode="closure")
    (copy / "options.json").write_text(json.dumps(options))


def _skip_warnings(caplog):
    return [record for record in caplog.records if "cannot be used" in record.getMessage()]


@pytest.mark.parametrize("damage", DAMAGE.values(), ids=DAMAGE.keys())
def test_a_damaged_option_is_skipped_and_the_run_opens(explore_client, caplog, damage):
    client, copy = explore_client
    _write_alternatives(copy, [GOOD, damage, _failing().to_json()])
    for _ in range(3):
        panel = _options(client, copy)["alternatives"]
        assert len(panel["cards"]) == len(panel["others"]) == 1
    warnings = _skip_warnings(caplog)
    assert len(warnings) == 1 and EXPLORE_FILE in warnings[0].getMessage() and " 1 (" in warnings[0].getMessage()


@pytest.mark.parametrize("damage", DAMAGE.values(), ids=DAMAGE.keys())
def test_a_damaged_closure_option_is_skipped_and_the_run_opens(explore_client, caplog, damage):
    client, copy = explore_client
    _write_closure(copy, [damage, GOOD])
    (copy / "sizing.json").unlink()  # a refusal: the verdict lists the closing options too
    panel = _options(client, copy)["closure"]
    assert len(panel["cards"]) == 1 and panel["heading"] == CLOSING_HEADING and panel["others"] == []
    assert len(_skip_warnings(caplog)) == 1
    fixes = client.get(f"/api/runs/{copy.name}").json()["summary"]["verdict"]["fixes"]
    assert fixes == ["Endurance (h) 2 → 1.5"]  # the same usable options as the cards


def test_nan_in_explore_json_is_skipped(explore_client):
    client, copy = explore_client
    text = json.dumps({"options": [GOOD, {**GOOD, "result": {**GOOD["result"], "mtow_kg": math.nan}},
                                   {**GOOD, "change": {**GOOD["change"],
                                                       "requirements": {"endurance_hours": math.nan}}}]})
    assert text.count("NaN") == 2
    (copy / EXPLORE_FILE).write_text(text)
    assert len(_options(client, copy)["alternatives"]["cards"]) == 1


def _nested(depth):
    value = 1
    for _ in range(depth):
        value = [value]
    return value


GOOD_TEXT = json.dumps(GOOD)
# Valid JSON text (as Python reads it) that a response cannot carry, or could not on another FastAPI version.
UNSENDABLE = {"nan": GOOD_TEXT.replace('"relative_change": 0.25', '"relative_change": NaN'),
              "nan_mass": GOOD_TEXT.replace('"mtow_kg": 2.5', '"mtow_kg": NaN'),
              "overflow": GOOD_TEXT.replace('"relative_change": 0.25', '"relative_change": 1e999'),
              "surrogate": json.dumps({**GOOD, "lever": "\ud800"}),
              "surrogate_key": json.dumps({**GOOD, "\ud800": 1}),
              **{f"nested_{depth}": json.dumps({**GOOD, "lever": _nested(depth)}) for depth in (245, 250, 253, 300)}}


@pytest.mark.parametrize("name", ["options.json", EXPLORE_FILE])
@pytest.mark.parametrize("text", UNSENDABLE.values(), ids=UNSENDABLE.keys())
def test_an_option_that_cannot_be_sent_is_dropped_everywhere(explore_client, caplog, monkeypatch, name, text):
    """The run opens, its record and zip hold only the good option, and the log says so once."""
    client, copy = explore_client
    assert text != GOOD_TEXT
    options = f"[{GOOD_TEXT}, {text}]"
    if name == EXPLORE_FILE:
        (copy / name).write_text(f'{{"options": {options}}}')
        panel = _options(client, copy)["alternatives"]
    else:
        _write_closure(copy, [])
        (copy / name).write_text(options)
        body = client.get(f"/api/runs/{copy.name}")
        assert body.status_code == 200, body.text
        panel = body.json()["options"]["closure"]
        assert body.json()["record"]["options"] == [GOOD]
        assert client.get(f"/api/runs/{copy.name}/archive").status_code == 200
    assert len(panel["cards"]) == 1
    (warning,) = _skip_warnings(caplog)
    assert name in warning.getMessage() and " 1 (" in warning.getMessage()


@pytest.mark.parametrize("name", ["options.json", EXPLORE_FILE])
def test_a_file_with_a_flood_of_entries_costs_one_short_log_line(explore_client, caplog, name):
    client, copy = explore_client
    entries = [GOOD, *[7] * 300_000]
    _write_closure(copy, entries) if name == "options.json" else _write_alternatives(copy, entries)
    text = json.dumps(entries, separators=(",", ":"))
    (copy / name).write_text(text if name == "options.json" else f'{{"options":{text}}}')
    options = _options(client, copy)
    assert len(options["closure" if name == "options.json" else "alternatives"]["cards"]) == 1
    (warning,) = _skip_warnings(caplog)
    assert "300001" in warning.getMessage() and len(warning.getMessage()) < 600


def test_no_more_than_the_cap_is_shown_from_a_file(explore_client):
    client, copy = explore_client
    _write_alternatives(copy, [GOOD] * (MAX_OPTIONS + 50))
    assert len(_options(client, copy)["alternatives"]["cards"]) == MAX_OPTIONS == 100


def test_an_oversized_options_json_is_ignored_and_the_run_opens(explore_client):
    client, copy = explore_client
    _write_closure(copy, [GOOD])
    (copy / "options.json").write_text(json.dumps([GOOD]) + " " * EXPLORE_MAX_BYTES)
    assert _options(client, copy)["closure"] is None


def test_a_file_of_only_damaged_options_does_not_claim_nothing_was_found(explore_client):
    client, copy = explore_client
    _write_alternatives(copy, [7, DAMAGE["no_mass"]])
    options = _options(client, copy)
    assert options["alternatives"] is None and options["can_explore"] is True
    _write_closure(copy, [DAMAGE["no_mass"]])
    assert _options(client, copy)["closure"] is None


def test_an_oversized_or_deeply_nested_file_is_ignored_and_the_run_opens(explore_client):
    client, copy = explore_client
    for text in (json.dumps({"options": [GOOD]}) + " " * EXPLORE_MAX_BYTES, "[" * 200_000):
        (copy / EXPLORE_FILE).write_text(text)
        assert _options(client, copy)["alternatives"] is None


def test_hostile_labels_come_back_verbatim(explore_client, monkeypatch):
    client, copy = explore_client
    card = ExploreOption("x", _change(HOSTILE), _closing().result, 0.1, True, None, False)
    other = ExploreOption("x", _change(HOSTILE), _failing(HOSTILE).result, 0.1, False, None, False)
    monkeypatch.setattr(agent_service, "explore", lambda *_args: (card, other))
    body = _explore(client, copy).json()
    assert body["options"] == _options(client, copy)
    panel = body["options"]["alternatives"]
    assert panel["cards"][0]["title"] == panel["cards"][0]["label"] == HOSTILE
    assert panel["others"] == [f"{HOSTILE} — {HOSTILE}"]


def test_a_failed_design_lists_its_closure_options(explore_client):
    client, copy = explore_client
    edit_summary(copy, explorer_note=HOSTILE, options_explanation="Cut the endurance.")
    _write_closure(copy, [GOOD, _failing(TIME_BUDGET_REASON).to_json()])
    options = _options(client, copy)
    assert (options["note"], options["explanation"]) == (HOSTILE, "Cut the endurance.")
    assert options["can_explore"] is False and options["alternatives"] is None
    closure = options["closure"]
    assert closure["heading"] == CLOSING_HEADING and closure["empty"] is None
    assert closure["cards"][0]["title"] == "Endurance (h) 2 → 1.5"  # no savings on a closure card
    assert closure["others"][0].endswith("not checked (ran out of time)")


def test_the_closure_heading_counts_only_the_options_kept(explore_client):
    client, copy = explore_client
    _write_closure(copy, [DAMAGE["no_mass"], _failing().to_json()])
    closure = _options(client, copy)["closure"]
    assert closure["heading"] == NONE_CLOSE_HEADING and closure["cards"] == []


def test_options_of_another_mode_are_not_shown_as_closure(explore_client):
    client, copy = explore_client
    _write_closure(copy, [GOOD])
    edit_summary(copy, explorer_mode="airframe")
    assert _options(client, copy)["closure"] is None


def test_nothing_found_says_so(explore_client, monkeypatch):
    client, copy = explore_client
    monkeypatch.setattr(agent_service, "explore", lambda *_args: ())
    body = _explore(client, copy).json()
    assert body["spoken"] == NO_ALTERNATIVES and body["warning"] is None
    assert body["options"]["alternatives"] == {"heading": ALTERNATIVES_HEADING, "cards": [], "others_heading": None,
                                               "others": [], "empty": NO_ALTERNATIVES}
    assert _options(client, copy) == body["options"]


def test_exploring_again_replaces_the_saved_result(explore_client, monkeypatch):
    client, copy = explore_client
    assert _explore(client, copy).status_code == 200
    monkeypatch.setattr(agent_service, "explore", lambda *_args: (_failing(),))
    body = _explore(client, copy).json()
    assert body["options"]["alternatives"]["cards"] == [] and _options(client, copy) == body["options"]


def test_a_cross_site_explore_is_refused(explore_client):
    client, copy = explore_client
    response = client.post(f"/api/runs/{copy.name}/explore", headers={"origin": "http://evil.example"})
    assert response.status_code == 403 and not (copy / EXPLORE_FILE).exists()


def test_a_real_explore_on_the_quick_run(quick_run, monkeypatch):
    from src.agent.explorer import explore_improvement
    client, _run_id, run_dir = quick_run
    copy = copy_run(run_dir, f"20261222T{next(_RUN_NUMBERS):06d}Z-real")
    # no wall-clock budget, as in test_ui: a busy machine would cut the search short
    monkeypatch.setattr(agent_service, "explore_improvement", partial(explore_improvement, time_budget_s=math.inf))
    body = _explore(client, copy).json()
    cards = body["options"]["alternatives"]["cards"]
    assert "MTOW − " in cards[0]["title"]  # the real savings come first
    assert all(": model estimate: " in card["title"] and "0.0 kg" not in card["title"] for card in cards)
    assert body["warning"] is None and _options(client, copy) == body["options"]

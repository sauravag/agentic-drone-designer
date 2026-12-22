"""POST /api/runs/{id}/explore: what would make a design lighter, checked on the side pool and saved to its folder."""
import asyncio
import itertools
import json
import math
import threading
import time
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
from src.ui.examples import G1_ELECTRIC_FW
from src.ui.explore_store import EXPLORE_FILE, EXPLORE_MAX_BYTES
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
    assert set(body) == {"options", "warning", "spoken"} and body["warning"] is None
    assert body["spoken"] == "Alternatives checked: 2 that close, 1 that do not."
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


def test_an_option_with_nan_is_left_out_of_the_answer_and_the_file(explore_client, monkeypatch):
    client, copy = explore_client
    monkeypatch.setattr(agent_service, "explore", lambda *_args: (_closing(saved=math.nan), _failing()))
    body = _explore(client, copy).json()
    assert body["options"]["alternatives"]["cards"] == [] and body["warning"] == SAVE_FAILED
    assert not (copy / EXPLORE_FILE).exists()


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
    return [record for record in caplog.records if "cannot be shown" in record.getMessage()]


@pytest.mark.parametrize("damage", DAMAGE.values(), ids=DAMAGE.keys())
def test_a_damaged_option_is_skipped_and_the_run_opens(explore_client, caplog, damage):
    client, copy = explore_client
    _write_alternatives(copy, [GOOD, damage, _failing().to_json()])
    for _ in range(3):
        panel = _options(client, copy)["alternatives"]
        assert len(panel["cards"]) == len(panel["others"]) == 1
    warnings = _skip_warnings(caplog)
    assert len(warnings) == 1 and EXPLORE_FILE in warnings[0].getMessage() and " 1 (" in warnings[0].getMessage()


# Not damage to a closure card: run_folder drops non-objects and the card shows no savings. A lone surrogate already
# breaks the run's record, as NaN in options.json does (preflight M4: out of scope).
CLOSURE_DAMAGE = {name: option for name, option in DAMAGE.items()
                  if name not in ("not_an_object", "text_saving", "huge_saving", "lone_surrogate")}


@pytest.mark.parametrize("damage", CLOSURE_DAMAGE.values(), ids=CLOSURE_DAMAGE.keys())
def test_a_damaged_closure_option_is_skipped_and_the_run_opens(explore_client, caplog, damage):
    client, copy = explore_client
    _write_closure(copy, [damage, GOOD])
    (copy / "sizing.json").unlink()  # a refusal: the verdict lists the closing options too
    panel = _options(client, copy)["closure"]
    assert len(panel["cards"]) == 1 and panel["heading"] == CLOSING_HEADING and panel["others"] == []
    assert len(_skip_warnings(caplog)) == 1
    fixes = client.get(f"/api/runs/{copy.name}").json()["summary"]["verdict"]["fixes"]
    assert "Endurance (h) 2 → 1.5" in fixes and not any("NaN" in fix or "Infinity" in fix for fix in fixes)


def test_nan_in_explore_json_is_skipped(explore_client):
    client, copy = explore_client
    text = json.dumps({"options": [GOOD, {**GOOD, "result": {**GOOD["result"], "mtow_kg": math.nan}},
                                   {**GOOD, "change": {**GOOD["change"],
                                                       "requirements": {"endurance_hours": math.nan}}}]})
    assert text.count("NaN") == 2
    (copy / EXPLORE_FILE).write_text(text)
    assert len(_options(client, copy)["alternatives"]["cards"]) == 1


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
    assert "MTOW − " in cards[0]["title"]  # ranked by saving; a later one may close and be heavier ("MTOW + ")
    assert all(": model estimate: MTOW " in card["title"] for card in cards)
    assert body["warning"] is None and _options(client, copy) == body["options"]

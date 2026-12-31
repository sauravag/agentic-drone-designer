"""POST /api/runs/{id}/rerun/draft, /rerun/review and /rerun: a finished run's inputs edited, reviewed as old -> new,
and exactly the reviewed change run on the design worker."""
import asyncio
import copy as copying
import itertools
import json
import shutil
import threading
from typing import Any, Final

import pytest

from src import pipeline
from src.api import routes_rerun
from src.api.jobs import MAX_QUEUED_JOBS
from src.api.routes_rerun import RERUN_NEEDS_DESIGN, RERUN_RUN_ACTIVE
from src.api.routes_runs import QUEUE_FULL_MESSAGE, UNKNOWN_RUN_MESSAGE
from src.api.run_service import INVALID_SHEET_MESSAGE, RunSpec
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings, TubeStock
from src.schemas.payload_catalog import payload_spec
from src.schemas.requirements import ARK_JETSON_PAB, HAND_LAUNCH_MTOW_CEILING_KG
from src.ui.agent_service import AgentRunView
from src.ui.depth_rules import DOCKER_HINT, NO_SITL_HINT, UNKNOWN_DEPTH_CAPTION
from src.ui.edit_change import LOCKED_FIELDS, LOCKED_REASON
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.kit_form import kit_form
from src.ui.presenters import HAND_LIMIT_FORM_TOLERANCE
from src.ui.run_folder import load_run_view
from tests.api_helpers import copy_run, edit_summary, job_events

WAIT_S: Final[float] = 10.0
_RUN_NUMBERS = itertools.count(1)
NO_EDITS = "'No edits' does not change anything in this design"
SMALL_BED = FabricationSettings(bed_width_m=0.5, bed_height_m=0.3)
STARTS = f'This starts a new design from "{G1_ELECTRIC_FW.mission_name}".'
PICKED = " You picked this from the options the app found."
PROPOSED = " The design chat proposed this."
AS_THOROUGH = " It is as thorough as the original (Quick)."
SAME_KIT = " It uses the original's laser kit settings."
EDITED_KIT = " It uses the laser kit settings you edited."
HOSTILE = "<img src=x onerror=alert(1)> *y*"


@pytest.fixture
def rerun_client(quick_run):
    """The quick run copied to a fresh id per test; yields (client, run_id). The runner is put back afterwards."""
    client, _run_id, run_dir = quick_run
    copy = copy_run(run_dir, f"20261223T{next(_RUN_NUMBERS):06d}Z-rerun")
    real = client.app.state.runner
    yield client, copy.name
    client.app.state.runner = real  # plain assignment: monkeypatch cannot undo Starlette's State


def _folder(client, run_id):
    return client.app.state.settings.outputs_root / run_id


def _change(label="Shorter", assumptions=None, knobs=None, **requirements) -> dict[str, Any]:
    return {"label": label, "requirements": requirements, "assumptions": assumptions or {}, "knobs": knobs or {}}


def _post(client, run_id, path, body):
    return client.post(f"/api/runs/{run_id}/{path}", json=body)


def _draft(client, run_id, source="manual", change=None):
    body = {"source": source} if change is None else {"source": source, "change": change}
    response = _post(client, run_id, "rerun/draft", body)
    assert response.status_code == 200, response.text
    return response.json()


def _review_body(draft, requirements=None, assumptions=None, knobs=None, kit=None) -> dict[str, Any]:
    """The draft's own sheet as the page posts it back, with the given edits."""
    sheet = copying.deepcopy(draft["sheet"])
    return {"source": draft["source"], "original": draft["change"],
            "requirements": {**sheet["requirements"], **(requirements or {})},
            "design_assumptions": {**sheet["design_assumptions"], **(assumptions or {})},
            "knobs": {**{k["key"]: k["value"] for k in draft["knobs"]}, **(knobs or {})},
            "kit": {**sheet["kit"], "values": {**sheet["kit"]["values"], **(kit or {})}}}


def _review(client, run_id, source="manual", change=None, **edits):
    return _post(client, run_id, "rerun/review", _review_body(_draft(client, run_id, source, change), **edits))


def _start(client, run_id, change, source="manual", **extra):
    """Run a change with the parent's own kit, unless another is given."""
    if "kit" not in extra:
        extra = {**extra, "kit": kit_form(load_run_view(_folder(client, run_id)).fabrication).model_dump(
            mode="json", by_alias=True)}
    return _post(client, run_id, "rerun", {"source": source, "change": change, **extra})


def _jobs(client):
    return client.get("/api/jobs").json()["jobs"]


def _recorder(client):
    """Swap in a runner that records its spec and ends at once."""
    seen: list[RunSpec] = []

    def runner(spec, _settings, _hooks):
        seen.append(spec)
        return AgentRunView("converged", run_id=None)

    client.app.state.runner = runner
    return seen


def _refused(response, *errors, message=INVALID_SHEET_MESSAGE):
    assert response.status_code == 422, response.text
    assert response.json() == {"error": "invalid", "message": message, "field_errors": list(errors)}


# ------------------------------------------------------------------------------------------------------- draft ---
def test_a_manual_draft_holds_the_runs_own_values(rerun_client):
    client, run_id = rerun_client
    draft = _draft(client, run_id)
    assert list(draft) == ["run_id", "source", "change", "run", "sheet", "knobs", "locked", "assumptions_note",
                           "kit_note", "depth", "review", "problems"]
    assert (draft["run_id"], draft["source"], draft["change"]) == (run_id, "manual", None)
    assert draft["sheet"] == draft["run"] and set(draft["run"]) == {"requirements", "design_assumptions", "kit"}
    assert draft["run"]["requirements"]["endurance_hours"] == 2.0
    assert draft["run"]["requirements"]["group_constraint"] == "auto"
    assert draft["run"]["kit"] == client.get("/api/schema").json()["fabrication"]["form"]["defaults"]
    assert (draft["knobs"], draft["review"], draft["problems"]) == ([], None, [])
    assert (draft["assumptions_note"], draft["kit_note"]) == (None, None)
    assert draft["locked"] == {name: LOCKED_REASON for name in LOCKED_FIELDS} and "mission_name" in draft["locked"]
    assert draft["depth"] == {"recorded": "quick", "text": "Quick", "problem": None}


def test_a_proposal_draft_comes_with_its_review(rerun_client):
    client, run_id = rerun_client
    change = _change("Fly shorter", endurance_hours=1.5)
    draft = _draft(client, run_id, "option", change)
    assert draft["review"]["rows"] == {"columns": ["Input", "This run", "New run"],
                                       "rows": [["Endurance (h)", "2", "1.5"]]}
    assert draft["review"]["caption"] == STARTS + PICKED + AS_THOROUGH + SAME_KIT
    assert draft["review"]["change"] == draft["change"] and draft["change"]["label"] == "Fly shorter"
    # H2: only the field the change moves differs from the run's own sheet
    assert draft["sheet"] == {**draft["run"],
                              "requirements": {**draft["run"]["requirements"], "endurance_hours": 1.5}}
    # posting the untouched sheet gives the same review, and the proposal exactly as it was
    assert _review(client, run_id, "option", change).json() == draft["review"]


def test_a_proposal_with_an_assumption_and_an_implied_value_shows_both(rerun_client):
    client, run_id = rerun_client
    spec = payload_spec("NextVision Starling")
    change = _change("Smaller camera", {"battery_reserve_fraction": 0.25}, payload_model="NextVision Starling")
    draft = _draft(client, run_id, "chat", change)
    sheet = draft["sheet"]
    assert sheet["design_assumptions"] == {**draft["run"]["design_assumptions"], "battery_reserve_fraction": 0.25}
    assert (sheet["requirements"]["payload_mass_kg"], sheet["requirements"]["payload_power_w"]) == (
        spec.mass_kg, spec.power_w)
    assert draft["review"]["caption"] == STARTS + PROPOSED + AS_THOROUGH + SAME_KIT
    assert _review(client, run_id, "chat", change).json() == draft["review"]


def test_a_knob_proposal_lists_its_knobs_with_bounds(rerun_client):
    client, run_id = rerun_client
    change = _change("Slimmer wing", knobs={"aspect_ratio": 14.0})
    draft = _draft(client, run_id, "chat", change)
    assert draft["knobs"] == [{"key": "aspect_ratio", "label": "Aspect ratio", "min": 4.0, "max": 25.0,
                               "run_value": 12.0, "value": 14.0}]
    assert draft["review"]["rows"]["rows"] == [["Aspect ratio", "12", "14"]]
    edited = _review(client, run_id, "chat", change, knobs={"aspect_ratio": 16}).json()
    assert edited["rows"]["rows"] == [["Aspect ratio", "12", "16"]]
    assert edited["change"]["label"] == "Slimmer wing (edited)"


@pytest.mark.parametrize("proposed", [14.0, 13.0])
def test_a_knob_the_critic_moved_says_the_default_and_where_the_run_ended(rerun_client, proposed):  # M5
    client, run_id = rerun_client
    edit_summary(_folder(client, run_id), final_overrides={"aspect_ratio": 14.0, "tail_volume_h": 0.6})
    draft = _draft(client, run_id, "chat", _change("Wing", knobs={"aspect_ratio": proposed}))
    assert draft["knobs"][0]["run_value"] == 12.0  # a re-run starts every knob at its default
    assert draft["review"]["rows"]["rows"] == [["Aspect ratio", "12 (default; this run ended at 14)",
                                                f"{proposed:g}"]]


def test_an_out_of_range_proposal_opens_the_sheet_with_its_problem(rerun_client):
    client, run_id = rerun_client
    draft = _draft(client, run_id, "chat", _change("Too long", endurance_hours=99.0))
    assert draft["review"] is None and draft["sheet"]["requirements"]["endurance_hours"] == 99.0
    assert draft["problems"] == ["Endurance (h): Input should be less than or equal to 48"]
    changed = _review(client, run_id, "chat", _change("Too long", endurance_hours=99.0),
                      requirements={"endurance_hours": 3}).json()  # opened, then put right
    assert changed["change"] == {**changed["change"], "label": "Too long (edited)"}
    assert changed["rows"]["rows"] == [["Endurance (h)", "2", "3"]]


def test_a_proposal_that_changes_nothing_says_so(rerun_client):
    client, run_id = rerun_client
    draft = _draft(client, run_id, "chat", _change(HOSTILE, endurance_hours=2.0))
    assert draft["review"] is None
    assert draft["problems"] == [f"'{HOSTILE}' does not change anything in this design"]  # verbatim, not escaped


def test_a_run_without_kit_settings_says_so(rerun_client):  # Review Focus 2
    client, run_id = rerun_client
    (_folder(client, run_id) / "fabrication.json").unlink()
    assert _draft(client, run_id)["kit_note"] == (
        "This run does not record its kit settings, so the defaults are shown.")
    _refused(_review(client, run_id), message=NO_EDITS)  # an untouched kit is no change
    unrecorded = ", as the original does not record its own."
    assert _review(client, run_id, requirements={"endurance_hours": 3}).json()["caption"] == (
        STARTS + AS_THOROUGH + " It uses the default laser kit settings" + unrecorded)
    edited = _review(client, run_id, kit={"bed_width_m": 500}).json()
    assert edited["caption"] == (
        STARTS + AS_THOROUGH + " It uses the default laser kit settings with your edits" + unrecorded)
    assert edited["rows"]["rows"] == [["Bed width (mm)", "600 (default, not recorded)", "500"]]


@pytest.mark.parametrize("content", [None, "{ damaged", '{"liion_power_cell_max_c_rate": -1}'])
def test_a_run_without_assumptions_says_so(rerun_client, content):
    """A 250 Wh/kg design must not be re-run at the default 200 without a word."""
    client, run_id = rerun_client
    path = _folder(client, run_id) / "assumptions.json"
    path.unlink()
    if content is not None:
        path.write_text(content)
    draft = _draft(client, run_id)
    assert draft["assumptions_note"] == (
        "This run does not record its design assumptions, so the defaults are shown.")
    assert draft["kit_note"] is None
    _refused(_review(client, run_id), message=NO_EDITS)
    unrecorded = ", as the original does not record its own."
    assert _review(client, run_id, requirements={"endurance_hours": 3}).json()["caption"] == (
        STARTS + AS_THOROUGH + " It uses the default design assumptions" + unrecorded + SAME_KIT)
    edited = _review(client, run_id, requirements={"endurance_hours": 3},
                     assumptions={"battery_reserve_fraction": 0.25}).json()
    assert edited["caption"] == (STARTS + AS_THOROUGH + " It uses the default design assumptions with the changes "
                                 "listed here" + unrecorded + SAME_KIT)
    assert edited["rows"]["rows"] == [["Endurance (h)", "2", "3"],
                                      ["Battery reserve", "0.2 (default, not recorded)", "0.25"]]
    assert client.get(f"/api/runs/{run_id}").json()["summary"]["assumptions_used"] == "Assumptions used: not recorded"


# ----------------------------------------------------------------------- a kit the form refuses, inherited as it is ---
def _record_kit(client, run_id, kit: FabricationSettings) -> None:
    (_folder(client, run_id) / "fabrication.json").write_text(kit.model_dump_json())


def _kit_with_name(name: str) -> FabricationSettings:
    first, *rest = DEFAULT_FABRICATION.sheets
    return DEFAULT_FABRICATION.model_copy(update={"sheets": (first.model_copy(update={"name": name}), *rest)})


@pytest.mark.parametrize("big", [
    DEFAULT_FABRICATION.model_copy(update={
        "tubes": tuple(TubeStock(od_m=(60 + i) / 1e4, id_m=0.004) for i in range(101))}), _kit_with_name("x" * 201),
    DEFAULT_FABRICATION.model_copy(update={"rods_m": tuple(0.003 + i * 1e-6 for i in range(200))})])
def test_a_kit_too_big_for_the_form_is_inherited_as_it_is(rerun_client, big):
    client, run_id = rerun_client
    _record_kit(client, run_id, big)
    draft = _draft(client, run_id, "chat", _change(endurance_hours=1.5))
    assert (draft["run"]["kit"], draft["sheet"]["kit"], draft["problems"]) == (None, None, [])
    assert draft["kit_note"] == ("This run's laser kit settings don't fit the form on this page, so they can't be "
                                 "edited here. The re-run uses them exactly as they are.")
    body = {"source": "chat", "original": draft["change"], "requirements": draft["sheet"]["requirements"],
            "design_assumptions": draft["sheet"]["design_assumptions"], "knobs": {}, "kit": None}
    review = _post(client, run_id, "rerun/review", body).json()
    assert review == draft["review"] and review["kit"] is None
    assert review["caption"] == STARTS + PROPOSED + AS_THOROUGH + SAME_KIT
    seen = _recorder(client)
    job_events(client, _start(client, run_id, review["change"], "chat", kit=review["kit"]).json()["job_id"])
    assert [spec.fabrication for spec in seen] == [big]


def test_an_old_stock_name_runs_untouched_and_is_checked_once_the_kit_is_edited(rerun_client):
    """The draft, the review and the re-run agree on it."""
    client, run_id = rerun_client
    old = _kit_with_name("=old")
    _record_kit(client, run_id, old)
    draft = _draft(client, run_id, "chat", _change(endurance_hours=1.5))
    assert draft["review"] is not None and draft["problems"] == []
    assert _post(client, run_id, "rerun/review", _review_body(draft)).json() == draft["review"]
    refused = "Laser kit: Sheet row 1: Name must not start with '='"
    _refused(_post(client, run_id, "rerun/review", _review_body(draft, kit={"bed_width_m": 500})), refused)
    seen = _recorder(client)
    edited = _review_body(draft, kit={"bed_width_m": 500})["kit"]
    _refused(_start(client, run_id, draft["review"]["change"], "chat", kit=edited), refused)
    job_events(client, _start(client, run_id, draft["review"]["change"], "chat",
                              kit=draft["review"]["kit"]).json()["job_id"])
    assert [spec.fabrication for spec in seen] == [old]


def test_a_review_without_a_kit_the_form_can_hold_is_refused_in_words(rerun_client):
    client, run_id = rerun_client
    body = {**_review_body(_draft(client, run_id), {"endurance_hours": 3}), "kit": None}
    _refused(_post(client, run_id, "rerun/review", body),
             message="The kit settings are missing: send the ones on the sheet.")


@pytest.mark.parametrize("name", ["  ", 'The "big" <b>one</b>'])
def test_the_caption_names_the_design_or_else_its_run(rerun_client, name):
    client, run_id = rerun_client
    path = _folder(client, run_id) / "requirements.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "mission_name": name}))
    caption = _review(client, run_id, requirements={"endurance_hours": 3}).json()["caption"]
    assert caption.startswith(f'This starts a new design from "{name.strip() or run_id}". ')


# ------------------------------------------------------------------------------------------------------ review ---
def test_review_lists_requirements_assumptions_knobs_and_kit(rerun_client):
    client, run_id = rerun_client
    body = _review(client, run_id, "chat", _change("Longer", knobs={"aspect_ratio": 14.0}, endurance_hours=3.0),
                   assumptions={"battery_reserve_fraction": 0.25}, kit={"bed_width_m": 500}).json()
    assert body["rows"]["rows"] == [["Endurance (h)", "2", "3"], ["Battery reserve", "0.2", "0.25"],
                                    ["Aspect ratio", "12", "14"], ["Bed width (mm)", "600", "500"]]
    assert body["change"]["label"] == "Longer (edited); kit settings changed"
    assert body["caption"] == STARTS + PROPOSED + AS_THOROUGH + EDITED_KIT


def test_a_manual_edit_is_labelled_by_what_it_changes(rerun_client):
    client, run_id = rerun_client
    body = _review(client, run_id, requirements={"endurance_hours": 3}).json()
    assert set(body) == {"rows", "caption", "change", "kit"} and body["change"]["label"] == "Endurance (h) 2 → 3"
    assert body["caption"] == STARTS + AS_THOROUGH + SAME_KIT  # the user's own edit has no one to name
    kit = _review(client, run_id, kit={"bed_width_m": 500}).json()
    assert kit["change"]["label"] == "Kit settings: Bed width (mm) 600 → 500"
    assert kit["rows"]["rows"] == [["Bed width (mm)", "600", "500"]]


def test_review_reports_every_problem_at_once(rerun_client):
    client, run_id = rerun_client
    response = _review(client, run_id, "chat", _change("Wing", knobs={"aspect_ratio": 14.0, "tail_volume_h": 0.6}),
                       requirements={"mission_name": "Other", "endurance_hours": None, "cruise_speed_ms": "18",
                                     "combat_radius_km": True, "hand_launch_max_mtow_kg": "heavy",
                                     "airframe_topology": "blimp", "service_ceiling_m": 20000, "launch_method": None,
                                     "bogus": 1},
                       assumptions={"battery_reserve_fraction": 0.9, "jetson_power_w": None},
                       knobs={"aspect_ratio": 30, "tail_volume_h": None}, kit={"bed_width_m": None})
    assert response.status_code == 422 and response.json()["message"] == INVALID_SHEET_MESSAGE
    assert sorted(response.json()["field_errors"]) == sorted([
        "bogus: not an input of the mission sheet",
        "Mission name: Can be changed only in a new design.",
        "Endurance (h): enter a number",
        "Launch: choose a value",
        "Cruise speed (m/s): Input should be a valid number",
        "Range: radius from base (km): Input should be a valid number",
        "Max take-off mass for a hand launch (kg): Input should be a valid number",
        "Airframe: Input should be 'fixed_wing', 'quadplane_vtol' or 'auto'",
        "Service ceiling (m): Input should be less than or equal to 10000",
        "Jetson power (W): enter a number",
        "Battery reserve (fraction): Input should be less than or equal to 0.4",
        "Aspect ratio: 30 is outside the allowed range 4-25",
        "Horizontal tail volume: enter a number",
        "Laser kit: Bed width (mm): enter a number"])


@pytest.mark.parametrize("value", [None, "auto-ish", 7])
def test_a_locked_field_gets_only_the_locked_message(rerun_client, value):
    client, run_id = rerun_client
    _refused(_review(client, run_id, requirements={"mission_name": value},
                     assumptions={"epp_panel_density_kg_m3": value}),
             "Mission name: Can be changed only in a new design.",
             "EPP panel density (kg/m³): Can be changed only in a new design.")


@pytest.mark.parametrize("value", [None, "auto"])
def test_a_fixed_size_class_cannot_go_back_to_auto(rerun_client, value):
    client, run_id = rerun_client
    path = _folder(client, run_id) / "requirements.json"
    # Group 2: the run is the wheeled g1 on a runway, which a stated Group 1 may not take (Task 18)
    path.write_text(json.dumps({**json.loads(path.read_text()), "group_constraint": 2}))
    _refused(_review(client, run_id, requirements={"group_constraint": value}),
             "Size class (US DoD group): Can be changed only in a new design.")


@pytest.mark.parametrize("value", [None, True, "2"])
def test_a_size_class_that_is_not_a_choice_is_refused(rerun_client, value):
    client, run_id = rerun_client
    words = "choose a value" if value is None else "Input should be 1, 2 or 3"
    _refused(_review(client, run_id, requirements={"group_constraint": value}), f"Size class (US DoD group): {words}")


@pytest.mark.parametrize("raw", ["NaN", "Infinity", "1" + "0" * 400])
def test_a_number_json_should_not_hold_is_a_field_error(rerun_client, raw):
    client, run_id = rerun_client
    body = json.dumps(_review_body(_draft(client, run_id), requirements={"hand_launch_max_mtow_kg": 12345.5}))
    response = client.post(f"/api/runs/{run_id}/rerun/review", content=body.replace("12345.5", raw),
                           headers={"content-type": "application/json"})
    assert response.status_code == 422
    assert [e.split(": ")[0] for e in response.json()["field_errors"]] == [
        "Max take-off mass for a hand launch (kg)"]


@pytest.mark.parametrize("part", ["requirements", "design_assumptions", "knobs", "kit"])
def test_a_value_the_sheet_left_out_is_blank_not_unchanged(rerun_client, part):
    client, run_id = rerun_client
    body = _review_body(_draft(client, run_id, "chat", _change("Wing", knobs={"aspect_ratio": 14.0})))
    key, label = {"requirements": ("endurance_hours", "Endurance (h)"), "knobs": ("aspect_ratio", "Aspect ratio"),
                  "design_assumptions": ("jetson_power_w", "Jetson power (W)"),
                  "kit": ("bed_width_m", "Laser kit: Bed width (mm)")}[part]
    del (body["kit"]["values"] if part == "kit" else body[part])[key]
    _refused(_post(client, run_id, "rerun/review", body), f"{label}: enter a number")


def test_a_rule_between_fields_is_said_only_when_its_own_fields_are_whole(rerun_client):
    client, run_id = rerun_client
    windy = {"design_wind_ms": 20}
    _refused(_review(client, run_id, requirements=windy),
             "Design headwind (m/s): must be below the cruise speed (18 m/s), or the aircraft could not make headway "
             "on the way out")
    # the run's cruise speed is not on this sheet, so it must not be quoted
    _refused(_review(client, run_id, requirements={**windy, "cruise_speed_ms": None}),
             "Cruise speed (m/s): enter a number")
    _refused(_review(client, run_id, requirements={"cruise_speed_ms": 0}, kit={"bed_width_m": 0}),
             "Cruise speed (m/s): Input should be greater than 8",
             "Laser kit: Bed width (mm): Input should be greater than 0")


def test_every_broken_rule_is_said_beside_blanks_and_the_kits(rerun_client):
    client, run_id = rerun_client
    body = _review_body(_draft(client, run_id), requirements={
        "endurance_hours": None, "design_wind_ms": 20, "takeoff_altitude_m": 600}, kit={"margin_m": 500})
    body["kit"]["tubes"][0] = {"OD (mm)": 5, "ID (mm)": 6}
    _refused(_post(client, run_id, "rerun/review", body),
             "Endurance (h): enter a number",
             "Design headwind (m/s): must be below the cruise speed (18 m/s), or the aircraft could not make headway "
             "on the way out",
             "Take-off altitude (m): must be below the service ceiling (500 m); both are above mean sea level",
             "Laser kit: Tube row 1: inner diameter must be below outer diameter",
             "Laser kit: Margin (mm): 500 leaves no usable bed: twice the margin must be below the bed's smaller side, "
             "Bed height (mm) 400")


def test_only_the_proposals_own_knobs_can_be_set(rerun_client):  # L14
    client, run_id = rerun_client
    _refused(_review(client, run_id, requirements={"endurance_hours": 3}, knobs={"aspect_ratio": 14}),
             "Aspect ratio: not part of this proposal")


@pytest.mark.parametrize("limit, value", [
    ("hand_launch_max_stall_speed_ms", 8.338),
    ("hand_launch_max_mtow_kg", HAND_LAUNCH_MTOW_CEILING_KG + HAND_LIMIT_FORM_TOLERANCE / 2)])  # over the bound as sent
def test_a_proposed_hand_limit_within_the_tolerance_is_the_runs_own(rerun_client, limit, value):
    """Shown, reviewed and run as the run's, before and after another edit."""
    client, run_id = rerun_client
    draft = _draft(client, run_id, "chat", _change(endurance_hours=1.5, **{limit: value}))
    assert draft["problems"] == [] and draft["sheet"]["requirements"][limit] == draft["run"]["requirements"][limit]
    assert draft["review"]["rows"]["rows"] == [["Endurance (h)", "2", "1.5"]]
    assert draft["review"]["change"]["requirements"][limit] is None
    unedited = _post(client, run_id, "rerun/review", _review_body(draft)).json()
    assert unedited == draft["review"] and unedited["change"]["label"] == "Shorter"
    edited = _post(client, run_id, "rerun/review", _review_body(draft, {"cruise_speed_ms": 19.0})).json()
    assert [row[0] for row in edited["rows"]["rows"]] == ["Endurance (h)", "Cruise speed (m/s)"]
    assert edited["change"]["requirements"][limit] is None


def test_a_proposal_of_only_such_a_limit_changes_nothing(rerun_client):
    client, run_id = rerun_client
    draft = _draft(client, run_id, "chat", _change("Same", hand_launch_max_stall_speed_ms=8.338))
    assert draft["review"] is None and draft["sheet"] == draft["run"]
    assert draft["problems"] == ["'Same' does not change anything in this design"]


def test_a_proposed_hand_limit_beyond_the_tolerance_is_a_change(rerun_client):
    client, run_id = rerun_client
    draft = _draft(client, run_id, "chat", _change(hand_launch_max_stall_speed_ms=8.339))
    assert draft["sheet"]["requirements"]["hand_launch_max_stall_speed_ms"] == 8.339
    assert [row[1:] for row in draft["review"]["rows"]["rows"]] == [["8.33", "8.339"]]


def test_no_change_is_422_in_streamlits_words(rerun_client):
    client, run_id = rerun_client
    body = _review(client, run_id).json()  # _review posts the draft's own sheet back, with any edits given
    assert body["message"] == NO_EDITS and body["field_errors"] == []


def test_a_knob_set_back_to_its_default_is_no_change(rerun_client):
    client, run_id = rerun_client
    response = _review(client, run_id, "chat", _change("Wing", knobs={"aspect_ratio": 14.0}),
                       knobs={"aspect_ratio": 12})
    _refused(response, message="'Wing (edited)' does not change anything in this design")


def test_an_edited_mass_on_a_named_payload_says_what_sizing_books(rerun_client):  # H3
    client, run_id = rerun_client
    body = _review(client, run_id, requirements={"payload_mass_kg": 0.9}).json()
    spec = payload_spec(G1_ELECTRIC_FW.payload_model)
    assert body["caption"] == (
        STARTS + AS_THOROUGH + SAME_KIT + f" {spec.name} is always sized at its datasheet {spec.mass_kg:g} kg and "
        f"{spec.power_w:g} W, not at the values on the sheet; choose Custom payload to use your own.")
    assert body["change"]["requirements"]["payload_mass_kg"] == 0.9
    custom = _review(client, run_id, requirements={"payload_mass_kg": 0.9, "payload_model": "custom"}).json()
    assert "datasheet" not in custom["caption"]


def test_the_sheet_wins_over_implied_values(rerun_client):  # Review Focus 1
    client, run_id = rerun_client
    path = _folder(client, run_id) / "requirements.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "flight_controller": ARK_JETSON_PAB}))
    body = _review(client, run_id, requirements={"flight_controller": "cube_orange_plus"}).json()
    assert body["change"]["requirements"]["companion_computer"] is False  # the sheet shows no Jetson


# ------------------------------------------------------------------------------------------------------ re-run ---
def test_the_reviewed_change_runs_with_live_stages(rerun_client):
    client, run_id = rerun_client
    review = _review(client, run_id, "chat", _change("Fly shorter", endurance_hours=1.5), kit={"bed_width_m": 500})
    change, kit = review.json()["change"], review.json()["kit"]
    assert kit["values"]["bed_width_m"] == 500
    response = _start(client, run_id, change, "chat", kit=kit)
    assert response.status_code == 202 and set(response.json()) == {"job_id", "clarification"}
    assert response.json()["clarification"] is None
    events = job_events(client, response.json()["job_id"])
    kinds = [kind for kind, _ in events]
    assert kinds[:2] == ["queued", "started"] and "step" in kinds and kinds[-1] == "done"
    stages = [data for kind, data in events if kind == "stage"]
    assert stages[0]["name"] == "requirements.json"
    assert any(s["name"] == "sizing.json" and s["card"] for s in stages)
    child = _folder(client, events[-1][1]["run_id"])
    assert json.loads((child / "origin.json").read_text()) == {"kind": "rerun", "parent_run_id": run_id}
    lineage = json.loads((child / "run_summary.json").read_text())["lineage"]
    assert lineage == {"parent_run_id": run_id, "change_set": change, "change_source": "chat",
                       "fabrication_changes": ["bed_width_m"]}
    parent, new = load_run_view(_folder(client, run_id)), load_run_view(child)
    assert new.requirements == parent.requirements.model_copy(update={"endurance_hours": 1.5})
    assert new.design_assumptions == parent.design_assumptions
    assert new.fabrication == DEFAULT_FABRICATION.model_copy(update={"bed_width_m": 0.5})
    assert client.get(f"/api/runs/{child.name}").json()["lineage"] == {
        "text": f"Endurance (h) 2 → 1.5; kit settings changed (from run {run_id}, chat)", "parent_run_id": run_id}


def test_a_kit_only_change_runs(rerun_client):
    client, run_id = rerun_client
    draft = _draft(client, run_id)
    body = _review_body(draft, kit={"bed_width_m": 500})
    change = _post(client, run_id, "rerun/review", body).json()["change"]
    job = _start(client, run_id, change, kit=body["kit"]).json()["job_id"]
    child = load_run_view(_folder(client, job_events(client, job)[-1][1]["run_id"]))
    assert child.fabrication.bed_width_m == 0.5
    assert child.requirements == load_run_view(_folder(client, run_id)).requirements
    assert child.lineage.change_set.label == "Kit settings: Bed width (mm) 600 → 500"


def test_the_parents_kit_settings_are_inherited(rerun_client):
    client, run_id = rerun_client
    exact = SMALL_BED.model_copy(update={"kerf_m": 0.000123456789012345})  # more digits than the form shows
    (_folder(client, run_id) / "fabrication.json").write_text(exact.model_dump_json())
    seen = _recorder(client)
    change = _review(client, run_id, requirements={"endurance_hours": 3}).json()["change"]
    untouched = _draft(client, run_id)["sheet"]["kit"]
    assert untouched["values"]["bed_width_m"] == 500
    job_events(client, _start(client, run_id, change, kit=untouched).json()["job_id"])
    assert [spec.fabrication for spec in seen] == [exact]


@pytest.mark.parametrize("extra", [{}, {"kit": None}])
def test_a_rerun_without_its_kit_is_refused_in_words(rerun_client, extra):
    """The review's label may say the kit changed, so running the parent's instead would break the promise."""
    client, run_id = rerun_client
    seen = _recorder(client)
    review = _review(client, run_id, requirements={"endurance_hours": 3}, kit={"bed_width_m": 500}).json()
    assert review["change"]["label"].endswith("; kit settings changed")
    _refused(_post(client, run_id, "rerun", {"source": "manual", "change": review["change"], **extra}),
             message="The kit settings are missing: send the ones the review returned.")
    assert _jobs(client) == [] and seen == []


def test_the_spec_is_the_reviewed_change_applied(rerun_client):
    client, run_id = rerun_client
    seen = _recorder(client)
    change = _review(client, run_id, "option", _change("Wing", {"battery_reserve_fraction": 0.25},
                                                       {"aspect_ratio": 14.0}, endurance_hours=3)).json()["change"]
    job_events(client, _start(client, run_id, change, "option").json()["job_id"])
    spec = seen[0]
    assert spec.rerun is not None and spec.rerun.source == "option" and spec.rerun.view.run_id == run_id
    assert spec.rerun.change.model_dump(mode="json") == change
    assert spec.requirements.endurance_hours == 3 and spec.design_assumptions.battery_reserve_fraction == 0.25
    assert (spec.with_aero_cad, spec.with_sitl, spec.parse_notes) == (False, False, ())
    assert spec.origin.model_dump() == {"kind": "rerun", "parent_run_id": run_id}


@pytest.mark.parametrize("change, errors", [
    (_change("x", endurance_hours=99), ["Endurance (h): Input should be less than or equal to 48"]),
    (_change("x", {"battery_reserve_fraction": 0.9}, {"aspect_ratio": 99}, payload_model="nope", endurance_hours=0),
     ["Endurance (h): Input should be greater than 0.1",
      "Payload: unknown payload model 'nope': choose a catalogue payload or 'custom'",
      "Battery reserve (fraction): Input should be less than or equal to 0.4",
      "Aspect ratio: 99 is outside the allowed range 4-25"]),
    (_change("x", design_wind_ms=30), ["Design headwind (m/s): must be below the cruise speed (18 m/s), or the "
                                       "aircraft could not make headway on the way out"]),
])
def test_a_hand_written_change_is_checked_before_the_queue(rerun_client, change, errors):  # M3
    client, run_id = rerun_client
    seen = _recorder(client)
    _refused(_start(client, run_id, change), *errors)
    assert _jobs(client) == [] and seen == []


@pytest.mark.parametrize("change", [
    _change("x", endurance_hours="3"), _change("x", endurance_hours=True), _change("x", mission_name="Other"),
    _change("x", group_constraint=True), _change("x", {"epp_panel_density_kg_m3": 50}), _change(""),
    _change("x", knobs={"gust_rating_ms": 5}), {"label": "x", "requirements": {"endurance_hours": 3}}])
@pytest.mark.parametrize("path", ["rerun", "rerun/draft"])
def test_a_hand_written_change_of_the_wrong_shape_is_422(rerun_client, path, change):
    client, run_id = rerun_client
    seen = _recorder(client)
    response = _post(client, run_id, path, {"source": "chat", "change": change})
    assert response.status_code == 422 and response.json()["field_errors"]
    assert _jobs(client) == [] and seen == []


def test_a_hand_written_change_of_nothing_or_a_bad_kit_is_422(rerun_client):
    client, run_id = rerun_client
    seen = _recorder(client)
    kit = _draft(client, run_id)["run"]["kit"]
    _refused(_start(client, run_id, _change(HOSTILE, endurance_hours=2.0), kit=kit),
             message=f"'{HOSTILE}' does not change anything in this design")
    bad = {**kit, "values": {**kit["values"], "bed_width_m": None}}
    _refused(_start(client, run_id, _change("x", endurance_hours=99), kit=bad),
             "Endurance (h): Input should be less than or equal to 48", "Laser kit: Bed width (mm): enter a number")
    assert _jobs(client) == [] and seen == []


# ------------------------------------------------------------------------------------------------------- depth ---
@pytest.mark.parametrize("aero, stages, recorded, text, hint", [
    (False, {"aero_cad": True, "sitl": True}, "full", "Full", DOCKER_HINT),
    (False, {"aero_cad": True, "sitl": False}, "full_no_flight", "Full, no flight", DOCKER_HINT),
    (True, {"aero_cad": True, "sitl": True}, "full", "Full", NO_SITL_HINT)])
def test_a_depth_this_machine_lacks_blocks_the_rerun(rerun_client, monkeypatch, aero, stages, recorded, text, hint):
    client, run_id = rerun_client
    monkeypatch.setattr(pipeline, "aero_cad_available", lambda: aero)
    monkeypatch.setattr(pipeline, "sitl_available", lambda: False)
    edit_summary(_folder(client, run_id), run_stages=stages)
    seen = _recorder(client)
    draft = _draft(client, run_id, "chat", _change(endurance_hours=1.5))
    assert draft["depth"] == {"recorded": recorded, "text": text, "problem": hint}
    assert draft["review"] is not None and draft["problems"] == []  # M6: it blocks only Re-run
    review = _review(client, run_id, "chat", _change(endurance_hours=1.5))
    assert review.status_code == 200
    response = _start(client, run_id, review.json()["change"], "chat")
    assert response.status_code == 409
    assert response.json() == {"error": "not_started", "message": hint, "field_errors": []}
    assert _jobs(client) == [] and seen == []


def test_an_unknown_depth_must_be_chosen(rerun_client, monkeypatch):
    client, run_id = rerun_client
    edit_summary(_folder(client, run_id), run_stages=None)
    monkeypatch.setattr(pipeline, "aero_cad_available", lambda: True)
    monkeypatch.setattr(pipeline, "sitl_available", lambda: False)
    seen = _recorder(client)
    assert _draft(client, run_id)["depth"] == {"recorded": None, "text": UNKNOWN_DEPTH_CAPTION, "problem": None}
    review = _review(client, run_id, requirements={"endurance_hours": 3}).json()
    assert review["caption"] == STARTS + SAME_KIT  # the page says the depth the user chose
    _refused(_start(client, run_id, review["change"]), message="Choose how thorough the re-run should be.")
    assert _start(client, run_id, review["change"], depth="full").json()["message"] == NO_SITL_HINT
    assert seen == []
    job_events(client, _start(client, run_id, review["change"], depth="full_no_flight").json()["job_id"])
    assert (seen[0].with_aero_cad, seen[0].with_sitl) == (True, False)


def test_a_recorded_depth_is_kept(rerun_client, monkeypatch):  # L12
    client, run_id = rerun_client
    monkeypatch.setattr(pipeline, "aero_cad_available", lambda: True)
    seen = _recorder(client)
    change = _change(endurance_hours=1.5)
    _refused(_start(client, run_id, change, depth="full_no_flight"),
             message="This run's depth is Quick, and a re-run keeps it.")
    assert seen == []
    job_events(client, _start(client, run_id, change, depth="quick").json()["job_id"])
    assert (seen[0].with_aero_cad, seen[0].with_sitl) == (False, False)


# --------------------------------------------------------------------------------------------------- refusals ---
def _hold_the_worker(client):
    """A runner that blocks the design worker until `release` is set."""
    entered, release = threading.Event(), threading.Event()

    def runner(_spec, _settings, _hooks):
        entered.set()
        assert release.wait(WAIT_S)
        return AgentRunView("converged", run_id=None)

    client.app.state.runner = runner
    return entered, release


@pytest.mark.parametrize("case", ["unknown", "deleted", "active", "interrupted", "queue_full", "bad_source",
                                  "extra_key"])
def test_refusals(rerun_client, monkeypatch, case):
    client, run_id = rerun_client
    change = _review(client, run_id, requirements={"endurance_hours": 3}).json()["change"]
    draft = _draft(client, run_id)
    bodies = {"rerun/draft": {"source": "manual"}, "rerun/review": _review_body(draft, {"endurance_hours": 3}),
              "rerun": {"source": "manual", "change": change, "kit": draft["run"]["kit"]}}
    expected = (422, "invalid", "The request is not valid.")
    release = None
    if case == "unknown":
        run_id, expected = "20261223T999999Z-nope", (404, "not_found", UNKNOWN_RUN_MESSAGE)
    elif case == "deleted":
        shutil.rmtree(_folder(client, run_id))
        expected = (404, "not_found", UNKNOWN_RUN_MESSAGE)
    elif case == "active":
        monkeypatch.setattr(client.app.state.jobs, "active_run_id", lambda: run_id)
        expected = (409, "busy", RERUN_RUN_ACTIVE)
    elif case == "interrupted":
        (_folder(client, run_id) / "run_summary.json").unlink()
        expected = (409, "not_started", RERUN_NEEDS_DESIGN)
    elif case == "queue_full":
        entered, release = _hold_the_worker(client)
        assert _post(client, run_id, "rerun", bodies["rerun"]).status_code == 202 and entered.wait(WAIT_S)
        for _ in range(MAX_QUEUED_JOBS):
            assert _post(client, run_id, "rerun", bodies["rerun"]).status_code == 202
        assert _post(client, run_id, "rerun/review", bodies.pop("rerun/review")).status_code == 200  # still open
        assert _post(client, run_id, "rerun/draft", bodies.pop("rerun/draft")).status_code == 200
        expected = (409, "busy", QUEUE_FULL_MESSAGE)
    else:
        extra = {"source": "form"} if case == "bad_source" else {"surprise": 1}
        bodies = {path: {**body, **extra} for path, body in bodies.items()}
    waiting = [job["job_id"] for job in _jobs(client)]
    try:
        for path, body in bodies.items():
            response = _post(client, run_id, path, body)
            assert (response.status_code, response.json()["error"], response.json()["message"]) == expected, path
        assert [job["job_id"] for job in _jobs(client)] == waiting
    finally:
        if release is not None:
            release.set()
            for job_id in waiting:
                job_events(client, job_id)


@pytest.mark.parametrize("body", [{"source": "option"}, {"source": "chat"},
                                  {"source": "manual", "change": _change(endurance_hours=3)}])
def test_a_proposal_needs_its_change_and_an_edit_has_none(rerun_client, body):
    client, run_id = rerun_client
    assert _post(client, run_id, "rerun/draft", body).status_code == 422
    review = _review_body(_draft(client, run_id), {"endurance_hours": 3})
    crossed = {**review, "source": body["source"], "original": body.get("change")}
    assert _post(client, run_id, "rerun/review", crossed).status_code == 422
    assert _post(client, run_id, "rerun/review", review).status_code == 200


def test_a_rerun_waits_for_the_design_in_progress(rerun_client):
    client, run_id = rerun_client
    entered, release = _hold_the_worker(client)
    change = _change(endurance_hours=3)
    try:
        first = _start(client, run_id, change, "chat").json()["job_id"]
        assert entered.wait(WAIT_S)
        second = _start(client, run_id, change, "chat").json()["job_id"]
        assert [(job["state"], job["mission_name"]) for job in _jobs(client)] == [
            ("running", G1_ELECTRIC_FW.mission_name), ("queued", G1_ELECTRIC_FW.mission_name)]
    finally:
        release.set()
    assert job_events(client, second)[0] == ("queued", {"position": 1})
    assert job_events(client, first)[0] == ("queued", {"position": 0})


def test_a_queued_rerun_survives_its_parent_being_deleted(rerun_client):
    client, run_id = rerun_client
    real = client.app.state.runner
    entered, release = _hold_the_worker(client)
    try:
        _start(client, run_id, _change(endurance_hours=3), "chat")
        assert entered.wait(WAIT_S)
        client.app.state.runner = real
        job_id = _start(client, run_id, _change(endurance_hours=1.5), "chat").json()["job_id"]
        shutil.rmtree(_folder(client, run_id))
    finally:
        release.set()
    done = job_events(client, job_id)[-1]
    assert done[0] == "done"
    assert load_run_view(_folder(client, done[1]["run_id"])).requirements.endurance_hours == 1.5


@pytest.mark.parametrize("path", ["rerun/draft", "rerun/review", "rerun"])
def test_the_run_is_not_loaded_on_the_event_loop(rerun_client, monkeypatch, path):
    client, run_id = rerun_client
    _recorder(client)
    bodies = {"rerun/draft": {"source": "manual"},
              "rerun/review": _review_body(_draft(client, run_id), {"endurance_hours": 3}),
              "rerun": {"source": "chat", "change": _change(endurance_hours=3),
                        "kit": _draft(client, run_id)["run"]["kit"]}}
    on_loop, real = [], routes_rerun.load_finished_run

    def watched(*args):
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:
            on_loop.append(False)
        return real(*args)

    monkeypatch.setattr(routes_rerun, "load_finished_run", watched)
    assert _post(client, run_id, path, bodies[path]).status_code in (200, 202) and on_loop == [False]


def test_a_cross_site_post_is_refused(rerun_client):
    client, run_id = rerun_client
    for path in ("rerun/draft", "rerun/review", "rerun"):
        response = client.post(f"/api/runs/{run_id}/{path}", json={"source": "manual"},
                               headers={"origin": "http://evil.example"})
        assert response.status_code == 403, path

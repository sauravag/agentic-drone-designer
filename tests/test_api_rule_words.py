"""The rules between sheet fields, as the web says them: on a field of the sheet, in the sheet's labels and choices, the
same for a new run and a re-run."""
import itertools
import re

import pytest

from src.api.errors import ApiError
from src.api.rerun_service import change_problems
from src.api.run_service import RunRequest, build_spec
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.ui import form_choices
from src.ui.agent_service import AgentRunView
from src.ui.edit_change import sheet_change
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.plain_labels import FIELD_LABELS
from src.ui.presenters import form_defaults

SHEET = form_defaults(G1_ELECTRIC_FW)
INTERNAL = re.compile(r"\w_\w|=|True|False|Value error|'")  # field names, assignments, Python words, quoted values
LAUNCH = {"launch_method": "hand", "runway_available": False}


def _new_run(**edits) -> list[str]:
    try:
        build_spec(RunRequest(requirements={**SHEET, **edits}, depth="quick"), False, False)
    except ApiError as exc:
        return list(exc.field_errors)
    return []


def _rerun(**edits) -> list[str]:
    view = AgentRunView("converged", run_id="r1", requirements=G1_ELECTRIC_FW)
    change = sheet_change(view, {**SHEET, **edits}, DEFAULT_ASSUMPTIONS.model_dump(), {})
    return change_problems(view, change)


FLYING_WING_WORDS = ("Airframe layout: Flying wing is not available yet for fixed-wing; choose Pod-and-boom tractor or "
                     "Single-boom V-tail pusher")


@pytest.mark.parametrize("edits, words", [
    ({"design_wind_ms": 20}, "Design headwind (m/s): must be below the cruise speed (18 m/s), or the aircraft "
                             "could not make headway on the way out"),
    ({"takeoff_altitude_m": 600}, "Take-off altitude (m): must be below the service ceiling (500 m); both are "
                                  "above mean sea level"),
    ({"airframe_topology": "quadplane_vtol", "launch_method": "hand"},
     "Launch: a quadplane takes off vertically, so choose auto"),
    ({"launch_method": "runway", "runway_available": False},
     "Launch: a runway take-off needs Runway available ticked; without a runway a fixed-wing needs hand launch"),
    ({"airframe_topology": "fixed_wing", "runway_available": False},
     "Launch: a fixed-wing without a runway needs hand launch (or choose quadplane as the Airframe)"),
    ({"wing_material": "epp"}, "Wing material: EPP foam is for hand-launched fixed-wings, so choose hand launch as the "
                               "Launch"),
    ({**LAUNCH, "airframe_layout": "flying_wing"}, FLYING_WING_WORDS),
])
def test_each_rule_names_a_field_and_its_choices(edits, words):
    assert _new_run(**edits) == [words] and _rerun(**edits) == [words]


CEILING_WORDS = "Take-off altitude (m): must be below the service ceiling ({} m); both are above mean sea level"
WIND_WORDS = "Design headwind (m/s): must be below the cruise speed (18 m/s), or the aircraft could not make headway " \
             "on the way out"


EPP_HAND_WORDS = "Wing material: EPP foam is for hand-launched fixed-wings, so choose hand launch as the Launch"
EPP_LAYOUT_WORDS = ("Wing material: EPP foam is not available yet for this airframe layout; choose Pod-and-boom "
                    "tractor or Single-boom V-tail pusher")
RUNWAY_WORDS = ("Launch: a runway take-off needs Runway available ticked; without a runway a fixed-wing needs hand "
                "launch")


@pytest.mark.parametrize("edits, words", [
    ({"design_wind_ms": 20, "takeoff_altitude_m": 600}, [WIND_WORDS, CEILING_WORDS.format(500)]),
    ({**LAUNCH, "wing_material": "epp", "airframe_layout": "flying_wing"}, [FLYING_WING_WORDS, EPP_LAYOUT_WORDS]),
    ({"design_wind_ms": 20, "launch_method": "runway", "runway_available": False, "wing_material": "epp"},
     [WIND_WORDS, RUNWAY_WORDS, EPP_HAND_WORDS]),
])
def test_every_broken_rule_is_said_at_once(edits, words):
    assert _new_run(**edits) == words and _rerun(**edits) == words


def test_a_rule_waits_only_for_the_values_it_reads():
    """A blank or unreadable value stops the rules that read it, and no other."""
    edits = {"endurance_hours": None, "design_wind_ms": 20, "takeoff_altitude_m": 600, "service_ceiling_m": "high"}
    errors = _new_run(**edits)
    assert [e.partition(": ")[0] for e in errors] == ["Endurance (h)", "Service ceiling (m)", "Design headwind (m/s)"]
    assert errors[-1] == WIND_WORDS
    # a hand limit that is no number is refused before the form is read, and must not hide the rest
    errors = _new_run(hand_launch_max_mtow_kg="heavy", endurance_hours=99, design_wind_ms=20)
    assert errors == ["Max take-off mass for a hand launch (kg): Input should be a number",
                      "Endurance (h): Input should be less than or equal to 48", WIND_WORDS]


@pytest.mark.parametrize("edits, field", [
    ({"cruise_speed_ms": 0}, "Cruise speed (m/s)"),  # the reference's 5 m/s headwind is fine
    ({"design_wind_ms": 99}, "Design headwind (m/s)"),
    ({"service_ceiling_m": 0}, "Service ceiling (m)"),
    ({"takeoff_altitude_m": 9999}, "Take-off altitude (m)"),
])
def test_a_rule_waits_for_a_number_outside_its_own_range(edits, field):
    for errors in (_new_run(**edits), _rerun(**edits)):
        assert [error.partition(": Input should be ")[0] for error in errors] == [field]


def test_a_number_outside_its_range_holds_back_only_its_own_rules():
    edits = {"cruise_speed_ms": 0, "takeoff_altitude_m": 600}
    for errors in (_new_run(**edits), _rerun(**edits)):
        assert len(errors) == 2 and errors[0].startswith("Cruise speed (m/s): Input should be ")
        assert errors[1] == CEILING_WORDS.format(500)


def test_a_launch_left_out_by_an_older_client_is_read_as_the_schema_reads_it():
    sheet = {name: value for name, value in SHEET.items() if name != "launch_method"}
    old = {**sheet, "airframe_topology": "fixed_wing", "runway_available": False, "design_wind_ms": 20}
    with pytest.raises(ApiError) as refused:
        build_spec(RunRequest(requirements=old, depth="quick"), False, False)
    assert list(refused.value.field_errors) == [WIND_WORDS]  # it means a hand launch, so the launch is fine


def test_a_value_left_out_is_worded_as_the_default_the_rule_used():
    """A hand-written POST may leave out a field that has a default."""
    sheet = {name: value for name, value in SHEET.items() if name != "service_ceiling_m"}
    with pytest.raises(ApiError) as refused:
        build_spec(RunRequest(requirements={**sheet, "takeoff_altitude_m": 3500}, depth="quick"), False, False)
    assert list(refused.value.field_errors) == [CEILING_WORDS.format(3000)]


@pytest.mark.parametrize("edits, words", [
    ({"cruise_speed_ms": "18", "design_wind_ms": "20"}, WIND_WORDS),
    ({"service_ceiling_m": "500", "takeoff_altitude_m": "600"}, CEILING_WORDS.format(500)),
])
def test_a_number_sent_as_text_is_worded_as_the_number(edits, words):
    assert _new_run(**edits) == [words]


def test_no_choice_on_the_sheet_shows_an_internal_name():
    """Every combination of the choices the rules read, so a new or reworded rule cannot slip through."""
    layouts = ("pod_boom_tractor", "single_boom_vtail_pusher", "twin_boom_htail_pusher", "flying_wing")
    refused = 0
    for topology, launch, runway, material, layout in itertools.product(
            form_choices.AIRFRAMES, form_choices.LAUNCHES, (True, False), ("built_up", "epp"), layouts):
        edits = {"airframe_topology": topology, "launch_method": launch, "runway_available": runway,
                 "wing_material": material, "airframe_layout": layout}
        errors = _new_run(**edits)
        assert _rerun(**edits) == errors, edits
        for error in errors:
            refused += 1
            assert not INTERNAL.search(error), (edits, error)
            assert any(error.startswith(f"{label}: ") for label in FIELD_LABELS.values()), (edits, error)
    assert refused > 50


def test_an_unknown_rule_still_reaches_the_user():
    from src.api.rule_words import worded_rule
    assert worded_rule("something new", SHEET) is None

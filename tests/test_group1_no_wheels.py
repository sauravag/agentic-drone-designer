"""Group 1 has no wheels (user decision 2026-12-30: "Group 1 should be built only in the no landing gear
configuration"; Task 18). A Group 1 aircraft is hand-launched and lands on its belly, so a stated Group 1 may not take
off from a runway: the requirements refuse it in one sentence, every picker (form, API, web sheet, agent) follows, and
no preset offers the wheeled G1. Wheels stay for Group 2 and 3. The wheeled g1 stays a test input only: it states no
size class, so the rule (which reads the stated class) leaves it buildable."""
from typing import Any, Final

import pytest
from pydantic import ValidationError

from src.agent.agent_schemas import RequirementsDraft
from src.agent.parsing import _airframe_fields
from src.api import schema_payload
from src.api.errors import ApiError
from src.api.rule_words import worded_rule
from src.api.run_service import RunRequest, build_spec
from src.schemas.requirements import OperationalRequirements, broken_rules, group1_takes_off_from_a_runway
from src.tools.sizing.topology import resolved_launch_method
from src.ui import examples
from src.ui.examples import EXAMPLE_MISSIONS, G1_HAND_LAUNCH
from src.ui.field_help import FIELD_HELP, GROUP1_RUNWAY_CAPTION
from src.ui.presenters import form_defaults
from tests.reference_designs import G1_ELECTRIC_FW

REFUSED: Final[str] = "a Group 1 aircraft cannot take off from a runway"
SHEET: Final[dict[str, Any]] = form_defaults(G1_HAND_LAUNCH)
SHEET_WORDS: Final[str] = (
    "Launch: Group 1 aircraft are hand-launched and land on their belly, with no landing gear, so not from a runway; "
    "choose hand launch as the Launch, or Group 2 or Group 3 as the Size class (US DoD group) for a runway take-off")
VTAIL: Final[str] = "single_boom_vtail_pusher"


def _with(**changes: object) -> OperationalRequirements:
    return OperationalRequirements(**{**G1_ELECTRIC_FW.model_dump(), **changes})


# (topology, launch, runway): every way a fixed-wing takes off from a runway (auto with a runway resolves to one)
RUNWAY_TAKE_OFFS: Final[list[tuple[str, str, bool]]] = [
    ("fixed_wing", "runway", True), ("auto", "runway", True), ("auto", "auto", True), ("fixed_wing", "auto", True)]


@pytest.mark.parametrize("topology, launch, runway", RUNWAY_TAKE_OFFS)
def test_a_stated_group_1_is_refused_a_runway_take_off(topology: str, launch: str, runway: bool) -> None:
    with pytest.raises(ValidationError, match=REFUSED):
        _with(group_constraint=1, airframe_topology=topology, launch_method=launch, runway_available=runway)


@pytest.mark.parametrize("group", [2, 3])
@pytest.mark.parametrize("topology, launch, runway", RUNWAY_TAKE_OFFS)
def test_wheels_stay_for_group_2_and_3(group: int, topology: str, launch: str, runway: bool) -> None:
    req = _with(group_constraint=group, airframe_topology=topology, launch_method=launch, runway_available=runway)
    assert resolved_launch_method(req) == "runway"


@pytest.mark.parametrize("changes", [
    {"launch_method": "hand", "runway_available": False},
    {"launch_method": "hand", "runway_available": True},  # a runway nearby does not matter to a thrown aircraft
    {"airframe_topology": "quadplane_vtol", "runway_available": True},  # vertical: no landing gear
    {"runway_available": False},  # auto without a runway: a vertical quadplane
    {"airframe_layout": VTAIL, "runway_available": True},  # auto on a V-tail pusher is thrown
])
def test_a_group_1_launched_by_hand_or_vertically_is_accepted(changes: dict[str, object]) -> None:
    req = _with(group_constraint=1, **changes)
    assert req.group_constraint == 1 and resolved_launch_method(req) != "runway"


def test_the_refusal_says_why_and_which_field_to_change() -> None:
    values = {**G1_ELECTRIC_FW.model_dump(), "group_constraint": 1}
    message, = [m for m in broken_rules(values) if REFUSED in m]
    assert "hand-launched" in message and "belly" in message and "no landing gear" in message
    assert "launch_method='hand'" in message and "group_constraint=2 or 3" in message


def test_the_tests_wheeled_g1_states_no_size_class_so_it_still_builds() -> None:
    assert G1_ELECTRIC_FW.group_constraint is None and resolved_launch_method(G1_ELECTRIC_FW) == "runway"
    assert not group1_takes_off_from_a_runway(G1_ELECTRIC_FW.model_dump())


def test_the_web_puts_it_on_the_launch_in_the_sheets_words() -> None:
    on_a_runway = {**SHEET, "group_constraint": 1, "launch_method": "runway", "runway_available": True}
    with pytest.raises(ApiError) as refused:
        build_spec(RunRequest(requirements=on_a_runway, depth="quick"), False, False)
    assert list(refused.value.field_errors) == [SHEET_WORDS]


def test_the_api_words_name_the_fields_to_change() -> None:
    values = {**G1_ELECTRIC_FW.model_dump(), "group_constraint": 1}
    message, = [m for m in broken_rules(values) if REFUSED in m]
    assert worded_rule(message, values) == ("launch_method", SHEET_WORDS.removeprefix("Launch: "))


def test_no_preset_is_a_wheeled_group_1() -> None:
    assert not hasattr(examples, "G1_ELECTRIC_FW")
    assert "G1 electric fixed-wing (reference)" not in EXAMPLE_MISSIONS
    for name, req in EXAMPLE_MISSIONS.items():
        if name.startswith("G1"):
            assert resolved_launch_method(req) == "hand", name


def test_the_api_offers_no_wheeled_group_1_reference() -> None:
    assert "G1 electric fixed-wing (reference)" not in schema_payload.REFERENCE_IMAGES
    assert not (schema_payload.IMAGES_DIR / "g1_tractor.png").exists()


def test_the_form_says_group_1_never_takes_off_from_a_runway() -> None:
    assert "Group 1" in GROUP1_RUNWAY_CAPTION and "Size class" in GROUP1_RUNWAY_CAPTION
    assert "hand launch" in GROUP1_RUNWAY_CAPTION
    assert "never from a runway" in FIELD_HELP["group_constraint"]
    assert "Group 1 never takes off from a runway" in FIELD_HELP["launch_method"]


def test_the_form_shows_the_caption_only_for_a_group_1_on_a_runway() -> None:
    from src.ui.requirements_form import launch_caption

    assert launch_caption({**form_defaults(G1_ELECTRIC_FW), "group_constraint": 1}) == GROUP1_RUNWAY_CAPTION
    assert launch_caption({**form_defaults(G1_ELECTRIC_FW), "group_constraint": 2}) is None
    assert launch_caption(form_defaults(G1_ELECTRIC_FW)) is None  # auto: the class follows the mass
    assert launch_caption({**SHEET, "group_constraint": 1}) is None  # hand-launched


def test_the_parser_throws_a_group_1_that_need_not_take_off_vertically() -> None:
    notes: list[str] = []
    draft = RequirementsDraft(mission_name="G", dod_group=1, vtol_required=False)
    fields = _airframe_fields(draft, notes)
    assert fields["launch_method"] == "hand" and fields["runway_available"] is False
    assert any("hand launch" in note and "Group 1" in note for note in notes)
    assert _with(group_constraint=1, **fields).launch_method == "hand"


def test_the_parser_refuses_a_group_1_the_user_puts_on_a_runway() -> None:
    draft = RequirementsDraft(mission_name="G", dod_group=1, launch_method="runway")
    with pytest.raises(ValidationError, match=REFUSED):
        _with(group_constraint=1, **_airframe_fields(draft, []))


def test_the_parser_is_told_group_1_never_takes_off_from_a_runway() -> None:
    from src.agent.prompts import PARSER_SYSTEM

    group = RequirementsDraft.model_fields["dod_group"].description or ""
    assert "never from a runway" in group and "Group 1 is hand-launched" in PARSER_SYSTEM

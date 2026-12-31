"""Task 6f2 (ruling 2026-12-18): the rule-only minimum pod width, for the EPP wing whose centreline socket a narrow
pod cannot give (the joint moves outboard on a wider pod, so a smaller root a socket can sleeve carries the wing).
Sizing's pod honours it, and the kit pod (its layout never narrower than sizing's) and the EPP kit's spar inputs follow
from sizing's pod, so both see the same width. Users cannot set it and the LLM cannot propose it; 6g's critic sets it.
Unset (0.0), every result is byte-identical."""

import pytest
from pydantic import ValidationError

from src.agent.agent_schemas import Adjustment
from src.schemas.changes import KnobChanges
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.schemas.knobs import MIN_POD_DIAMETER_KEY, OVERRIDE_BOUNDS, OVERRIDE_DEFAULTS, ROOT_THICKNESS_CAP
from src.tools.fabrication import epp_kit
from src.tools.fabrication.kit_pod import kit_pod
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.pod_record import sized_pod
from src.tools.database.matcher import select_bom
from src.ui.examples import G1_EPP_HAND

S = DEFAULT_FABRICATION
WIDTH_M = 0.1458  # g1_epp_hand's 132.5 mm kit pod x 1.1 (task6f2-logs/probe-epp-wider-pod.log)
NARROW_M = 0.05  # narrower than any sized pod: changes nothing


def test_the_width_is_unset_by_default_and_rule_only() -> None:
    assert OVERRIDE_DEFAULTS[MIN_POD_DIAMETER_KEY] == 0.0  # 0: no minimum
    assert OVERRIDE_BOUNDS[MIN_POD_DIAMETER_KEY][0] == 0.0
    assert MIN_POD_DIAMETER_KEY not in KnobChanges.model_fields  # not a user setting (design chat, change sets)
    with pytest.raises(ValidationError):
        Adjustment(knob=MIN_POD_DIAMETER_KEY, direction="increase", reason="the LLM may not propose it")


def test_out_of_bounds_widths_are_refused() -> None:
    low, high = OVERRIDE_BOUNDS[MIN_POD_DIAMETER_KEY]
    for bad in (low - 0.01, high + 0.01, float("nan")):
        with pytest.raises(ValueError, match=MIN_POD_DIAMETER_KEY):
            size_aircraft(G1_EPP_HAND, {MIN_POD_DIAMETER_KEY: bad})


def test_a_width_narrower_than_the_pod_changes_nothing() -> None:
    plain = size_aircraft(G1_EPP_HAND)
    assert size_aircraft(G1_EPP_HAND, {MIN_POD_DIAMETER_KEY: NARROW_M}).model_dump_json() == plain.model_dump_json()
    assert size_aircraft(G1_EPP_HAND, {MIN_POD_DIAMETER_KEY: 0.0}).model_dump_json() == plain.model_dump_json()


def test_a_set_width_is_sizings_pod_and_the_kit_pod_is_at_least_it(catalog) -> None:
    plain = size_aircraft(G1_EPP_HAND)
    assert plain.fuselage_diameter_m < WIDTH_M
    sizing = size_aircraft(G1_EPP_HAND, {MIN_POD_DIAMETER_KEY: WIDTH_M, "root_thickness_scale": ROOT_THICKNESS_CAP})
    # flat since 2026-12-31 (a hand-launched EPP pusher): the width is the flat pod's
    assert sized_pod(sizing).width_m == pytest.approx(WIDTH_M)
    bom = select_bom(catalog, component_needs(sizing, G1_EPP_HAND))
    # the kit pod is never narrower than sizing's (on the flat pod its wing box at the default station stands off the
    # full section, `flat_box.WingBoxOffSection`, which the balance search moves the wing for: the pod itself is asked)
    assert kit_pod(sizing, bom, S).pod.width_m >= WIDTH_M
    # the EPP kit selects its spar from sizing's pod, the inputs sizing selected it from
    assert epp_kit.kit_wing_spar_inputs(sizing, S).joint_y_m > epp_kit.kit_wing_spar_inputs(plain, S).joint_y_m

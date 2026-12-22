"""Task 6f2 (ruling 2026-12-18): the rule-only minimum pod width, for the EPP wing whose centreline socket a narrow
pod cannot give (the joint moves outboard on a wider pod, so a smaller root a socket can sleeve carries the wing).
Sizing's pod honours it, and the kit pod (its layout never narrower than sizing's) and the EPP kit's spar inputs follow
from sizing's pod, so both see the same width. Users cannot set it and the LLM cannot propose it; 6g's critic sets it.
Unset (0.0), every result is byte-identical."""

import dataclasses

import pytest
from pydantic import ValidationError

from src.agent.agent_schemas import Adjustment
from src.schemas.changes import KnobChanges
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings, TubeStock
from src.schemas.knobs import (MIN_POD_DIAMETER_KEY, OVERRIDE_BOUNDS, OVERRIDE_DEFAULTS, ROOT_THICKNESS_CAP,
                               ROOT_THICKNESS_SCALE_KEY)
from src.tools.fabrication import epp_kit
from src.tools.fabrication.kit_gate import default_station_layout
from src.tools.fabrication.kit_pod import kit_fuselage_diameter_m
from src.tools.fabrication.tubes import load_cases, tube_ratio
from src.tools.sizing.errors import SparTubeError
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.database.matcher import select_bom
from src.tools.structures import spar_tube
from src.ui.examples import G1_EPP_HAND
from tests.reference_designs import G1_EPP_HAND_GUST_RATING_MS, rated

S = DEFAULT_FABRICATION
WIDTH_M = 0.1458  # g1_epp_hand's 132.5 mm kit pod x 1.1 (task6f2-logs/probe-epp-wider-pod.log)
NARROW_M = 0.05  # narrower than any sized pod: changes nothing
EPP_GUST_NEED = 1.425  # the EPP wing's gust need over the 18x16 tube (spec addendum, lever order)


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
    assert sizing.fuselage_diameter_m == WIDTH_M
    bom = select_bom(catalog, component_needs(sizing, G1_EPP_HAND))
    layout = default_station_layout(sizing, bom, kit_fuselage_diameter_m(sizing, bom, S))
    assert layout.fuselage_diameter_m >= WIDTH_M  # the kit pod is never narrower than sizing's
    # the EPP kit selects its spar from sizing's pod, the inputs sizing selected it from
    assert epp_kit.kit_wing_spar_inputs(sizing, S).joint_y_m > epp_kit.kit_wing_spar_inputs(plain, S).joint_y_m


# Task 17: the stand-in on g1_epp_hand at its gust rating. The spar selection loads the wing's gust cases; at the full
# gust they alone took the 18x16 root to x0.81 at the joint and stacked on top of the n_limit stand-in, at the rating
# (x0.50) the scaled flight case governs at the factor (task17-logs/c/epp_cases_probe.log).
RATED = rated(G1_EPP_HAND_GUST_RATING_MS)


def _x1425_need() -> FabricationSettings:
    """The x1.425 gust need as Task 6e's probe set it (task6e-logs/probe_epp_gust.py): n_limit scaled so the 18x16
    tube is x1.425 over its capacity at the 55 mm joint of the x1.00 design. A stand-in until Task 6's gust cases;
    it is applied to the wing spar selection only (the gust cases are wing loads)."""
    wing0 = dataclasses.replace(epp_kit.kit_wing_spar_inputs(size_aircraft(G1_EPP_HAND, RATED), S), joint_y_m=0.055)
    cases = load_cases(wing0.mtow_kg, wing0.semi_span_m, wing0.joint_y_m, None, spar_tube._wing_torsion(wing0, S), S)
    ratio = tube_ratio(TubeStock(od_m=0.018, id_m=0.016), cases, S)
    return S.model_copy(update={"n_limit": S.n_limit * EPP_GUST_NEED / ratio})


def test_sizing_model_stand_in_the_width_lets_the_epp_spar_carry_x1425_at_the_root_cap() -> None:
    """A sizing-model stand-in (task6f2-logs/probe-epp-width-sizing-model.log), not the closed design: at root x1.15
    the EPP spar selection on `size_aircraft`'s own inputs refuses the x1.425 need (its 106.5 mm pod, joint 46.1 mm);
    with the 145.8 mm width (joint 63.1 mm) it builds (a 20 mm root, 24x20 socket), at MTOW 2.4894 -> 2.8215 kg. The
    closed design (3.86 kg on a 166.7 mm kit pod) does not size at this stand-in need, with or without the width
    (task6f2-logs/probe-epp-width-x1.425.log): Task 6g re-derives the trigger there with Task 6's gust cases."""
    need = _x1425_need()
    capped = {ROOT_THICKNESS_SCALE_KEY: ROOT_THICKNESS_CAP, **RATED}
    narrow = size_aircraft(G1_EPP_HAND, capped)
    wide = size_aircraft(G1_EPP_HAND, {**capped, MIN_POD_DIAMETER_KEY: WIDTH_M})
    with pytest.raises(SparTubeError):
        spar_tube.epp_wing_spar(epp_kit.kit_wing_spar_inputs(narrow, S), need, insertion=True)
    spar = spar_tube.epp_wing_spar(epp_kit.kit_wing_spar_inputs(wide, S), need, insertion=True)
    assert spar.plan.socket == TubeStock(od_m=0.024, id_m=0.020)
    # Task 17, at the gust rating (task17-logs/c/min-pod-mtow.log): 2.4894 / 2.8215 kg -> 2.4950 / 2.8592 kg
    assert (narrow.mtow_kg, wide.mtow_kg) == (pytest.approx(2.4950, abs=1e-4), pytest.approx(2.8592, abs=1e-4))

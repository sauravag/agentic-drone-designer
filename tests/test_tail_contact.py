"""Task 13f fix round 4: the tail skid touches at the boom's end, never behind it, and its contact is the one point at
the back that every check of the gear, the tail strike and the skid reads."""
import math

import pytest

from src.tools import tail_contact as tc
from src.tools.aero_cad import mass_properties as mp
from src.tools.fabrication import boom_loads
from src.schemas.fabrication import DEFAULT_FABRICATION
from src.tools.fabrication.tail_skid import SKID_SINK_MS, tail_kg
from src.tools.gear import ROTATION_ANGLE_DEG, PropellerDisc
from src.tools.sizing.layouts import layout_spec

END = (1.2, -0.0125)
NOSE = PropellerDisc(0.0, 0.0, 0.2032)


def test_on_a_runway_aircraft_the_tail_touches_on_its_skid_under_the_boom_end() -> None:
    assert tc.tail_ground_m("runway", END, (NOSE,)) == pytest.approx((1.2, -0.0125 - tc.SKID_DROP_M))
    assert tc.skid_contact_m(END) == pytest.approx((1.2, -0.0125 - tc.SKID_DROP_M))
    for launch in ("hand", "vertical"):
        assert tc.tail_ground_m(launch, END, (NOSE,)) == END
    assert tc.tail_ground_m("runway", None, (NOSE,)) is None
    assert "design choice" in tc.SKID_DROP_BASIS and "give" in tc.SKID_DROP_BASIS


def test_nothing_of_the_skid_is_behind_the_boom_end() -> None:
    x_min, x_max, z_min, z_max = tc.skid_box_m(END)
    assert x_max == END[0] and x_min < x_max - 0.1
    assert z_min == pytest.approx(END[1] - tc.SKID_DROP_M) and z_max == END[1]


def _g1() -> tuple:
    from tests.pod_fixtures import contents_design, flat_layout
    sizing, bom = contents_design("g1")
    layout = flat_layout(sizing, bom, 0.385)
    wing = layout.wing
    x_cg = wing.x_ac_m - layout_spec(sizing.airframe_layout).static_margin.target * wing.mac_m
    masses = [mp.box_item("all", sizing.mtow_kg, (x_cg, 0.0, 0.0), (0.6, 0.1, 0.1))]  # a pitch inertia to read
    return sizing, layout, masses, x_cg


def _angle(point: tuple[float, float], main: object, give_m: float) -> float:
    return math.degrees(math.atan2(point[1] - main.z_m - give_m, point[0] - main.x_m))


def test_the_gear_and_the_tail_strike_read_the_skids_contact() -> None:
    """g1 at the leaves' 1.5 g sag: the take-off rotation clears the skid's contact, and the strike and the landing
    attitude are where it touches, not where the boom's end would."""
    sizing, layout, masses, x_cg = _g1()
    boom = layout.tail_boom
    contact = tc.tail_point_of(layout, "runway")
    assert contact == pytest.approx((boom.x_end_m, boom.z_m - 0.5 * boom.diameter_m - tc.SKID_DROP_M))
    gear = boom_loads.gear_of(sizing, layout, x_cg, 0.0)
    main = next(c for c in gear.contacts if not c.steerable)
    sag = gear.main_leaf.clear_sag_m
    assert _angle(contact, main, sag) >= ROTATION_ANGLE_DEG - 1e-3
    strike = boom_loads.tail_strike(sizing, layout, masses, boom.diameter_m)
    assert strike.what == "the tail skid"
    assert strike.angle_deg == pytest.approx(_angle(contact, main, sag), abs=1e-6)
    assert strike.bent_deg == pytest.approx(_angle(contact, main, gear.main_give_m), abs=1e-6)
    assert strike.boom_angle_deg > strike.angle_deg


def test_the_skids_effective_mass_and_lever_are_at_its_contact() -> None:
    sizing, layout, masses, x_cg = _g1()
    contact = tc.tail_point_of(layout, "runway")
    whole = mp.combine([m for m in masses if m.mass_kg > 0.0])
    lever = contact[0] - whole.cg_m[0]
    skid = boom_loads.skid_at(layout, masses, 0.030)
    effective = tail_kg(whole.mass_kg, float(whole.inertia_kgm2[1][1]), lever)
    assert skid.energy_j == pytest.approx(0.5 * effective * SKID_SINK_MS**2)
    cases = boom_loads._landing_cases(sizing, layout, (), masses, [], 0.7, DEFAULT_FABRICATION)
    case = next(c for c in cases if c.name == boom_loads.SKID)
    depth = layout.tail_boom.z_m - contact[1]
    assert case.moment_nm == pytest.approx(case.push_n * (contact[0] - 0.7) + case.along_n * depth)


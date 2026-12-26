"""Task 13f fix rounds 4 and 5: a wheeled runway aircraft's tail touches on a flush wear strip under the boom's end,
never behind it; that contact is the one point at the back that the gear and the tail strike read; and the angle at
which the tail touches first in a landing is told to the user, never a fault."""
import math

import pytest

from src.tools import tail_contact as tc
from src.tools.aero_cad import mass_properties as mp
from src.tools.fabrication import boom_loads
from src.tools.gear import ROTATION_ANGLE_DEG, PropellerDisc
from src.tools.sizing.layouts import layout_spec

END = (1.2, -0.0125)
NOSE = PropellerDisc(0.0, 0.0, 0.2032)


def test_on_a_runway_aircraft_the_tail_touches_on_its_wear_strip() -> None:
    """Round 5: a flush strip adds only its own thickness, a millimetre or so, below the boom."""
    thick = tc.strip_thick_m()
    assert 0.0002 <= thick <= 0.0011
    assert tc.tail_ground_m("runway", END) == pytest.approx((1.2, -0.0125 - thick))
    assert tc.strip_contact_m(END) == pytest.approx((1.2, -0.0125 - thick))
    for launch in ("hand", "vertical"):
        assert tc.tail_ground_m(launch, END) == END
    assert tc.tail_ground_m("runway", None) is None
    for words in ("flush wear strip", "Rock West", "design choice", "rounded"):
        assert words in tc.WEAR_STRIP_BASIS, words


def test_the_strip_lies_under_the_boom_end_and_is_weighed() -> None:
    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools.main_leaf import LEAF_KG_M3, STRIPS_M
    x_min, x_max, z_min, z_max = tc.strip_box_m(END)
    assert x_max == END[0] and x_min == pytest.approx(END[0] - tc.WEAR_STRIP_LONG_M)
    assert z_min == pytest.approx(END[1] - tc.strip_thick_m()) and z_max == END[1]
    thick, wide = STRIPS_M[tc.WEAR_STRIP]
    bare = LEAF_KG_M3 * thick * wide * tc.WEAR_STRIP_LONG_M
    assert tc.strip_kg(DEFAULT_FABRICATION) == pytest.approx(bare * (1.0 + DEFAULT_FABRICATION.glue_fraction))


def _g1() -> tuple:
    from tests.pod_fixtures import contents_design, flat_layout
    sizing, bom = contents_design("g1")
    layout = flat_layout(sizing, bom, 0.385)
    wing = layout.wing
    x_cg = wing.x_ac_m - layout_spec(sizing.airframe_layout).static_margin.target * wing.mac_m
    return sizing, layout, [mp.box_item("all", sizing.mtow_kg, (x_cg, 0.0, 0.0), (0.6, 0.1, 0.1))], x_cg


def _angle(point: tuple[float, float], main: object, give_m: float) -> float:
    return math.degrees(math.atan2(point[1] - main.z_m - give_m, point[0] - main.x_m))


def test_the_gear_and_the_tail_strike_read_the_strips_contact() -> None:
    """g1 at the leaves' 1.5 g sag: the take-off rotation clears the strip, and the strike and the landing attitude
    are where it touches."""
    sizing, layout, masses, x_cg = _g1()
    boom = layout.tail_boom
    contact = tc.tail_point_of(layout, "runway")
    assert contact == pytest.approx((boom.x_end_m, boom.z_m - 0.5 * boom.diameter_m - tc.strip_thick_m()))
    gear = boom_loads.gear_of(sizing, layout, x_cg, 0.0)
    main = next(c for c in gear.contacts if not c.steerable)
    assert _angle(contact, main, gear.main_leaf.clear_sag_m) >= ROTATION_ANGLE_DEG - 1e-3
    strike = boom_loads.tail_strike(sizing, layout, masses, boom.diameter_m)
    assert strike.what == "the end of the tail boom"
    assert strike.angle_deg == pytest.approx(_angle(contact, main, gear.main_leaf.clear_sag_m), abs=1e-6)
    assert strike.bent_deg == pytest.approx(_angle(contact, main, gear.main_give_m), abs=1e-6)


def test_the_tail_strike_puts_the_strip_under_the_kits_tube() -> None:
    """Task 13h (the leg branch's reviewer, minor): the kit's tube, not the layout's boom diameter, sets where the boom's
    underside and so the strip are; a thicker tube's strip touches sooner."""
    sizing, layout, masses, x_cg = _g1()
    boom = layout.tail_boom
    tube_m = boom.diameter_m + 0.006
    gear = boom_loads.gear_of(sizing, layout, x_cg, 0.0)
    main = next(c for c in gear.contacts if not c.steerable)
    under_tube = tc.strip_contact_m((boom.x_end_m, boom.z_m - 0.5 * tube_m))
    strike = boom_loads.tail_strike(sizing, layout, masses, tube_m)
    assert strike.angle_deg == pytest.approx(_angle(under_tube, main, gear.main_leaf.clear_sag_m), abs=1e-6)
    assert strike.bent_deg == pytest.approx(_angle(under_tube, main, gear.main_give_m), abs=1e-6)
    assert strike.angle_deg < boom_loads.tail_strike(sizing, layout, masses, boom.diameter_m).angle_deg


def test_the_tail_touch_is_told_at_its_landing_angle() -> None:
    """The angle at the main legs' landing give at which the tail touches first, in plain words: information only."""
    sizing, layout, _, x_cg = _g1()
    gear = boom_loads.gear_of(sizing, layout, x_cg, 0.0)
    main = next(c for c in gear.contacts if not c.steerable)
    contact = tc.tail_point_of(layout, "runway")
    angle = tc.landing_touch_deg(gear, contact)
    assert angle == pytest.approx(_angle(contact, main, gear.main_give_m))
    words = tc.tail_touch_note(angle)
    assert words == (f"If the aircraft is landed with the nose more than about {math.floor(angle)} degrees up, the end "
                     "of the tail boom touches the ground before the main wheels. The wear strip takes a light touch; a "
                     "hard one can damage the boom")


def test_the_landing_has_no_tail_first_load_case_any_more() -> None:
    """Round 5: no sprung skid, so no load case of a tail-first touch on the boom's mounts."""
    sizing, layout, masses, _ = _g1()
    from src.schemas.fabrication import DEFAULT_FABRICATION
    cases = boom_loads.boom_cases(sizing, layout, (), masses, 0.7, DEFAULT_FABRICATION)
    assert not any("tail" in c.name and "touch" in c.name for c in cases)
    assert not hasattr(boom_loads, "SKID")

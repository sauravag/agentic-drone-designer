"""The main wheels' legs as 7075-T6 leaves (Task 13f, Fix 2): each the spring that takes the landing of 14 CFR 23.473
with the project's factor and no permanent set, edge-on to the flight, its give used by the gear's own clearances."""
import math

import pytest

from src.tools import gear as g, gear_drag as gd, main_leaf as ml
from src.tools.fabrication.load_case_basis import LANDING_SINK_RATE_FLOOR_MS
from src.tools.gear import GearInputs, PropellerDisc, landing_gear
from src.tools.sizing.pod_shape import NOSE_LENGTH_M, PodShape

G0 = 9.80665
POD = PodShape.flat(0.1122, 0.10323, 0.725, NOSE_LENGTH_M)
VTAIL_POD = PodShape.flat(0.1161, 0.10733, 0.838, NOSE_LENGTH_M)


def _inputs(mtow: float | None = 3.65, launch: str = "runway") -> GearInputs:
    return GearInputs(launch, POD, 0.157, 1.875, 0.3155, PropellerDisc(0.0, 0.0, 0.2032), None, mtow)


def _vtail(mtow: float | None = 3.81) -> GearInputs:
    return GearInputs("runway", VTAIL_POD, 0.16, 1.915, 0.4106, PropellerDisc(1.103, 0.0, 0.254), (1.05, -0.01),
                      mtow)


def test_a_leaf_takes_the_landing_elastically_with_the_factor() -> None:
    leaf = ml.main_leaf(0.16, 0.12, 3.65, 15.0, 0.2)
    assert leaf.ratio <= 1.0
    rate = 1.0 / ml._compliance(leaf.thick_m, leaf.root_m, leaf.long_m, leaf.lever_m / leaf.long_m)
    energy = 0.25 * 3.65 * LANDING_SINK_RATE_FLOOR_MS**2 + 0.5 * 3.65 * G0 * leaf.give_m
    assert 0.5 * rate * leaf.give_m**2 == pytest.approx(energy)
    assert leaf.peak_n == pytest.approx(rate * leaf.give_m)
    root_pa = 6.0 * leaf.peak_n * leaf.lever_m / (leaf.root_m * leaf.thick_m**2)
    assert 1.5 * root_pa / ml.LEAF_FTY_PA <= 1.0 + 1e-9


def test_a_leaf_stands_edge_on_and_is_cut_from_stock() -> None:
    leaf = ml.main_leaf(0.16, 0.12, 3.65, 15.0, 0.2)
    assert leaf.thick_m in ml.LEAF_THICK_M and leaf.root_m > 4.0 * leaf.thick_m and leaf.tip_m > leaf.thick_m
    assert leaf.give_m <= ml.LINEAR_SHARE * leaf.long_m


def test_the_compliance_of_a_leaf_of_one_width_is_the_textbook_cantilevers() -> None:
    t, b, long, cos = 0.002, ml.TIP_M, 0.2, 0.8
    assert ml._compliance(t, b, long, cos) == pytest.approx(4.0 * cos**2 * long**3 / (ml.LEAF_E_PA * b * t**3))


def test_a_thinner_leaf_is_chosen_only_if_its_give_fits() -> None:
    roomy = ml.main_leaf(0.16, 0.12, 3.65, 15.0, 0.5)
    tight = ml.main_leaf(0.16, 0.12, 3.65, 15.0, 0.03)
    assert tight.thick_m > roomy.thick_m and tight.give_m <= 0.03 + 1e-12


def test_the_runway_gear_carries_its_leaves_and_uses_their_give() -> None:
    gear = landing_gear(_inputs())
    leaf = gear.main_leaf
    assert leaf is not None and gear.main_give_m == leaf.give_m != g.LEG_GIVE_M and gear.faults == ()
    assert leaf.lever_m == pytest.approx(gd.main_leg_lever_m(gear, POD))
    assert leaf.drop_m == pytest.approx(gear.leg_height_m - 0.5 * POD.height_m - 0.5 * ml.wheel_m(3.65)[0])
    assert ml.is_within_room(leaf, gear.leg_height_m - 0.5 * POD.height_m)


def test_a_pusher_with_tall_legs_gets_the_lowest_gear_whose_tail_clears_at_its_leaves_give() -> None:
    """g1_vtail: its leaves' give raises the gear for the tail. Its track stays 0.15 of the span, where it overturns
    past 55 degrees (a fault of its own); either a height lets the tail clear or the gear says none does."""
    gear = landing_gear(_vtail())
    leaf = gear.main_leaf
    assert leaf is not None and any("overturns sideways" in f for f in gear.faults)
    inputs = _vtail()
    x_main_min = inputs.x_cg_m + g.MAIN_GEAR_AFT_OF_CG_CHORDS * inputs.mean_chord_m
    tail = g._tail_leg_height_m(inputs, x_main_min, leaf.give_m)
    held = tail <= gear.leg_height_m + 1e-9 and ml.is_within_room(leaf, gear.leg_height_m - 0.5 * VTAIL_POD.height_m)
    assert held != any("no main legs hold" in f for f in gear.faults)  # either the tail clears or the gear says not


def test_the_rotation_clearance_holds_with_the_leaves_sagging() -> None:
    gear = landing_gear(_inputs())
    leaf = gear.main_leaf
    assert leaf is not None and leaf.sag_m > 0.0
    main = next(c for c in gear.contacts if not c.steerable)
    theta, radius = math.radians(g.ROTATION_ANGLE_DEG), 0.1016
    tip = (0.0 - radius - main.z_m - leaf.sag_m) * math.cos(theta) - (0.0 - main.x_m) * math.sin(theta)
    assert tip >= g.PROP_TIP_CLEARANCE_FRACTION * radius - 1e-9


def test_without_a_mass_or_a_runway_the_gear_is_as_before() -> None:
    for inputs in (_inputs(None), _inputs(3.65, "vertical")):
        gear = landing_gear(inputs)
        assert gear.main_leaf is None and gear.main_give_m == g.LEG_GIVE_M


def test_the_main_legs_mass_is_the_leaves_wheels_bolts_and_plates() -> None:
    gear = landing_gear(_inputs())
    leaf = gear.main_leaf
    sides = 2.0 * ml.side_kg(leaf, 3.65)
    assert g.gear_mass_kg(gear, "fixed_wing", 3.65, nose_leg_cut=True) == pytest.approx(sides)
    assert g.gear_mass_kg(gear, "fixed_wing", 3.65) == pytest.approx(sides / (1.0 - g.NOSE_LEG_SHARE))


def test_the_leaves_drag_is_the_edge_bound_and_both_faces_friction() -> None:
    gear = landing_gear(_inputs())
    leaf = gear.main_leaf
    rho, speed, mu = 1.0, 16.5, 1.7e-5
    term = next(t for t in gd.gear_drag(gear, POD, 3.65, speed, rho, mu).terms if t.name == "main legs")
    per_m = rho * speed / mu
    edge = 1.2 * leaf.thick_m * leaf.long_m
    friction = 2.0 * 1.328 / math.sqrt(per_m * leaf.mean_m) * leaf.mean_m * leaf.long_m
    assert term.area_m2 == pytest.approx(2.0 * (edge + friction))
    assert "bound" in ml.EDGE_BASIS and "TN 3038" in ml.EDGE_BASIS and "Blasius" in ml.FRICTION_BASIS


def test_the_mount_holds() -> None:
    gear = landing_gear(_inputs())
    static = 0.5 * 3.65 * G0 * 0.8
    rows = ml.mount_rows(gear.main_leaf, 3.65, static)
    names = {name for name, *_ in rows}
    assert {"the main legs' bolts pulled", "the main legs' bolts pulled through their plate",
            "the main legs' bolts against their plate", "the main wheels' axle bolts bent"} <= names
    assert max(1.5 * ratio for _, ratio, _, _ in rows) <= 1.0


def test_both_roots_fit_under_the_belly_side_by_side() -> None:
    assert ml.ROOT_FLAT_M <= 0.5 * POD.width_m and ml.BOLT_LEVER_M < ml.ROOT_FLAT_M


def test_every_figure_says_where_it_comes_from() -> None:
    assert "503 MPa" in ml.LEAF_BASIS and "NOT FOR" in ml.LEAF_BASIS and "read 2026-12-25" in ml.LEAF_BASIS
    assert "McMaster" in ml.LEAF_STOCK_BASIS and "ISO 898-1" in ml.BOLT_BASIS and "82 g" in ml.WHEEL_BASIS
    assert "stand-in" in ml.LINEAR_BASIS


def test_the_kit_reports_the_main_legs_and_lists_them() -> None:
    """The packed g1 of `test_nose_mount`: its main legs' checks hold, the shopping list names the leaves, the build
    sheet says what is not checked, and the line carries no mass (booked with the gear)."""
    pytest.importorskip("build123d")
    from tests.test_nose_mount import packed
    kit = packed("g1").kit
    report = kit.main_legs
    assert report is not None and report.fault is None, report
    names = {c.name for c in report.checks}
    assert {"the main legs' leaves bent", "the main legs' bolts pulled", "the main legs' bolts pulled through their "
            "plate", "the camera's underside in a landing, the main legs at their give and the nose leg all in",
            "the wing tip, rolled 5 degrees with the main legs at their give"} <= names
    assert max(c.ratio for c in report.checks) <= 1.0
    bought = next(e for e in kit.extras if e.label == "main legs")
    assert bought.mass_kg == 0.0 and "7075-T6" in bought.words and "class 8.8" in bought.words
    assert any(n.startswith("Main legs: each leaf is the spring") and "Not checked" in n for n in kit.notes)

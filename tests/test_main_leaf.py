"""The main wheels' legs (Task 13f, Fix 2; fix round 1): unidirectional carbon leaves, each the spring that takes the
landing of 14 CFR 23 as written, clamped straight in a cross-beam that carries both legs' moments, edge-on to the
flight; the gear no taller than its standing sag and its take-off rotation need (23.481(a)(2): the tail-down attitude
is limited by the clearance; a flush wear strip takes a light tail-first touch, and the angle of one is told)."""
import math

import pytest

from src.tools import gear as g, gear_drag as gd, main_leaf as ml
from src.tools.fabrication.load_case_basis import LANDING_SINK_RATE_FLOOR_MS
from src.tools.gear import GearInputs, PropellerDisc, landing_gear
from src.tools.sizing.pod_shape import NOSE_LENGTH_M, PodShape

G0 = 9.80665
POD = PodShape.flat(0.1122, 0.112, 0.771, NOSE_LENGTH_M)
VTAIL_POD = PodShape.flat(0.1161, 0.112, 0.884, NOSE_LENGTH_M)


def _inputs(mtow: float | None = 3.65, launch: str = "runway", z_cg: float | None = None) -> GearInputs:
    return GearInputs(launch, POD, 0.157, 1.875, 0.3155, PropellerDisc(0.0, 0.0, 0.2032), (0.94, -0.0125), mtow, z_cg)


def _vtail(mtow: float | None = 3.81) -> GearInputs:
    return GearInputs("runway", VTAIL_POD, 0.16, 1.915, 0.4106, PropellerDisc(1.103, 0.0, 0.254), (1.05, -0.01),
                      mtow)


# --------------------------------------------------------------------------------------------- the criterion ---
def test_the_landing_is_23_473_with_lift_and_the_leaf_holds_ultimate_over_1_5() -> None:
    """23.473(d) sink, (e) lift of two-thirds the weight through the impact; 23.303 and 23.305: a brittle leaf carries
    1.5 x limit below its least strength."""
    leaf = ml.main_leaf(0.16, 0.12, 3.65, 15.0, 0.2)
    assert leaf is not None and leaf.ratio <= 1.0
    rate = 1.0 / ml._compliance(leaf.thick_m, leaf.wide_m, leaf.long_m, leaf.lever_m / leaf.long_m)
    energy = 0.25 * 3.65 * LANDING_SINK_RATE_FLOOR_MS**2 + 0.5 * 3.65 * G0 * (1.0 - 2.0 / 3.0) * leaf.give_m
    assert 0.5 * rate * leaf.give_m**2 == pytest.approx(energy)
    assert leaf.peak_n == pytest.approx(rate * leaf.give_m)
    root_pa = 6.0 * leaf.peak_n * leaf.lever_m / (leaf.wide_m * leaf.thick_m**2)
    assert root_pa <= ml.LEAF_ALLOW_PA * (1.0 + 1e-9)
    assert ml.LEAF_ALLOW_PA == pytest.approx(ml.LEAF_FLEX_MIN_PA * ml.KNOCK_DOWN / 1.5)
    for words in ("23.473(d)", "23.473(e)", "23.303", "23.305"):
        assert words in ml.CRITERION_BASIS, words


def test_the_carbon_is_the_stocked_strip_and_its_least_strength() -> None:
    assert "Rock West" in ml.LEAF_BASIS and "1.83 GPa" in ml.LEAF_BASIS and "minimum" in ml.LEAF_BASIS
    assert "reference" in ml.LEAF_BASIS and "stand-in" in ml.KNOCK_DOWN_BASIS and "searched 2026-12-26" in ml.KNOCK_DOWN_BASIS
    assert "Easy Composites" in ml.LEAF_STOCK_BASIS  # what was read there and why it is not used
    leaf = ml.main_leaf(0.16, 0.12, 3.65, 15.0, 0.2)
    thick, strip = ml.STRIPS_M[leaf.strip]
    assert leaf.thick_m == thick and leaf.wide_m == pytest.approx(leaf.strips * strip)
    assert 1 <= leaf.strips <= ml.MOST_STRIPS and leaf.wide_m > 3.0 * leaf.thick_m  # edge-on
    assert leaf.mass_kg == pytest.approx(ml.LEAF_KG_M3 * thick * leaf.wide_m * (leaf.long_m + ml.CLAMP_M))


def test_the_compliance_of_a_leaf_is_the_textbook_cantilevers() -> None:
    t, b, long, cos = 0.002, 0.025, 0.2, 0.8
    assert ml._compliance(t, b, long, cos) == pytest.approx(4.0 * cos**2 * long**3 / (ml.LEAF_E_PA * b * t**3))


def test_the_side_load_is_23_485s() -> None:
    """1.33 g vertical shared by the main wheels; 0.5 W inboard at one wheel's ground contact."""
    assert "23.485" in ml.SIDEWAYS and (ml.SIDE_VERTICAL, ml.SIDE_INBOARD) == (1.33, 0.5)
    assert "23.483" in ml.ONE_WHEEL


def test_the_softest_leaf_that_fits_is_chosen() -> None:
    """At a fixed gear the least drag is the thinnest edge: the softest leaf whose give still fits."""
    roomy = ml.main_leaf(0.16, 0.12, 3.65, 15.0, 0.5)
    tight = ml.main_leaf(0.16, 0.12, 3.65, 15.0, 0.03)
    assert roomy.give_m > tight.give_m and tight.give_m <= 0.03 + 1e-12 and roomy.peak_n < tight.peak_n


# ------------------------------------------------------------------------------------------------ the mount ---
def test_the_cross_beam_carries_both_legs_moments_and_one_wheels_into_the_sides() -> None:
    gear = landing_gear(_inputs())
    leaf, static = gear.main_leaf, 0.5 * 3.65 * G0 * 0.8
    rows = {name: (ratio, case) for name, ratio, case, _ in ml.mount_rows(leaf, 3.65, static, POD.width_m)}
    for name in ("the main legs' cross-beam bent", "the main legs pressed in their clamps",
                 "glue of the main legs' cross-beam to the pod's sides", "the main wheels' axle bolts bent"):
        assert name in rows, name
    assert rows["glue of the main legs' cross-beam to the pod's sides"][1] == ml.ONE_WHEEL
    assert max(1.5 * r for r, _ in rows.values()) <= 1.0
    clamp = 6.0 * leaf.peak_n * leaf.lever_m / (leaf.wide_m * ml.CLAMP_M**2) + leaf.peak_n / (leaf.wide_m * ml.CLAMP_M)
    assert rows["the main legs pressed in their clamps"][0] == pytest.approx(clamp / ml.BIRCH_FLAT_CRUSH_PA, rel=1e-6)
    assert "no bend" in ml.MOUNT_BASIS and "prying" in ml.MOUNT_BASIS


# ------------------------------------------------------------------------------------------------- the gear ---
def test_the_gear_is_set_by_its_standing_sag_not_its_landing_give() -> None:
    """23.481(a)(2): the tail-down attitude is the lesser of the stall and the clearance; a tail-first touch is told to
    the user (fix round 5). The take-off rotation of 12 degrees counts at the standing sag only."""
    inputs = _inputs()
    gear = landing_gear(inputs)
    leaf = gear.main_leaf
    assert leaf is not None and gear.faults == ()
    x_main_min = inputs.x_cg_m + g.MAIN_GEAR_AFT_OF_CG_CHORDS * inputs.mean_chord_m
    base = max(POD.height_m, 0.2032) / 2.0 * (1.0 + g.GEAR_CLEARANCE_FRACTION)
    needed = max(base, g._rotation_leg_height_m(inputs, x_main_min) + leaf.clear_sag_m,
                 g._tail_leg_height_m(inputs, x_main_min, leaf.clear_sag_m), g._sprung_leg_height_m(inputs, x_main_min))
    assert gear.leg_height_m == pytest.approx(needed, abs=2e-4)
    assert gear.leg_height_m < g._tail_leg_height_m(inputs, x_main_min, leaf.give_m)  # the give does not raise it


def test_the_overturn_reads_the_packed_cg_where_it_is_known() -> None:
    low, high = landing_gear(_inputs(z_cg=-0.006)), landing_gear(_inputs(z_cg=0.03))
    track = lambda gear: max(abs(c.y_m) for c in gear.contacts if not c.steerable)  # noqa: E731
    assert track(low) <= track(high)
    assert "packed" in g.CG_HEIGHT_BASIS and "foremost" in g.OVERTURN_BASIS


def test_without_a_mass_or_a_runway_the_gear_is_as_before() -> None:
    for inputs in (_inputs(None), _inputs(3.65, "vertical")):
        gear = landing_gear(inputs)
        assert gear.main_leaf is None and gear.main_give_m == g.LEG_GIVE_M


def test_the_gear_mass_is_what_it_is() -> None:
    """The two leaves, wheels, axle and clamp bolts, the cross-beam; the nose leg its own parts (its spring, seats and
    rings, wire, wheel, block and collar), not a share."""
    gear = landing_gear(_inputs())
    mains = ml.mains_kg(gear.main_leaf, 3.65, POD.width_m)
    assert g.gear_mass_kg(gear, "fixed_wing", 3.65, nose_leg_cut=True) == pytest.approx(mains)
    assert gear.nose_kg is not None and 0.05 < gear.nose_kg < 0.3
    assert g.gear_mass_kg(gear, "fixed_wing", 3.65) == pytest.approx(mains + gear.nose_kg)


def test_the_leaves_drag_is_the_edge_bound_and_both_faces_friction() -> None:
    gear = landing_gear(_inputs())
    leaf = gear.main_leaf
    rho, speed, mu = 1.0, 16.5, 1.7e-5
    term = next(t for t in gd.gear_drag(gear, POD, 3.65, speed, rho, mu).terms if t.name == "main legs")
    per_m = rho * speed / mu
    edge = 1.2 * leaf.thick_m * leaf.long_m
    friction = 2.0 * 1.328 / math.sqrt(per_m * leaf.wide_m) * leaf.wide_m * leaf.long_m
    assert term.area_m2 == pytest.approx(2.0 * (edge + friction))
    assert "bound" in ml.EDGE_BASIS and "TN 3038" in ml.EDGE_BASIS and "Searched again 2026-12-26" in ml.EDGE_BASIS


def test_a_pusher_with_tall_legs_stands_within_the_overturn_limit() -> None:
    """g1_vtail: its pusher at the boom's end needs a tall gear; within R3's 61.6 degrees it does not overturn."""
    gear = landing_gear(_vtail())
    assert gear.main_leaf is not None and gear.faults == ()


def test_the_kit_reports_the_main_legs_and_lists_them() -> None:
    """The packed g1 of `test_nose_mount`: the legs' and beam's checks hold, the list names the leaves, the sheet says
    what is not checked, and the line carries no mass (booked with the gear)."""
    pytest.importorskip("build123d")
    from tests.test_nose_mount import packed
    kit = packed("g1").kit
    report = kit.main_legs
    assert report is not None and report.fault is None, report
    names = {c.name for c in report.checks}
    assert {"the main legs' leaves bent", "the main legs' cross-beam bent", "the main legs pressed in their clamps",
            "the camera's underside in a landing, the main legs at their give and the nose leg all in",
            "the wing tip, rolled 5 degrees with the main legs at their give"} <= names
    bought = next(e for e in kit.extras if e.label == "main legs")
    assert bought.mass_kg == 0.0 and "Rock West" in bought.words and "no bend" in bought.words
    strips = [e for e in kit.extras if e.label == "tail wear strip"]
    assert len(strips) == 1
    strip = strips[0]
    assert "rounded" in strip.words and "flat" in strip.words and 0.0 < strip.mass_kg < 0.002
    assert not any("skid" in c.name for c in (*report.checks, *kit.boom.checks))
    assert any(e.label == "spare leaf" for e in kit.extras)
    note = next(n for n in kit.notes if n.startswith("Main legs: each leaf is the spring"))
    assert "Not checked" in note and "snaps" in note and "taxi turns under" in note and "a stone" in note


def test_the_propeller_clears_at_the_leaves_1_5_g_deflection() -> None:
    """R6 (coordinator, 2026-12-26): with leaf-spring legs the clearance is checked at 1.5 g's deflection, 23.925(a)."""
    gear = landing_gear(_inputs())
    leaf = gear.main_leaf
    assert leaf is not None and ml.CLEARANCE_G == 1.5 and "23.925(a)" in ml.CLEARANCE_G_BASIS
    assert leaf.clear_sag_m == pytest.approx(1.5 * leaf.sag_m)
    assert g._needed_m(_inputs(), 0.0, gear.contacts[1].x_m, leaf.clear_sag_m, leaf.clear_sag_m) <= gear.leg_height_m


def test_the_tail_touch_is_a_note_and_never_a_fault() -> None:
    """Fix round 5: the angle at which the tail touches first in a landing is told on the sheet, from the packed gear
    at the main legs' landing give; it is in no fault, so it never makes a kit not ready."""
    pytest.importorskip("build123d")
    from src.tools.fabrication import boom_loads
    from src.tools.tail_contact import landing_touch_deg, tail_point_of, tail_touch_note
    from tests.test_nose_mount import packed
    p = packed("g1")
    kit = p.kit
    gear = boom_loads.gear_of(p.sizing, p.layout, p.result.mass.cg_m[0], p.result.mass.cg_m[2])
    angle = landing_touch_deg(gear, tail_point_of(p.layout, p.sizing.launch_method))
    assert tail_touch_note(angle) in kit.notes
    assert 5.0 < angle < 12.0
    faults = (*kit.main_legs.faults, *kit.boom.faults)
    assert not any("tail boom touches" in f or "wear strip" in f for f in faults)

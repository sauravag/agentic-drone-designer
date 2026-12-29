"""The fin and the V-tail of a flat pod's aircraft the right way round (pod and boom plan, Task 11d): an upright trailing
edge and a leading edge that slants back, in the layout, in sizing and on every part that is cut; the horizontal tail,
the wing and every round pod's design as they were."""

import dataclasses
import math
from typing import Final

import pytest

pytest.importorskip("build123d")

from src.tools.aero_cad.layout import (AircraftLayout, PlacedTailSurface, SurfacePlanform,  # noqa: E402
                                       layout_from_sizing, tail_trailing_edge_m)
from src.tools.fabrication.kit import part_solid  # noqa: E402
from src.tools.fabrication.tail_measure import tail_holds  # noqa: E402
from src.tools.fabrication.tail_parts import panel_planform, tail_panels  # noqa: E402
from src.tools.sizing import mass_model  # noqa: E402
from src.tools.sizing.layouts import BOOM_PAST_TAIL_BASIS, DEFAULT_WING_STATION, layout_spec  # noqa: E402
from tests.pod_fixtures import FLAT_CASES, S, closed_design, flat_kit  # noqa: E402
from tests.test_nose_mount import CASES, packed  # noqa: E402

TURNED: Final[dict[str, tuple[str, ...]]] = {"g1": ("vtail",)}
E_M: Final[float] = 1e-4


def _round(case: str) -> AircraftLayout:
    """The closed design on a round pod (Task 17b: closed g1 is flat since its regeneration, 2026-12-29, so its own
    layout is no round pod's any more)."""
    sizing = closed_design(case)[0].model_copy(update={"pod": None, "wing_joint": None})
    return layout_from_sizing(sizing, 0.36)


def _surfaces(layout: AircraftLayout) -> dict[str, PlacedTailSurface]:
    return {t.name: t for t in layout.tail_surfaces}


def _trailing(plan: SurfacePlanform, s: float) -> float:
    return plan.x_le_at(s) + plan.chord_at(s)


# ----------------------------------------------------------------------------------------------------- the planform ---
@pytest.mark.parametrize("case", tuple(FLAT_CASES))
def test_a_flat_pod_s_fin_and_v_tail_stand_the_right_way_round(case: str) -> None:
    layout = flat_kit(case).layout
    round_one = _round(case)
    for name, tail in _surfaces(layout).items():
        plan, old = tail.planform, _surfaces(round_one)[name].planform
        tip = plan.semi_span_m
        for what in ("root_chord_m", "tip_chord_m", "semi_span_m", "area_m2", "mac_m", "y_mac_m", "dihedral_deg"):
            assert getattr(plan, what) == pytest.approx(getattr(old, what), abs=1e-12), what
        arm = next(t.arm_m for t in flat_kit(case).sizing.tail_surfaces if t.name == name)
        assert plan.x_ac_m == pytest.approx(layout.wing.x_ac_m + arm, abs=1e-12)
        assert plan.x_ac_m == pytest.approx(plan.x_le_at(plan.y_mac_m) + 0.25 * plan.mac_m, abs=1e-12)
        if name == "htail":
            assert plan.sweep_deg == 0.0 and _trailing(plan, tip) < _trailing(plan, 0.0) - 0.03
            continue
        for share in (0.0, 0.3, 0.7, 1.0):
            assert _trailing(plan, share * tip) == pytest.approx(_trailing(plan, 0.0), abs=1e-9)
        assert plan.x_le_at(tip) - plan.x_le_at(0.0) == pytest.approx(plan.root_chord_m - plan.tip_chord_m)
    assert layout.wing.sweep_deg == 0.0


@pytest.mark.parametrize("case", tuple(FLAT_CASES))
def test_a_round_pod_s_tail_is_the_same_to_the_last_bit(case: str) -> None:
    layout = _round(case)
    for tail in layout.tail_surfaces:
        plan = tail.planform
        assert plan.sweep_deg == 0.0 and plan.x_le_at(plan.semi_span_m) == plan.x_le_root_m
        assert plan.x_ac_m == plan.x_le_root_m + 0.25 * plan.mac_m


@pytest.mark.parametrize("case", CASES)
def test_sizing_and_layout_end_the_boom_at_the_same_place(case: str) -> None:
    """It ends where the fin's upright edge meets it: 36 mm (g1) sooner."""
    p = packed(case)
    layout = layout_from_sizing(p.sizing, DEFAULT_WING_STATION, None, p.bom.cruise_propeller.diameter_m)
    x_ac = layout.wing.x_ac_m
    ends = [mass_model._surface_trailing_edge_m(t, x_ac, layout.pod) for t in p.sizing.tail_surfaces]
    assert max(ends) == pytest.approx(tail_trailing_edge_m(layout.tail_surfaces), abs=1e-12)
    was = [mass_model._surface_trailing_edge_m(t, x_ac, _round(case).pod)
           for t in p.sizing.tail_surfaces]
    assert max(was) - max(ends) == pytest.approx({"g1": 0.0359}[case], abs=5e-4)
    if layout_spec(p.sizing.airframe_layout).propeller == "tractor_nose":
        assert layout.tail_boom.x_end_m == pytest.approx(max(ends) + 0.003, abs=1e-12)
        assert "loses the whole tail" in BOOM_PAST_TAIL_BASIS


# -------------------------------------------------------------------------------------------------- the parts as cut ---
@pytest.mark.parametrize("case", tuple(FLAT_CASES))
def test_every_rib_edge_strip_and_film_follows_the_planform(case: str) -> None:
    built = flat_kit(case)
    for tail in (t for t in built.layout.tail_surfaces if t.name != "htail"):
        plan, root = panel_planform(tail), tail.planform.x_le_root_m + tail.planform.root_chord_m
        if case == "g1_epp_hand":  # no film, and these fixtures leave its foam out: `test_the_foam_...` has it
            continue
        film = next(c for c in built.kit.covering if c.label == f"film_{tail.name}")
        assert film.surface.bounding_box().max.X == pytest.approx(root, abs=1e-6)
        for side, name in tail_panels(tail):
            strips = {e.label[:2]: e for e in built.kit.linear if e.label in (f"LE-{name}", f"TE-{name}")}
            back, front = strips["TE"], strips["LE"]
            # The V-tail's panels are turned by 1.6 degrees about their spars, which moves the edge by 0.04 %.
            assert abs(back.end_m[0] - back.start_m[0]) < (E_M if tail.is_vertical else 1.5e-3)
            assert front.end_m[0] - front.start_m[0] > 0.05
            ribs = [p for p in built.kit.parts if p.label.startswith(f"{name}-") and p.label[-1].isdigit()]
            moving = [p for p in built.kit.parts if p.label.startswith(f"{name}-") and p.label.endswith("A")]
            ends = [part_solid(p, S).bounding_box().max.X for p in moving]
            assert max(ends) - min(ends) < 0.0015 and len(ribs) >= 3
            starts = [part_solid(p, S).bounding_box().min.X for p in ribs]
            assert starts == sorted(starts) and starts[-1] - starts[0] > 0.05


@pytest.mark.parametrize("case", CASES)
def test_the_hinge_is_one_straight_line_that_leans_back_a_little(case: str) -> None:
    """At 65 % of the chord, as OpenVSP has the control surfaces: with the trailing edge upright it leans back towards
    the tip by 0.35 of what the leading edge does, 6.6 degrees on g1's rudder."""
    built = flat_kit(case)
    tail = _surfaces(built.layout)[TURNED[case][0]]
    plan = panel_planform(tail)
    name = tail_panels(tail)[0][1]
    fronts = {p.label: p for p in built.kit.parts if p.label.startswith(f"{name}-") and p.label.endswith("A")}
    at = []
    for label, part in sorted(fronts.items()):
        s = math.hypot(part.location.position.Y, part.location.position.Z)
        at += [(s, part_solid(part, S).bounding_box().min.X)]
    slopes = [(b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(at, at[1:])]
    want = 0.35 * (plan.root_chord_m - plan.tip_chord_m) / plan.semi_span_m
    assert len(slopes) >= 1 and slopes == pytest.approx([want] * len(slopes), abs=0.012)
    assert math.degrees(math.atan(want)) == pytest.approx({"g1": 6.7}[case], abs=0.2)


# --------------------------------------------------------------------------------------------------------- the joint ---
@pytest.mark.parametrize("case", CASES)
def test_the_spar_slants_with_the_quarter_chord_and_everything_stays_on_the_boom(case: str) -> None:
    p = packed(case)
    holds, loose = tail_holds(p.kit, p.layout, S)
    assert loose == () and p.kit.tail.fault is None and p.kit.controls.fault is None
    boom = p.layout.tail_boom
    for at in holds:
        plan = panel_planform(at.surface)
        lean = at.spar.axis[0] / math.hypot(at.spar.axis[1], at.spar.axis[2])
        want = (plan.x_le_at(plan.semi_span_m) + 0.25 * plan.tip_chord_m - plan.x_le_root_m - 0.25 * plan.root_chord_m
                ) / plan.semi_span_m
        assert lean == pytest.approx(want, abs=1e-6) and (lean > 0.15) is (at.surface.name != "htail")
        for rod in (at.spar, at.pin):
            ends = rod.start_m[0], rod.start_m[0] + rod.length_m * rod.axis[0]
            assert p.layout.pod.length_m < min(ends) and ends[0] < boom.x_end_m - 0.02
    assert p.kit.side_plates.is_ready and p.result.is_balanced and p.result.static_margin >= 0.09


def test_a_swept_planform_s_hole_is_where_the_spar_crosses_the_rib() -> None:
    from src.tools.aero_cad.airfoil_geometry import load_airfoil
    from src.tools.fabrication.surface_holes import line_lean, oblique_hole
    plan = SurfacePlanform(1.0, 0.0, 0.2, 0.18, 0.12, 0.0, False, math.degrees(math.atan(0.3)))
    foil = load_airfoil("naca0010")
    hole = oblique_hole(plan, foil, 0.25, 0.05, 0.053, 0.006, 0.0015, S)
    assert plan.x_le_at(0.05) + hole.x_m == pytest.approx(1.0 + 0.3 * 0.053 + 0.25 * plan.chord_at(0.053), abs=1e-6)
    assert line_lean(plan, foil, 0.25) == pytest.approx(0.3 - 0.25 * 0.06 / 0.2, abs=1e-6)
    level = dataclasses.replace(plan, sweep_deg=0.0)
    assert oblique_hole(level, foil, 0.25, 0.05, 0.053, 0.006, 0.0015, S).x_m == pytest.approx(
        0.25 * plan.chord_at(0.053), abs=1e-6)


def test_the_foam_v_tail_s_sections_and_landing_points_follow_it_too() -> None:
    from src.tools.fabrication import foam_checks, foam_parts
    layout = flat_kit("g1_epp_hand").layout
    (tail,) = layout.tail_surfaces
    plan, at = panel_planform(tail), foam_parts._tail_section(tail)
    for s in (0.02, 0.5 * plan.semi_span_m, plan.semi_span_m):
        assert at(s).position.X == pytest.approx(plan.x_le_at(s), abs=1e-12)
    tips = foam_checks._tail_points(tail)
    assert tips[3][0] == pytest.approx(tips[1][0], abs=1e-9) and tips[2][0] > tips[0][0] + 0.05
    root = layout.tail_boom.x_end_m
    assert root > max(x for x, _ in tips)


def test_the_probe_that_looks_for_the_tail_in_the_oml_finds_it() -> None:
    from src.tools.aero_cad import oml
    for tail in flat_kit("g1").layout.tail_surfaces:
        plan = tail.planform
        middle = oml._tail_probe(tail, 1.0).bounding_box().center().X
        s = oml.TAIL_PROBE_SPAN_SHARE * plan.semi_span_m
        assert plan.x_le_at(s) < middle < plan.x_le_at(s) + 0.5 * plan.chord_at(s)

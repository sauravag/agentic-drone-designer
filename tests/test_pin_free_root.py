"""Task 13n fix round 1: the pin station search drills the root doubler's pin-independent holes (spar and wing bolt)
once per rib and cuts only each candidate's pin (with the holes that move with it) from that. Exact only if the order
of the cuts does not change the result: compared here with the old construction, kept in this test, over a grid of
pin positions, rib chords and hole sets, and end to end on the search's own check."""

import dataclasses
import math
from typing import Final, Optional

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION

CHORDS_M: Final[tuple[float, ...]] = (0.16, 0.22, 0.30)
PIN_FRACTIONS: Final[tuple[float, ...]] = (0.06, 0.10, 0.16, 0.22, 0.30, 0.42, 0.55)
PIN_RODS_M: Final[tuple[float, ...]] = (0.003, 0.004, 0.005)
NEAR_STEPS: Final[tuple[float, ...]] = (-0.04, -0.02, -0.01, 0.0, 0.01, 0.02, 0.04)


def _face_record(face, holes) -> tuple:  # type: ignore[no-untyped-def]
    """Everything the checks read of a drilled face, exactly: area, wires, edges, and each hole's edge distance."""
    from src.tools.fabrication.pin_holes import edge_distance_m

    edges = sorted((e.geom_type.name, e.length) for e in face.edges())
    return (face.area, len(face.inner_wires()), edges, tuple(edge_distance_m(h, face) for h in holes))


def _drilled(construct) -> tuple:  # type: ignore[no-untyped-def]
    from src.tools.fabrication.kit import KitUnavailable

    try:
        return ("face", construct())
    except KitUnavailable as exc:
        return ("refused", type(exc).__name__, str(exc))


@pytest.mark.parametrize("chord_m", CHORDS_M)
@pytest.mark.parametrize("extra", ["pin only", "pin, lead and lightening holes"])
def test_drilling_the_pin_after_the_other_holes_is_drilling_them_all_at_once(chord_m: float, extra: str) -> None:
    from src.tools.aero_cad.airfoil_geometry import load_airfoil
    from src.tools.fabrication.rib_outline import Hole, camber_point, drill, notched_profile

    airfoil = load_airfoil("sd7037")
    profile = notched_profile(airfoil, chord_m, DEFAULT_FABRICATION)

    def at(fraction: float, diameter_m: float) -> Hole:
        x, y = camber_point(airfoil, chord_m, fraction)
        return Hole(x, y, diameter_m)

    spar, bolt = at(0.25, 0.0125), at(0.40, 0.0045)
    compared = 0
    for fraction in PIN_FRACTIONS:
        for rod in PIN_RODS_M:
            pin = at(fraction, rod + DEFAULT_FABRICATION.fit_clearance_m)
            moving = (pin,) if extra == "pin only" else (pin, at(0.62, 0.008), at(0.70, 0.006), at(0.80, 0.004))
            holes = (spar, *moving[:1], bolt, *moving[1:])
            old = _drilled(lambda: drill(profile, holes, "WR-01"))  # the old construction: every hole in one cut
            new = _drilled(lambda: drill(drill(profile, (spar, bolt), "WR-01"), moving, "WR-01"))
            if old[0] == "face" and new[0] == "face":
                assert _face_record(new[1], holes) == _face_record(old[1], holes), (chord_m, fraction, rod, extra)
                compared += 1
            else:
                assert new == old, (chord_m, fraction, rod, extra)
    assert compared > 0


def _old_root_pin_check(layout, airfoil, spar, settings, outlines) -> tuple[float, Optional[str]]:  # type: ignore[no-untyped-def]
    """`wing_parts.root_pin_check` as it was before fix round 1: the whole root doubler built (every hole in one cut,
    `_root_rib`, the kit's own construction) for every candidate pin."""
    from src.tools.fabrication import wing_parts
    from src.tools.fabrication.kit import KitUnavailable
    from src.tools.fabrication.pin_holes import check_edge_distance, edge_distance_m

    _, spar_drilled = outlines
    label = wing_parts._label("WR-", 0)
    pin = wing_parts._root_hole(layout, airfoil, spar, settings, spar.pin.chord_fraction, spar.pin.rod_m)
    bolt = wing_parts._root_bolt_hole(layout, airfoil, spar, settings)
    to_bolt = math.hypot(pin.x_m - bolt.x_m, pin.y_m - bolt.y_m) - bolt.diameter_m / 2.0
    edge = min(edge_distance_m(pin, spar_drilled), to_bolt)
    try:
        check_edge_distance(label, pin, edge)
        edge = edge_distance_m(pin, wing_parts._root_rib(layout, airfoil, spar, settings).outline)
        wing_parts._root_pin_boss(layout, airfoil, spar, settings)
        wing_parts._nut_plate(layout, airfoil, spar, settings)
    except KitUnavailable as exc:
        return edge / pin.diameter_m, str(exc)
    return edge / pin.diameter_m, None


@pytest.fixture(params=["g1_kit_inputs"])  # Task 16: g2 (a VTOL, round) gets no kit
def wing_inputs(request):  # type: ignore[no-untyped-def]
    """Saved g1's and g2's kit wings (g2's pin is refused at its root doubler: the search's refusals are compared too)."""
    layout, airfoil, spar, _ = request.getfixturevalue(request.param)
    return layout, airfoil, spar


def test_the_search_check_on_the_pin_free_root_is_the_old_check(wing_inputs, request) -> None:  # type: ignore[no-untyped-def]
    from src.tools.fabrication import wing_parts

    layout, airfoil, spar = wing_inputs
    outlines = wing_parts.root_spar_outlines(layout, airfoil, spar, DEFAULT_FABRICATION)
    passed = 0
    near = tuple(spar.pin.chord_fraction + step for step in NEAR_STEPS)  # round the station the search chose
    for fraction in (*PIN_FRACTIONS, *near):
        for rod in (spar.pin.rod_m, *PIN_RODS_M):
            candidate = dataclasses.replace(spar, pin=dataclasses.replace(spar.pin, chord_fraction=fraction,
                                                                          rod_m=rod))
            old = _old_root_pin_check(layout, airfoil, candidate, DEFAULT_FABRICATION, outlines)
            new = wing_parts.root_pin_check(layout, airfoil, candidate, DEFAULT_FABRICATION, outlines)
            assert new == old, (fraction, rod)
            passed += old[1] is None
    assert wing_parts.pin_free_root_cache_info().hits > 0  # the pin-independent holes were drilled once, reused
    assert passed > 0 or "g2" in request.node.name  # g1: some pass; g2's root doubler refuses every pin


def test_the_pin_free_root_is_cleared_with_the_wing_rib_cache(wing_inputs) -> None:  # type: ignore[no-untyped-def]
    from src.tools.fabrication import wing_parts

    layout, airfoil, spar = wing_inputs
    outlines = wing_parts.root_spar_outlines(layout, airfoil, spar, DEFAULT_FABRICATION)
    wing_parts.root_pin_check(layout, airfoil, spar, DEFAULT_FABRICATION, outlines)
    wing_parts.clear_wing_rib_cache()
    assert wing_parts.pin_free_root_cache_info().currsize == 0

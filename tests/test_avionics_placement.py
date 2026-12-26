"""Named avionics placed in the CAD packer (spec 7.3, ruling A4): the lumped avionics tray is replaced by the GPS on a
mast on the pod top, the pitot at the nose (pusher) or on a wing (tractor), and the flight controller, power module,
receiver and datalink air unit as boxes in the avionics bay."""

import dataclasses
from pathlib import Path

import pytest

pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.payload_catalog import payload_spec  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import cad_packer, components  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout, fuselage_radius_at  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.database.seed_data import catalog_rows  # noqa: E402
from src.tools.electrical.avionics_set import airspeed_allowance_kg  # noqa: E402
from src.tools.electrical import placement  # noqa: E402
from src.tools.electrical.wiring import WIRING_ITEM_PREFIX  # noqa: E402
from src.tools.fabrication.kit import KitUnavailable  # noqa: E402
from src.tools.sizing.mass_model import booked_systems_kg  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.cad_helpers import (RAPTOR_EPP_PUSHER_RATING_MS, _fitted_layout, _synthetic_aero,  # noqa: E402
                               _synthetic_oml)
from tests.reference_designs import CASES, DESIGN_KNOBS, LEVER_END_KNOBS, saved_kit_design  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]
TRACTOR: str = "g1"
PUSHER: str = "g1_epp_hand"  # Task 13g: the hand-launched V-tail, for the retired g1_vtail
BAY_ROLES: tuple[str, ...] = ("flight_controller", "power_module", "rc_receiver", "telemetry")
NAMED_PARTS: tuple[str, ...] = ("gps", "pitot", *BAY_ROLES)
BIG_LINK: str = "DTC BluSDR-200"  # 254 x 210 x 71 mm: far wider than a Group 1 pod
CONSTANT_SECTION: tuple[float, float] = (0.25, 0.80)  # layout.FUSELAGE_PROFILE's full-diameter stretch, of L


@pytest.fixture(scope="module")
def placed_designs(catalog: Path) -> dict[str, Design]:
    out: dict[str, Design] = {}
    for case in (TRACTOR, PUSHER):
        sizing = size_aircraft(CASES[case])
        out[case] = (sizing, select_bom(catalog, component_needs(sizing, CASES[case])))
    return out


@pytest.fixture(scope="module")
def kit_placed_designs(catalog: Path) -> dict[str, Design]:
    """As `placed_designs`, with g1 at its capacity levers' end (Task 17 group (d): at the default knobs the V_C gust
    refuses its kit; `LEVER_END_KNOBS`) and g1_epp_hand at its gust rating, where its kit builds (`DESIGN_KNOBS`)."""
    out: dict[str, Design] = {}
    for case in (TRACTOR, PUSHER):
        sizing = size_aircraft(CASES[case], LEVER_END_KNOBS.get(case) or DESIGN_KNOBS.get(case))
        out[case] = (sizing, select_bom(catalog, component_needs(sizing, CASES[case])))
    return out


def _layout(design: Design) -> AircraftLayout:
    return _fitted_layout(*design, with_propeller=True)


def _by_name(parts) -> dict:
    return {p.name: p for p in parts}


def _x_clear(part, lo: float, hi: float) -> bool:
    return part.x_max <= lo or part.x_min >= hi


def _no_kit(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(*_args: object, **_kwargs: object) -> None:
        raise KitUnavailable("forced by the test")
    monkeypatch.setattr(cad_packer, "build_kit", unavailable)


@pytest.mark.parametrize("case", [TRACTOR, PUSHER])
def test_gps_mast_on_pod_top_clear_of_prop_and_payload(case: str, placed_designs: dict[str, Design]) -> None:
    sizing, bom = placed_designs[case]
    layout = _layout(placed_designs[case])
    parts = _by_name(placement.avionics_components(sizing, bom, layout))
    mast, gps = parts["gps_mast"], parts["gps"]
    assert not mast.is_internal and not gps.is_internal
    assert mast.center_m[2] - mast.size_m[2] / 2 >= fuselage_radius_at(layout, mast.center_m[0])  # on the pod top
    assert mast.size_m[2] == pytest.approx(placement.GPS_MAST_HEIGHT_M)
    assert gps.center_m[2] - gps.size_m[2] / 2 == pytest.approx(mast.center_m[2] + mast.size_m[2] / 2)
    assert gps.mass_kg == bom.gps.mass_kg
    length = layout.fuselage_length_m
    assert CONSTANT_SECTION[0] * length <= gps.x_min and gps.x_max <= CONSTANT_SECTION[1] * length
    payload = components.payload(bom, layout)
    base_z: float = layout.fuselage_diameter_m / 2.0 + placement.GPS_MAST_FOOT_M
    if payload.is_internal:  # below the mast's foot, it blocks no band of the pod top
        assert not placement._reaches_the_mast(payload, base_z)
    else:
        assert _x_clear(gps, payload.x_min, payload.x_max)
    wing = layout.wing
    assert _x_clear(gps, wing.x_le_root_m, wing.x_le_root_m + wing.root_chord_m)
    prop = layout.propeller
    clearance = placement.gps_prop_clearance_m(prop.diameter_m)
    assert clearance >= placement.GPS_PROP_CLEARANCE_MIN_M
    clear_in_x = abs(gps.center_m[0] - prop.x_m) - gps.size_m[0] / 2 >= clearance
    clear_above = mast.center_m[2] - mast.size_m[2] / 2 - prop.z_m >= prop.diameter_m / 2 + clearance
    assert clear_in_x or clear_above


def test_pitot_nose_for_pusher_wing_for_tractor(placed_designs: dict[str, Design]) -> None:
    sizing, bom = placed_designs[PUSHER]
    layout = _layout(placed_designs[PUSHER])
    assert layout.propeller.is_pusher
    pitot = _by_name(placement.avionics_components(sizing, bom, layout))["pitot"]
    assert pitot.x_max <= 0.0 and pitot.center_m[1:] == (0.0, 0.0)  # ahead of the nose, on the axis
    expected = bom.airspeed_sensor.mass_kg + airspeed_allowance_kg(bom.airspeed_sensor)
    assert pitot.mass_kg == pytest.approx(expected)

    sizing, bom = placed_designs[TRACTOR]
    layout = _layout(placed_designs[TRACTOR])
    assert not layout.propeller.is_pusher
    pitot = _by_name(placement.avionics_components(sizing, bom, layout))["pitot"]
    y = pitot.center_m[1]
    wash = layout.propeller.diameter_m / 2 * placement.PROP_WASH_RADIUS_FACTOR
    assert wash + placement.PITOT_WASH_MARGIN_M <= y <= layout.wing.semi_span_m  # out of the wash, on the wing
    assert pitot.x_max == pytest.approx(placement.leading_edge_x_m(layout, y))  # from the LE at its station
    standoff = placement.PITOT_LE_STANDOFF_CHORDS * layout.wing.chord_at(y)  # the tip out of the wing's upwash
    assert pitot.x_min <= placement.leading_edge_x_m(layout, y) - standoff + 1e-12
    swept = dataclasses.replace(layout, wing=dataclasses.replace(layout.wing, sweep_deg=10.0))
    swept_pitot = _by_name(placement.avionics_components(sizing, bom, swept))["pitot"]
    assert swept_pitot.x_max == pytest.approx(placement.leading_edge_x_m(swept, swept_pitot.center_m[1]))
    assert swept_pitot.x_max > pitot.x_max  # the swept leading edge is further aft at the pitot's station
    assert pitot.center_m[2] == pytest.approx(layout.wing.z_at(y))
    assert not pitot.is_internal


def test_no_pitot_when_sensor_not_fitted(placed_designs: dict[str, Design]) -> None:
    sizing, bom = placed_designs[TRACTOR]
    no_sensor = bom.model_copy(update={"airspeed_sensor": None})
    names = {p.name for p in placement.avionics_components(sizing, no_sensor, _layout((sizing, no_sensor)))}
    assert "pitot" not in names
    in_line = {"power_module"} if placement.pm_at_battery(sizing, no_sensor) else set()  # T5-5: in the battery group
    assert {"gps", "gps_mast", *BAY_ROLES} - in_line <= names


def test_boxes_inside_pod_no_collisions(placed_designs: dict[str, Design], tmp_path: Path,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    _no_kit(monkeypatch)
    for case in (TRACTOR, PUSHER):
        sizing, bom = placed_designs[case]
        layout = _layout(placed_designs[case])
        oml = _synthetic_oml(layout, tmp_path / f"{case}.step")
        result = cad_packer.pack_layout(sizing, bom, _synthetic_aero(layout), layout, oml)
        parts = _by_name(result.components)
        assert set(NAMED_PARTS) <= set(parts) and "avionics_tray" not in parts
        for role in BAY_ROLES:
            assert parts[role].is_internal and components.fits_section(parts[role], layout), role
        assert result.collision_count == 0 and result.containment_violations == 0


def test_pod_grows_or_refuses_readably_when_parts_do_not_fit(placed_designs: dict[str, Design]) -> None:
    sizing, bom = placed_designs[TRACTOR]
    big = next(link for link in catalog_rows("telemetry_links") if link.name == BIG_LINK)
    with_big = bom.model_copy(update={"telemetry_link": big})
    grown = components.required_fuselage_diameter_m(sizing, with_big)
    assert grown > components.required_fuselage_diameter_m(sizing, bom)
    telemetry = _by_name(placement.avionics_bay(sizing, with_big).members)["telemetry"]
    assert grown >= 2 * telemetry.radial_extent_m / components.RADIAL_FIT_MARGIN - 1e-12
    assert (components.required_fuselage_length_m(sizing, with_big, grown)
            > components.required_fuselage_length_m(sizing, bom, grown))

    layout = _layout(placed_designs[TRACTOR])
    whole_pod_wing = dataclasses.replace(layout.wing, x_le_root_m=0.0, root_chord_m=layout.fuselage_length_m)
    with pytest.raises(placement.AvionicsPlacementError, match="GPS mast"):
        placement.avionics_components(sizing, bom, dataclasses.replace(layout, wing=whole_pod_wing))
    stub_wing = dataclasses.replace(layout.wing, semi_span_m=layout.propeller.diameter_m / 2)
    with pytest.raises(placement.AvionicsPlacementError, match="pitot"):
        placement.avionics_components(sizing, bom, dataclasses.replace(layout, wing=stub_wing))


def test_balance_includes_named_parts(placed_designs: dict[str, Design], tmp_path: Path,
                                      monkeypatch: pytest.MonkeyPatch) -> None:
    _no_kit(monkeypatch)
    sizing, bom = placed_designs[TRACTOR]
    layout = _layout(placed_designs[TRACTOR])
    result = cad_packer.pack_layout(sizing, bom, _synthetic_aero(layout), layout,
                                    _synthetic_oml(layout, tmp_path / "o.step"))
    items = _by_name(result.mass_items)
    assert all(items[name].mass_kg > 0 for name in NAMED_PARTS)
    # Servos apart from wiring; the routed wiring (Task 5) replaces sizing's estimate at the bay.
    assert placement.WIRING_ITEM not in items
    routed = sum(i.mass_kg for i in result.mass_items if i.name.startswith(WIRING_ITEM_PREFIX))
    assert routed == pytest.approx(sum(r.mass_kg for r in result.wiring)) and routed > 0
    assert items[placement.SYSTEMS_ITEM].mass_kg == pytest.approx(
        booked_systems_kg(sizing.empty_mass_breakdown, sizing.mtow_kg) - sizing.empty_mass_breakdown["wiring"])
    systems = items[placement.SYSTEMS_ITEM].mass_kg + routed
    assert sum(items[n].mass_kg for n in NAMED_PARTS) == pytest.approx(sizing.avionics_mass_kg)  # nothing lumped
    total = cad_packer.sized_airframe_mass_kg(sizing) + sum(c.mass_kg for c in result.components) + systems
    assert result.mass.mass_kg == pytest.approx(total, rel=1e-9)
    moment = sum(i.mass_kg * i.cg_m[0] for i in result.mass_items)
    assert result.mass.cg_m[0] == pytest.approx(moment / result.mass.mass_kg)


def test_legacy_bom_keeps_the_lumped_tray() -> None:
    _, sizing, bom = saved_kit_design("g1")  # bom.json written before named avionics
    bay = placement.avionics_bay(sizing, bom)
    assert [m.name for m in bay.members] == ["avionics_tray"] and bay.systems_kg == bay.wiring_kg == 0.0
    assert bay.envelope.mass_kg == pytest.approx(
        sizing.avionics_mass_kg + booked_systems_kg(sizing.empty_mass_breakdown, sizing.mtow_kg))
    assert [p.name for p in placement.avionics_components(sizing, bom, _fitted_layout(sizing, bom))] == ["avionics_tray"]


def test_partial_named_avionics_bom_is_refused_readably(placed_designs: dict[str, Design]) -> None:
    sizing, bom = placed_designs[TRACTOR]
    partial = bom.model_copy(update={"rc_receiver": None})
    with pytest.raises(placement.IncompleteAvionicsError, match="missing: rc_receiver"):
        placement.avionics_bay(sizing, partial)


def test_bay_composite_cg_is_where_the_packer_books_it(placed_designs: dict[str, Design]) -> None:
    sizing, bom = placed_designs[TRACTOR]
    bay = placement.avionics_bay(sizing, bom)
    center = (0.5, 0.0, 0.0)
    items = [m.mass_item() for m in bay.placed(center)] + list(bay.systems_items(center))
    moment = sum(i.mass_kg * i.cg_m[0] for i in items)
    assert sum(i.mass_kg for i in items) == pytest.approx(bay.envelope.mass_kg)
    assert moment / bay.envelope.mass_kg == pytest.approx(center[0] + bay.cg_offset_m)


def test_external_avionics_inside_a_surface_count_as_interference(placed_designs: dict[str, Design]) -> None:
    import build123d as bd

    sizing, bom = placed_designs[TRACTOR]
    layout = _layout(placed_designs[TRACTOR])
    parts = _by_name(placement.avionics_components(sizing, bom, layout))
    gps = parts["gps"]
    clear = bd.Pos(gps.center_m[0], 0.0, -1.0) * bd.Box(0.1, 0.1, 0.1)  # far below the puck
    covering = bd.Pos(*gps.center_m) * bd.Box(0.3, 0.3, 0.3)  # e.g. a fin root the bands missed
    assert placement.external_interference(list(parts.values()), clear) == 0
    assert placement.external_interference([gps], covering) == 1


@pytest.mark.parametrize("case", [TRACTOR, PUSHER])
def test_kit_openings_stay_clear_of_the_gps_mast_and_pitot(case: str, kit_placed_designs: dict[str, Design]) -> None:
    """The external avionics change no kit part: the formers and crutch cut nothing for the mast (its foot stands
    half a gap above the skin) or the pusher's nose pitot (ahead of the nose)."""
    from src.tools.aero_cad.airfoil_geometry import load_airfoil
    from src.tools.fabrication.build_kit import build_kit
    from src.schemas.fabrication import DEFAULT_FABRICATION

    sizing, bom = kit_placed_designs[case]
    layout = _layout(kit_placed_designs[case])
    fixed = [components.payload(bom, layout), components.cruise_motor(bom, layout)]
    airfoil = load_airfoil(layout.airfoil)
    plain = build_kit(sizing, layout, airfoil, fixed, DEFAULT_FABRICATION)
    external = placement.external_avionics(bom, layout, fixed[0])
    with_avionics = build_kit(sizing, layout, airfoil, [*fixed, *external],
                              DEFAULT_FABRICATION)
    assert {p.label: round(p.outline.area, 12) for p in plain.parts} == \
        {p.label: round(p.outline.area, 12) for p in with_avionics.parts}


def test_epp_example_kit_builds_on_the_gated_pod(catalog: Path) -> None:
    """Ruling T4-1: the kit pod grows until every kit check passes, so the user's EPP example (the V-tail pusher)
    builds its kit (it was refused on the overwrap / payload crutch rails at the slider-fit pod)."""
    from src.schemas.fabrication import DEFAULT_FABRICATION
    from tests.cad_helpers import epp_case

    case = epp_case(catalog, "single_boom_vtail_pusher", DEFAULT_FABRICATION,
                    gust_rating_ms=RAPTOR_EPP_PUSHER_RATING_MS)
    assert case.kit is not None, case.refusal
    assert case.layout.fuselage_diameter_m > 0.14  # the overwrap needs about 0.145 m at the default station


def test_gps_refused_readably_when_the_constant_section_is_shorter_than_the_puck(
        placed_designs: dict[str, Design]) -> None:
    """Review M11: the refusal states the section and the footprint in that order, the section the shorter."""
    import re

    sizing, bom = placed_designs[TRACTOR]
    layout = _layout(placed_designs[TRACTOR])
    # 55 mm constant section
    stub = dataclasses.replace(layout, pod=PodShape.round_pod(layout.fuselage_diameter_m, 0.1))
    with pytest.raises(placement.AvionicsPlacementError) as refused:
        placement.gps_parts(bom, stub)
    match = re.search(r"constant section \(([\d.]+) m\) is shorter than the ([\d.]+) m GPS footprint",
                      str(refused.value))
    assert match is not None, str(refused.value)
    section, footprint = (float(v) for v in match.groups())
    assert section == pytest.approx(0.055, abs=1e-3) and footprint == pytest.approx(bom.gps.length_m, abs=1e-3)
    assert section < footprint


def _with_payload(design: Design, model: str) -> Design:
    sizing, bom = design
    return sizing, bom.model_copy(update={"payload": payload_spec(model), "payload_booked": None})


def test_internal_payload_does_not_block_the_gps_mast(kit_designs: dict) -> None:
    sizing, bom = _with_payload(kit_designs["g1"], "Multispectral 5-band camera")  # inside, below the mast's foot
    layout = _layout((sizing, bom))
    base_z: float = layout.fuselage_diameter_m / 2.0 + placement.GPS_MAST_FOOT_M
    assert "payload" not in {what for what, _, _ in placement._blocked_bands(bom, layout, base_z)}
    _, turret = _with_payload((sizing, bom), "SIYI ZT30")
    assert "payload" in {what for what, _, _ in placement._blocked_bands(turret, layout, base_z)}


def test_the_gps_mast_stands_on_the_top_of_a_flat_pod(placed_designs: dict[str, Design]) -> None:
    """The mast's foot is half the pod's height up, whatever its width."""
    _, bom = placed_designs[TRACTOR]
    layout = _layout(placed_designs[TRACTOR])
    width = layout.pod.width_m
    flat = dataclasses.replace(layout, pod=PodShape.flat(width, 0.8 * width, layout.pod.length_m))
    mast, _ = placement.gps_parts(bom, flat)
    assert mast.center_m[2] - mast.size_m[2] / 2 == pytest.approx(0.4 * width + placement.GPS_MAST_FOOT_M)

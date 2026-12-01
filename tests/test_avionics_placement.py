"""Named avionics placed in the CAD packer (spec 7.3, ruling A4): the lumped avionics tray is replaced by the GPS on a
mast on the pod top, the pitot at the nose (pusher) or on a wing (tractor), and the flight controller, power module,
receiver and datalink air unit as boxes in the avionics bay."""

import dataclasses
from pathlib import Path

import pytest

pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import cad_packer, components  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout, fuselage_radius_at  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.database.seed_data import catalog_rows  # noqa: E402
from src.tools.electrical import placement  # noqa: E402
from src.tools.fabrication.kit import KitUnavailable  # noqa: E402
from src.tools.sizing.mass_model import booked_systems_kg  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from tests.cad_helpers import _fitted_layout, _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.reference_designs import CASES, saved_kit_design  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]
TRACTOR: str = "g1"
PUSHER: str = "g1_vtail"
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
    assert _x_clear(gps, payload.x_min, payload.x_max)
    wing = layout.wing
    assert _x_clear(gps, wing.x_le_root_m, wing.x_le_root_m + wing.root_chord_m)
    prop = layout.propeller
    clear_in_x = abs(gps.center_m[0] - prop.x_m) - gps.size_m[0] / 2 >= placement.PROP_CLEARANCE_M
    clear_above = mast.center_m[2] - mast.size_m[2] / 2 - prop.z_m >= prop.diameter_m / 2 + placement.PROP_CLEARANCE_M
    assert clear_in_x or clear_above


def test_pitot_nose_for_pusher_wing_for_tractor(placed_designs: dict[str, Design]) -> None:
    sizing, bom = placed_designs[PUSHER]
    layout = _layout(placed_designs[PUSHER])
    assert layout.propeller.is_pusher
    pitot = _by_name(placement.avionics_components(sizing, bom, layout))["pitot"]
    assert pitot.x_max <= 0.0 and pitot.center_m[1:] == (0.0, 0.0)  # ahead of the nose, on the axis
    expected = bom.airspeed_sensor.mass_kg + placement.airspeed_allowance_kg(bom.airspeed_sensor)
    assert pitot.mass_kg == pytest.approx(expected)

    sizing, bom = placed_designs[TRACTOR]
    layout = _layout(placed_designs[TRACTOR])
    assert not layout.propeller.is_pusher
    pitot = _by_name(placement.avionics_components(sizing, bom, layout))["pitot"]
    y = pitot.center_m[1]
    wash = layout.propeller.diameter_m / 2 * placement.PROP_WASH_RADIUS_FACTOR
    assert wash + placement.PITOT_WASH_MARGIN_M <= y <= layout.wing.semi_span_m  # out of the wash, on the wing
    assert pitot.x_max == pytest.approx(layout.wing.x_le_root_m)  # ahead of the leading edge
    assert pitot.center_m[2] == pytest.approx(layout.wing.z_at(y))
    assert not pitot.is_internal


def test_no_pitot_when_sensor_not_fitted(placed_designs: dict[str, Design]) -> None:
    sizing, bom = placed_designs[TRACTOR]
    no_sensor = bom.model_copy(update={"airspeed_sensor": None})
    names = {p.name for p in placement.avionics_components(sizing, no_sensor, _layout((sizing, no_sensor)))}
    assert "pitot" not in names
    assert {"gps", "gps_mast", *BAY_ROLES} <= names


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
            assert parts[role].is_internal and components.fits_radially(parts[role], layout), role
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
    systems = items[placement.SYSTEMS_ITEM].mass_kg
    assert systems == pytest.approx(booked_systems_kg(sizing.empty_mass_breakdown, sizing.mtow_kg))
    assert sum(items[n].mass_kg for n in NAMED_PARTS) == pytest.approx(sizing.avionics_mass_kg)  # nothing lumped
    total = cad_packer.sized_airframe_mass_kg(sizing) + sum(c.mass_kg for c in result.components) + systems
    assert result.mass.mass_kg == pytest.approx(total, rel=1e-9)
    moment = sum(i.mass_kg * i.cg_m[0] for i in result.mass_items)
    assert result.mass.cg_m[0] == pytest.approx(moment / result.mass.mass_kg)


def test_legacy_bom_keeps_the_lumped_tray() -> None:
    _, sizing, bom = saved_kit_design("g1")  # bom.json written before named avionics
    bay = placement.avionics_bay(sizing, bom)
    assert [m.name for m in bay.members] == ["avionics_tray"] and bay.systems_kg == 0.0
    assert bay.envelope.mass_kg == pytest.approx(
        sizing.avionics_mass_kg + booked_systems_kg(sizing.empty_mass_breakdown, sizing.mtow_kg))
    assert [p.name for p in placement.avionics_components(sizing, bom, _fitted_layout(sizing, bom))] == ["avionics_tray"]

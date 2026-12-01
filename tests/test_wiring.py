"""Routed wiring and the connection table (spec 7.3, rulings A2, A3): runs from the packed positions along the
fuselage, then out along the wing or boom; gauge from the run's current (ampacity table), mass per metre per gauge,
connectors by current class; `electrical/connections.csv` for every packed design, a build-sheet "Electrical" section
only when a kit exists."""

import csv
from pathlib import Path

import pytest

pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import cad_packer  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.electrical import ampacity, wiring  # noqa: E402
from src.tools.electrical.placement import WIRING_ITEM  # noqa: E402
from src.tools.fabrication.kit import KitUnavailable  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from tests.cad_helpers import _fitted_layout, _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.reference_designs import CASES  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]
CSV_COLUMNS: tuple[str, ...] = ("from", "to", "voltage_v", "current_a", "gauge_awg", "length_m", "connector")
TOLERANCE_CASES: tuple[str, ...] = ("g1", "g2", "g3", "g1_epp_hand")
KIT_CASE: str = "g1_epp_hand"  # builds its EPP kit


def _no_kit(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(*_args: object, **_kwargs: object) -> None:
        raise KitUnavailable("forced by the test")
    monkeypatch.setattr(cad_packer, "build_kit", unavailable)


@pytest.fixture(scope="module")
def wired(catalog: Path) -> dict[str, Design]:
    out: dict[str, Design] = {}
    for case in TOLERANCE_CASES:
        sizing = size_aircraft(CASES[case])
        out[case] = (sizing, select_bom(catalog, component_needs(sizing, CASES[case])))
    return out


def _layout(design: Design) -> AircraftLayout:
    return _fitted_layout(*design, with_propeller=True)


@pytest.fixture(scope="module")
def packed(wired: dict[str, Design], tmp_path_factory: pytest.TempPathFactory) -> dict[str, cad_packer.PackingResult]:
    """Each case packed on the shell model (no kit) against a synthetic OML."""
    patch = pytest.MonkeyPatch()
    _no_kit(patch)
    try:
        out: dict[str, cad_packer.PackingResult] = {}
        for case, (sizing, bom) in wired.items():
            layout = _layout((sizing, bom))
            oml = _synthetic_oml(layout, tmp_path_factory.mktemp(case) / "oml.step")
            out[case] = cad_packer.pack_layout(sizing, bom, _synthetic_aero(layout), layout, oml)
        return out
    finally:
        patch.undo()


def _route_m(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum(abs(p - q) for p, q in zip(a, b))


def _gauge(awg: int) -> ampacity.Gauge:
    return next(g for g in ampacity.AWG_TABLE if g.awg == awg)


def test_gauge_from_current_and_ampacity() -> None:
    assert ampacity.gauge_for(40.0).awg == 12  # chassis ampacity 41 A
    assert ampacity.gauge_for(41.5).awg == 10
    assert ampacity.gauge_for(1.0).awg == ampacity.SIGNAL_AWG
    twelve = ampacity.gauge_for(40.0)
    assert ampacity.routed_mass_kg_per_m(twelve) == pytest.approx(0.0432)  # HELUKABEL UL 3135, 43.2 kg/km
    assert not ampacity.mass_is_estimate(twelve)
    eight = ampacity.gauge_for(70.0)
    assert ampacity.mass_is_estimate(eight)
    assert ampacity.routed_mass_kg_per_m(eight) > ampacity.routed_mass_kg_per_m(ampacity.gauge_for(50.0))
    assert [ampacity.connector_for(a, 25.2) for a in (10.0, 25.0, 40.0, 70.0, 120.0)] == [
        "XT30", "XT60", "XT90", "AS150", "AS300"]
    assert "builder supplies" in ampacity.connector_for(400.0, 25.2)
    hv = ampacity.connector_for(50.0, 210.0)
    assert "HV connector" in hv and "210 V" in hv and "XT" not in hv


def test_run_lengths_follow_routes(wired: dict[str, Design], packed: dict[str, cad_packer.PackingResult]) -> None:
    result = packed["g2"]
    runs = result.wiring
    assert runs, "a design with named avionics and a matched set has routed wiring"
    by_name = {c.name: c for c in result.components}
    for run in runs:
        legs = sum(_route_m(a, b) for a, b in zip(run.path_m, run.path_m[1:]))
        assert run.length_m == pytest.approx(legs)
        assert run.length_m == pytest.approx(_route_m(run.path_m[0], run.path_m[-1]))  # no detours
        per_m = ampacity.routed_mass_kg_per_m(_gauge(run.gauge_awg))
        assert run.mass_kg == pytest.approx(run.length_m * run.conductors * per_m)
        if run.current_a is not None:
            assert _gauge(run.gauge_awg).ampacity_a >= run.current_a
    cruise = next(r for r in runs if r.to_part == "cruise_motor" and r.kind == "power")
    assert cruise.from_part == "power_module"
    assert cruise.path_m[0] == pytest.approx(by_name["power_module"].center_m)
    assert cruise.path_m[-1] == pytest.approx(by_name["cruise_motor"].center_m)
    assert cruise.path_m[1][1:] == pytest.approx(cruise.path_m[0][1:])  # along the fuselage first
    lift = [r for r in runs if r.to_part.startswith("vtol_motor_") and r.kind == "power"]
    assert len(lift) == 4 and all(r.path_m[-1] == pytest.approx(by_name[r.to_part].center_m) for r in lift)
    semi = _layout(wired["g2"]).wing.semi_span_m
    ailerons = [r for r in runs if r.to_part.startswith("aileron_servo")]
    assert sorted(r.path_m[-1][1] for r in ailerons) == pytest.approx(
        [-wiring.AILERON_SERVO_SPAN_FRACTION * semi, wiring.AILERON_SERVO_SPAN_FRACTION * semi])
    assert {r.from_part for r in runs if r.to_part in ("gps", "rc_receiver")} == {"flight_controller"}


def test_packer_books_routed_wiring(packed: dict[str, cad_packer.PackingResult]) -> None:
    result = packed["g1"]
    items = [i for i in result.mass_items if i.name.startswith(wiring.WIRING_ITEM_PREFIX)]
    assert len(items) == len(result.wiring)
    assert sum(i.mass_kg for i in items) == pytest.approx(sum(r.mass_kg for r in result.wiring))
    assert WIRING_ITEM not in {i.name for i in result.mass_items}  # the estimate is replaced, not added


def test_current_beyond_every_gauge_is_readable(wired: dict[str, Design],
                                                packed: dict[str, cad_packer.PackingResult]) -> None:
    sizing, bom = wired["g1"]
    match = sizing.propulsion_match
    huge = match.model_copy(update={"operating_points": tuple(
        p.model_copy(update={"electrical_power_w": p.electrical_power_w * 1_000.0}) for p in match.operating_points)})
    with pytest.raises(ampacity.WiringError, match="exceeds every gauge"):
        wiring.route_wiring(packed["g1"].components, _layout(wired["g1"]), huge, sizing.avionics_set,
                            bom.payload.power_w)
    with pytest.raises(ampacity.WiringError, match="insulation"):
        ampacity.check_insulation(ampacity.WIRE_INSULATION_RATING_V + 1.0)


def test_hv_bus_gets_builder_supplied_connector(packed: dict[str, cad_packer.PackingResult]) -> None:
    power = [r for r in packed["g3"].wiring if r.kind != "signal"]
    assert power and all(r.voltage_v > ampacity.SELV_LIMIT_V for r in power)
    assert all("HV connector" in r.connector and "XT" not in r.connector and "AS" not in r.connector
               for r in power)
    assert any(r.from_part == "generator" for r in power)  # the hybrid's generator lead is routed


def test_connections_csv_columns(packed: dict[str, cad_packer.PackingResult], tmp_path: Path) -> None:
    runs = packed["g1"].wiring
    path = wiring.write_connections_csv(runs, tmp_path / "electrical" / "connections.csv")
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert tuple(rows[0][:len(CSV_COLUMNS)]) == CSV_COLUMNS
    assert len(rows) == len(runs) + 1
    first = dict(zip(rows[0], rows[1]))
    assert first["from"] == runs[0].from_part
    assert float(first["length_m"]) == pytest.approx(runs[0].length_m, abs=1e-3)


def test_csv_written_without_a_kit(packed: dict[str, cad_packer.PackingResult], tmp_path: Path) -> None:
    result = packed["g3"]
    assert result.kit is None
    art = cad_packer.export_artifacts(result, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    assert art.build_sheet_path is None
    assert Path(art.connections_path) == tmp_path / "electrical" / "connections.csv"
    assert Path(art.connections_path).is_file()
    assert art.routed_wiring_kg == pytest.approx(sum(r.mass_kg for r in result.wiring))


def test_build_sheet_electrical_section_with_kit(wired: dict[str, Design], tmp_path: Path) -> None:
    sizing, bom = wired[KIT_CASE]
    layout = _layout(wired[KIT_CASE])
    result = cad_packer.pack_layout(sizing, bom, _synthetic_aero(layout), layout,
                                    _synthetic_oml(layout, tmp_path / "oml.step"))
    assert result.kit is not None, result.kit_warning
    art = cad_packer.export_artifacts(result, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    assert art.build_sheet_path is not None and art.connections_path is not None
    section = Path(art.build_sheet_path).read_text(encoding="utf-8").split("## Electrical", 1)[1]
    run = result.wiring[0]
    assert run.from_part in section and run.connector in section and "connections.csv" in section


def test_routed_vs_sizing_wiring_within_tolerance(wired: dict[str, Design],
                                                  packed: dict[str, cad_packer.PackingResult]) -> None:
    """Ruling A2: the routed runs on the estimate's mass per metre within ROUTED_GEOMETRY_TOL of the estimate, and the
    routed total within ROUTED_VS_ESTIMATE_TOL (basis at the constants in wiring.py)."""
    for case in TOLERANCE_CASES:
        estimate = wired[case][0].estimated_wiring_kg
        runs = packed[case].wiring
        routed = sum(r.mass_kg for r in runs)
        same_basis = wiring.mass_at_estimate_basis_kg(runs)
        assert estimate is not None and estimate > 0
        assert abs(same_basis - estimate) <= wiring.ROUTED_GEOMETRY_TOL * estimate, (case, same_basis, estimate)
        assert abs(routed - estimate) <= wiring.ROUTED_VS_ESTIMATE_TOL * estimate, (case, routed, estimate)


def test_connection_table_is_downloadable(tmp_path: Path) -> None:
    from src.ui.presenters import downloadable_files  # noqa: PLC0415

    table = tmp_path / "electrical" / "connections.csv"
    table.parent.mkdir()
    table.write_text("from,to\n", encoding="utf-8")
    (tmp_path / "sizing.json").write_text("{}", encoding="utf-8")
    assert [p.name for p in downloadable_files(tmp_path)] == ["sizing.json", "connections.csv"]

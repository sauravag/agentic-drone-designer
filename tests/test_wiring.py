"""Routed wiring and the connection table (spec 7.3, rulings A2, A3, T5-1..T5-10): one run set shared with sizing's
estimate (distribution node at the battery), gauged on continuous current with the peak, connector rated wire,
voltage drop and HV insulation floor checked; `electrical/connections.csv` for every packed design, a build-sheet
"Electrical" section only when a kit exists."""

import csv
from pathlib import Path

import pytest

pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.state import CADArtifacts, SizingOutput  # noqa: E402
from src.tools.aero_cad import cad_packer  # noqa: E402
from src.tools.aero_cad.build import OmlAnalysis, balance_design  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.electrical import ampacity, placement, run_set, wiring  # noqa: E402
from src.tools.electrical.wiring_estimate import estimated_wiring_kg  # noqa: E402
from src.tools.fabrication.kit import KitUnavailable  # noqa: E402
from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: E402
from src.ui import design_archive  # noqa: E402
from src.tools.electrical.wiring import PLUG_KG, bought_mm  # noqa: E402
from tests.cad_helpers import _fitted_layout, _synthetic_aero, _synthetic_oml  # noqa: E402
from tests.reference_designs import CASES, DESIGN_KNOBS  # noqa: E402

Design = tuple[SizingOutput, SelectedBOM]
CSV_COLUMNS: tuple[str, ...] = ("from", "to", "voltage_v", "current_a", "gauge_awg", "length_m", "connector")
TOLERANCE_CASES: tuple[str, ...] = ("g1", "g2", "g3", "g1_epp_hand")
BALANCED_CASES: tuple[str, ...] = ("g1", "g3")  # the widest gap before T5-1 (g1) and the HV hybrid (g3)
# Kit-fix ruling K-17 (Task 4 fix round 1): with the 20 kg booked payload placed instead of the 28 kg class, g3's
# synthetic balance search ends at its packing jump (SM 0.030 at station 0.425, 0.352 at 0.431), as the real-OML
# pipeline already does at default settings (test_aero_cad.UNBALANCED_CASES); its wiring is still compared there.
# Payload placement Phase A (Task 4): g3's untyped Custom payload now rides inside, its station solved with the
# sliders, and its synthetic search balances again: no case is left unbalanced.
UNBALANCED_SEARCH_CASES: frozenset[str] = frozenset()
KIT_CASE: str = "g1"  # the one reference with a kit (Task 16: only a flat pod gets one)
RATING_SLACK: float = 1.0 + 1e-9  # a pack at exactly a part's rating (series x 4.2 V) rounds past it


def _no_kit(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(*_args: object, **_kwargs: object) -> None:
        raise KitUnavailable("forced by the test")
    monkeypatch.setattr(cad_packer, "build_kit", unavailable)


@pytest.fixture(scope="module")
def wired(catalog: Path) -> dict[str, Design]:
    out: dict[str, Design] = {}
    for case in TOLERANCE_CASES:
        sizing = size_aircraft(CASES[case], DESIGN_KNOBS.get(case))  # Task 17: g1_epp_hand at its gust rating
        out[case] = (sizing, select_bom(catalog, component_needs(sizing, CASES[case])))
    return out


def _layout(design: Design) -> AircraftLayout:
    return _fitted_layout(*design, with_propeller=True)


@pytest.fixture(scope="module")
def packed(wired: dict[str, Design], tmp_path_factory: pytest.TempPathFactory) -> dict[str, cad_packer.PackingResult]:
    """Each case packed on the shell model (no kit) against a synthetic OML at the default wing station."""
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


@pytest.fixture(scope="module")
def balanced(wired: dict[str, Design], tmp_path_factory: pytest.TempPathFactory) -> dict[str, cad_packer.PackingResult]:
    """BALANCED_CASES through the balance search (synthetic aero/OML), as the exported design."""
    out: dict[str, cad_packer.PackingResult] = {}
    for case in BALANCED_CASES:
        sizing, bom = wired[case]
        folder = tmp_path_factory.mktemp(f"{case}_balanced")

        def analyse(layout: AircraftLayout, folder: Path = folder) -> OmlAnalysis:
            return OmlAnalysis(_synthetic_aero(layout), folder / "oml.vsp3", _synthetic_oml(layout, folder / "o.step"))

        out[case] = balance_design(sizing, bom, analyse).packing
    return out


def _route_m(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum(abs(p - q) for p, q in zip(a, b))


def _load(current: float, peak: float, volts: float = 25.2, conductors: int = 2,
          transients: tuple[float, ...] = ()) -> run_set.Load:
    return run_set.Load("a", "b", "power", volts, volts, current, peak, conductors, "class", "", transients)


def _rating(run: run_set.WireRun) -> float:
    return ampacity.derated_ampacity_a(ampacity.GAUGE_BY_AWG[run.gauge_awg], run.conductors)


def _path(length_m: float) -> tuple[run_set.Vec3, ...]:
    return run_set.route_path((0.0, 0.0, 0.0), (length_m, 0.0, 0.0))


# ---------------------------------------------------------------------------------------- ratings ---
def _rated(current_a: float, conductors: int = 1) -> ampacity.Gauge:
    """The lightest gauge whose derated ampacity covers `current_a` (what `run_set._gauge` checks first)."""
    return next(g for g in ampacity.AWG_TABLE if ampacity.derated_ampacity_a(g, conductors) >= current_a)


def test_gauge_from_current_and_ampacity() -> None:
    assert _rated(40.0).awg == 12  # free-air chassis ampacity 41 A
    assert _rated(30.0, conductors=2).awg == 12  # 14 AWG: 32 A x 0.825 bundle derate = 26.4 A
    assert _rated(1.0).awg == ampacity.SIGNAL_AWG
    assert _rated(3.0).awg == 24  # PowerStream 24 AWG chassis 3.5 A (final review M4)
    twelve = _rated(40.0)
    assert twelve.mass_kg_per_m == pytest.approx(0.0432)  # HELUKABEL UL 3135, 43.2 kg/km: one basis (T5-1)
    assert not ampacity.mass_is_estimate(twelve)
    assert ampacity.mass_is_estimate(ampacity.SIGNAL_GAUGE)  # 26 AWG: the 24 AWG row as an upper bound
    assert ampacity.mass_is_estimate(_rated(70.0))
    names = [ampacity.connector_for(a, a, 25.2).text for a in (10.0, 25.0, 40.0, 70.0, 120.0)]
    assert names == ["XT30", "XT60", "XT90", "AS150", "AS300"]
    assert ampacity.connector_for(20.0, 70.0, 25.2).text == "XT90"  # the 70 A peak is over XT60's 60 A burst
    assert "builder supplies" in ampacity.connector_for(400.0, 400.0, 25.2).text
    hv = ampacity.connector_for(50.0, 60.0, 210.0)
    assert "HV connector" in hv.text and "210 V" in hv.text and "XT" not in hv.text and hv.min_awg is None


def test_gauge_on_continuous_with_peak_rated_wire_drop_and_hv_floor() -> None:
    peak = run_set.size_run(_load(10.0, 25.0), _path(0.1))
    assert peak.connector == "XT30" and peak.gauge_awg <= 18  # XT30 is rated on 18 AWG: the minimum gauge
    assert run_set.size_run(_load(10.0, 35.0), _path(0.1)).connector == "XT60"  # 35 A peak over XT30's 30 A burst
    xt60 = run_set.size_run(_load(16.0, 16.0), _path(0.1))
    assert xt60.connector == "XT60" and xt60.gauge_awg <= 12
    short, long = run_set.size_run(_load(10.0, 10.0), _path(0.1)), run_set.size_run(_load(10.0, 10.0), _path(5.0))
    assert long.gauge_awg < short.gauge_awg and long.drop_pct <= 100 * ampacity.CONTINUOUS_DROP_LIMIT + 1e-9
    hv = run_set.size_run(_load(0.5, 0.5, volts=206.0), _path(1.0))
    assert hv.gauge_awg <= ampacity.HV_MIN_AWG  # never thinner than the sourced 600 V insulation row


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


def test_internal_payload_wires_from_the_constant_section_centre(wired: dict[str, Design]) -> None:
    """The internal payload's nominal station is the constant section's centre; None keeps the nose bay."""
    from src.tools.aero_cad.layout import NOSE_BAY_START_FRACTION  # noqa: PLC0415
    from src.tools.electrical.wiring_estimate import (INTERNAL_PAYLOAD_FRACTION, WiringGeometry,  # noqa: PLC0415
                                                      nominal_positions, wiring_geometry)
    from src.tools.cost.wiring_runs import _geometry  # noqa: PLC0415
    from src.tools.sizing.layouts import layout_spec  # noqa: PLC0415

    assert INTERNAL_PAYLOAD_FRACTION == pytest.approx(0.525)
    internal = WiringGeometry(1.0, 1.0, 0.8, 0.5, 0.0, 0, payload_x_m=0.525)
    nose = WiringGeometry(1.0, 1.0, 0.8, 0.5, 0.0, 0)
    assert nominal_positions(internal)["payload"][0] == pytest.approx(0.525)
    assert nominal_positions(nose)["payload"][0] == pytest.approx(NOSE_BAY_START_FRACTION)
    sizing, _ = wired["g1"]
    geom = _geometry(sizing)
    spec = layout_spec("pod_boom_tractor")
    inside = wiring_geometry(geom, (), spec, 0, 0.0, payload_internal=True)
    outside = wiring_geometry(geom, (), spec, 0, 0.0)
    assert inside.payload_x_m == pytest.approx(0.525 * geom.fuselage_length_m)
    assert outside.payload_x_m is None


def test_sizing_refuses_what_routing_refuses(wired: dict[str, Design]) -> None:
    """I4: the battery lead and the insulation check are in sizing's run set, so the settled pass refuses."""
    from src.tools.electrical.wiring_estimate import WiringGeometry  # noqa: PLC0415

    sizing, _ = wired["g1"]
    match = sizing.propulsion_match
    geometry = WiringGeometry(1.0, 1.0, 0.8, 0.5, 0.0, 0)
    big_battery = match.model_copy(update={"operating_points": tuple(
        p.model_copy(update={"electrical_power_w": p.electrical_power_w * 60.0}) for p in match.operating_points)})
    with pytest.raises(ampacity.WiringError, match="battery -> "):
        estimated_wiring_kg(geometry, big_battery, sizing.avionics_set)
    assert estimated_wiring_kg(geometry, big_battery, sizing.avionics_set, strict=False) > 0  # intermediate pass
    hv = match.model_copy(update={"series": 200})
    with pytest.raises(ampacity.WiringError, match="insulation"):
        estimated_wiring_kg(geometry, hv, sizing.avionics_set)


def test_transient_passes_adiabatically_where_the_continuous_rating_would_fail() -> None:
    """T5-11: a 130 A transient on a 73 A feed (g3's lift feeds) is checked by adiabatic heating over the burst
    window, not against the continuous rating."""
    run = run_set.size_run(_load(73.0, 130.0, volts=50.0, transients=(130.0,)), _path(0.5))
    gauge = ampacity.GAUGE_BY_AWG[run.gauge_awg]
    assert _rating(run) >= 73.0 and _rating(run) < 130.0  # the continuous rule alone would need a heavier gauge
    start = ampacity.continuous_temp_c(gauge, run.conductors, 73.0)
    rise = ampacity.adiabatic_rise_c(gauge, 130.0, run_set.ESC_BURST_DURATION_S)
    assert start + rise <= ampacity.WIRE_INSULATION_TEMP_C
    lean = next(g for g in ampacity.AWG_TABLE if ampacity.derated_ampacity_a(g, 2) >= 73.0)
    assert run.gauge_awg == lean.awg or not ampacity.transient_ok(lean, 2, 73.0, 130.0, run_set.ESC_BURST_DURATION_S)
    huge = run_set.size_run(_load(10.0, 400.0, volts=50.0, transients=(400.0,)), _path(0.5))
    assert huge.gauge_awg < run_set.size_run(_load(10.0, 10.0, volts=50.0), _path(0.5)).gauge_awg  # heating binds


def test_sustained_and_too_long_points_use_the_continuous_rating(wired: dict[str, Design]) -> None:
    """T5-11: a point longer than the ESC burst window (a sustained hover, or a 'peak' lasting too long) is
    sustained: its current is the continuous current, gauged on the derated rating."""
    window = run_set.ESC_BURST_DURATION_S
    assert run_set.is_transient("Hover_Peak", 0.0) and run_set.is_transient("Climb", window)
    assert not run_set.is_transient("Hover_Peak", window + 1.0)  # too long for the burst rule
    assert not run_set.is_transient("Hover", 120.0)
    assert run_set.is_transient("Hover_Peak", None) and not run_set.is_transient("Hover", None)  # legacy records
    match = wired["g2"][0].propulsion_match
    long_peak = match.model_copy(update={"operating_points": tuple(
        p.model_copy(update={"duration_s": window + 1.0}) if p.flight_point == "Hover_Peak" else p
        for p in match.operating_points)})
    pack = run_set.bus(match)
    short, long = run_set._role_currents(match, "lift", pack), run_set._role_currents(long_peak, "lift", pack)
    assert short.transients and short.continuous < short.peak
    assert not long.transients and long.continuous == pytest.approx(long.peak)  # now gauged on the continuous rating
    sustained = run_set.size_run(_load(130.0, 130.0, volts=50.0), _path(0.5))
    assert _rating(sustained) >= 130.0


# ----------------------------------------------------------------------------------------- routes ---
def test_run_lengths_follow_routes(wired: dict[str, Design], packed: dict[str, cad_packer.PackingResult]) -> None:
    result = packed["g2"]
    runs = result.wiring
    assert runs, "a design with named avionics and a matched set has routed wiring"
    by_name = {c.name: c for c in result.components}
    for run in runs:
        legs = sum(_route_m(a, b) for a, b in zip(run.path_m, run.path_m[1:]))
        assert run.length_m == pytest.approx(legs) == pytest.approx(_route_m(run.path_m[0], run.path_m[-1]))
        per_m = ampacity.GAUGE_BY_AWG[run.gauge_awg].mass_kg_per_m
        plugs = 2.0 * PLUG_KG * len(bought_mm(run.note))  # task 17d, review-17d I6: each extension lead's two plugs
        assert run.mass_kg == pytest.approx(run.length_m * run.conductors * per_m + run.device_kg + plugs)  # F-1 rails
    cruise = next(r for r in runs if r.to_part == "cruise_motor" and r.kind == "power")
    assert cruise.from_part == "power_module"  # g2 is 12S: the module in-line at the battery is the node
    assert cruise.path_m[0] == pytest.approx(by_name["power_module"].center_m)
    assert cruise.path_m[-1] == pytest.approx(by_name["cruise_motor"].center_m)
    assert cruise.path_m[1][1:] == pytest.approx(cruise.path_m[0][1:])  # along the fuselage first
    lift = [r for r in runs if r.to_part.startswith("vtol_motor_") and r.kind == "power"]
    assert len(lift) == 4 and all(r.path_m[-1] == pytest.approx(by_name[r.to_part].center_m) for r in lift)
    semi = _layout(wired["g2"]).wing.semi_span_m
    ailerons = [r for r in runs if r.to_part.startswith("aileron_servo")]
    assert sorted(r.path_m[-1][1] for r in ailerons) == pytest.approx(
        [-run_set.AILERON_SERVO_SPAN_FRACTION * semi, run_set.AILERON_SERVO_SPAN_FRACTION * semi])
    assert {r.from_part for r in runs if r.to_part in ("gps", "rc_receiver")} == {"flight_controller"}
    assert all(r.note for r in runs if r.kind == "signal" and r.current_a is None)  # servo / ESC / data notes


def test_power_module_in_line_at_the_battery(packed: dict[str, cad_packer.PackingResult]) -> None:
    """T5-5: within the module's rating it rides in the battery group (on top of the pack at its forward end), not in
    the bay."""
    parts = {c.name: c for c in packed["g1"].components}
    battery, module = parts["battery"], parts["power_module"]
    assert module.x_min == pytest.approx(battery.x_min) and module.x_max <= battery.x_max
    bottom, top = module.center_m[2] - module.size_m[2] / 2, battery.center_m[2] + battery.size_m[2] / 2
    assert bottom == pytest.approx(top + placement.COMPONENT_GAP_M)
    lead = next(r for r in packed["g1"].wiring if r.from_part == "battery")
    assert lead.to_part == "power_module" and lead.length_m < battery.size_m[0]


def test_hv_bus_has_no_power_module_and_no_row_above_a_rating(wired: dict[str, Design],
                                                              packed: dict[str, cad_packer.PackingResult]) -> None:
    for case in TOLERANCE_CASES:
        _, bom = wired[case]
        for run in packed[case].wiring:
            if run_set.POWER_MODULE in (run.from_part, run.to_part):
                assert run.voltage_v <= bom.power_module.max_voltage_v * RATING_SLACK, (case, run)
            if run.to_part == "cruise_motor" and run.kind == "power":
                assert run.voltage_v <= bom.cruise_esc.max_voltage_v * RATING_SLACK, (case, run)
            if run.to_part.startswith("vtol_motor_") and run.kind == "power":
                assert run.voltage_v <= bom.vtol_esc.max_voltage_v * RATING_SLACK, (case, run)
            if run.voltage_v > ampacity.SELV_LIMIT_V:
                assert "HV connector" in run.connector and run.gauge_awg <= ampacity.HV_MIN_AWG, (case, run)
    g3 = packed["g3"].wiring
    assert next(r for r in g3 if r.from_part == "battery").to_part == run_set.DISTRIBUTION
    assert any(r.from_part == run_set.DISTRIBUTION and r.to_part == run_set.DC_DC for r in g3)
    assert any(r.from_part == "generator" and r.to_part == run_set.DISTRIBUTION for r in g3)
    sense = next(r for r in g3 if r.from_part == run_set.POWER_MODULE and r.to_part == "flight_controller")
    assert "battery voltage/current" not in sense.note and "builder-supplied" in sense.note


def test_packer_books_routed_wiring(packed: dict[str, cad_packer.PackingResult]) -> None:
    result = packed["g1"]
    items = [i for i in result.mass_items if i.name.startswith(wiring.WIRING_ITEM_PREFIX)]
    assert len(items) == len(result.wiring)
    assert sum(i.mass_kg for i in items) == pytest.approx(sum(r.mass_kg for r in result.wiring))
    assert placement.WIRING_ITEM not in {i.name for i in result.mass_items}  # the estimate is replaced, not added


# ------------------------------------------------------------------------------------------ files ---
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


def test_artifacts_carry_the_pod_as_built(wired: dict[str, Design], packed: dict[str, cad_packer.PackingResult],
                                          tmp_path: Path) -> None:
    """Ruling T4-4: the report sets the pod that is built against the one sizing booked."""
    art = cad_packer.export_artifacts(packed["g1"], tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    layout = _layout(wired["g1"])
    assert (art.fuselage_diameter_m, art.fuselage_length_m) == pytest.approx(
        (layout.fuselage_diameter_m, layout.fuselage_length_m))


def test_build_sheet_electrical_section_with_kit(tmp_path: Path) -> None:
    """Task 17b: on g1 as the closure closed it, on its flat pod (tests/data/closed_designs): the designs this file sizes
    are on round pods, which get no kit (Task 16); g1_epp_hand built its EPP kit here before."""
    from tests.pod_fixtures import closed_design  # noqa: PLC0415  (the CAD stack)
    sizing, bom = closed_design(KIT_CASE)

    def analyse(layout: AircraftLayout) -> OmlAnalysis:
        return OmlAnalysis(_synthetic_aero(layout), tmp_path / "oml.vsp3", _synthetic_oml(layout, tmp_path / "o.step"))

    result = balance_design(sizing, bom, analyse).packing  # the exported design (kit-first balance search)
    assert result.kit is not None, result.kit_warning
    art = cad_packer.export_artifacts(result, tmp_path / "oml.vsp3", tmp_path / "oml.step", tmp_path)
    assert art.build_sheet_path is not None and art.connections_path is not None
    section = Path(art.build_sheet_path).read_text(encoding="utf-8").split("## Electrical", 1)[1]
    run = result.wiring[0]
    assert run.from_part in section and run.connector in section and "connections.csv" in section
    assert "| Voltage (V) | Current (A) | Gauge (AWG) | Length (m) |" in section  # plain names with units (T5-8)


def test_connection_table_is_downloadable_and_archived(tmp_path: Path) -> None:
    from src.ui.presenters import downloadable_files  # noqa: PLC0415

    table = tmp_path / "electrical" / "connections.csv"
    table.parent.mkdir()
    table.write_text("from,to\n", encoding="utf-8")
    (tmp_path / "sizing.json").write_text("{}", encoding="utf-8")
    assert [p.name for p in downloadable_files(tmp_path)] == ["sizing.json", "connections.csv"]
    cad = CADArtifacts(oml_vsp3_path=str(tmp_path / "o.vsp3"), oml_step_path=str(tmp_path / "o.step"),
                       assembly_step_path=str(tmp_path / "a.step"), x_cg_m=0.5, static_margin=0.1, collision_count=0,
                       as_built_mass_kg=3.0, ixx_kgm2=1.0, iyy_kgm2=1.0, izz_kgm2=1.0, ixz_kgm2=0.0,
                       connections_path=str(table), routed_wiring_kg=0.1)
    relative = design_archive._relative_paths(cad, design_archive._CAD_PATHS, tmp_path.resolve())
    assert relative.connections_path == "electrical/connections.csv"
    assert CADArtifacts.model_validate_json(relative.model_dump_json()) == relative  # the record round-trips
    legacy = cad.model_dump(exclude={"connections_path", "routed_wiring_kg"})  # a pre-Task-5 cad.json
    loaded = CADArtifacts.model_validate(legacy)
    assert loaded.connections_path is None and loaded.routed_wiring_kg is None


# --------------------------------------------------------------------------------------- ruling A2 ---
def _within(case: str, estimate: float, runs: tuple[run_set.WireRun, ...]) -> None:
    routed = sum(r.mass_kg for r in runs)
    assert abs(routed - estimate) <= wiring.ROUTED_GEOMETRY_TOL * estimate, (case, routed, estimate)


def test_routed_vs_sizing_wiring_within_tolerance(wired: dict[str, Design],
                                                  packed: dict[str, cad_packer.PackingResult],
                                                  balanced: dict[str, cad_packer.PackingResult]) -> None:
    """Ruling A2/T5-1: one run set and mass basis, so the routed total is within ROUTED_GEOMETRY_TOL of sizing's
    estimate, at the default wing station and on the balanced packing."""
    for case in TOLERANCE_CASES:
        estimate = wired[case][0].estimated_wiring_kg
        assert estimate is not None and estimate > 0
        _within(case, estimate, packed[case].wiring)
        if case in balanced:
            assert balanced[case].is_balanced != (case in UNBALANCED_SEARCH_CASES), case
            _within(f"{case} balanced", estimate, balanced[case].wiring)


# ---------------------------------------------------------------------------------------- fix round 3 ---
def test_parallel_pairs_when_no_single_gauge_carries_the_run() -> None:
    run = run_set.size_run(_load(600.0, 600.0, volts=50.0), _path(0.3))
    pairs = run.conductors // 2
    top = ampacity.AWG_TABLE[-1]
    assert ampacity.derated_ampacity_a(top, 2) < 600.0 and pairs > 1  # one pair of 4/0 cannot carry it
    assert f"{pairs} parallel pairs" in run.note and "builder supplies" in run.connector
    gauge = ampacity.GAUGE_BY_AWG[run.gauge_awg]
    assert pairs * ampacity.derated_ampacity_a(gauge, run.conductors) >= 600.0  # derated by every wire in the bundle
    assert run.mass_kg == pytest.approx(run.length_m * run.conductors * gauge.mass_kg_per_m)


def test_signal_gauge_mass_is_labelled_an_upper_bound(packed: dict[str, cad_packer.PackingResult]) -> None:
    thin = [r for r in packed["g1"].wiring if r.gauge_awg == ampacity.SIGNAL_AWG]
    assert thin and all(run_set.UPPER_BOUND_NOTE in r.note and run_set.ESTIMATE_NOTE not in r.note for r in thin)
    assert all("40 degC + 60 degC" in r.note for r in packed["g1"].wiring if r.kind != "signal")


def _with_module(aset, **update: float):
    return aset.model_copy(update={"power_module": aset.power_module.model_copy(update=update)})


def _estimate_runs(sizing: SizingOutput, aset, payload_w: float = 5.0) -> tuple[run_set.WireRun, ...]:
    from src.tools.electrical.wiring_estimate import WiringGeometry, estimated_runs  # noqa: PLC0415

    return estimated_runs(WiringGeometry(1.0, 1.0, 0.8, 0.5, 0.0, 0), sizing.propulsion_match, aset, payload_w)


def _module_rows(runs: tuple[run_set.WireRun, ...]) -> list[run_set.WireRun]:
    return [r for r in runs if run_set.POWER_MODULE in (r.from_part, r.to_part) and r.current_a is not None
            and r.from_part != "battery"]


def test_low_voltage_pack_over_the_module_rating_is_not_labelled_hv(wired: dict[str, Design]) -> None:
    sizing, _ = wired["g1"]
    pack = run_set.bus(sizing.propulsion_match)
    assert not pack.is_hv
    runs = _estimate_runs(sizing, _with_module(sizing.avionics_set, max_voltage_v=pack.charged_v / 2))
    lead = next(r for r in runs if r.from_part == "battery")
    assert lead.to_part == run_set.DISTRIBUTION and "HV" not in lead.note
    assert "no COTS power module covers" in lead.note and "builder-supplied" in lead.note
    assert all("HV" not in r.connector for r in runs)


def test_battery_current_over_every_module_gets_a_builder_current_sensor(wired: dict[str, Design]) -> None:
    """T5-12: the in-line module never carries current above its rating; a builder-supplied sensor takes the lead."""
    sizing, _ = wired["g1"]
    small = _with_module(sizing.avionics_set, max_current_a=5.0)
    runs = _estimate_runs(sizing, small)
    lead = next(r for r in runs if r.from_part == "battery")
    assert lead.to_part == run_set.CURRENT_SENSOR and lead.current_a > 5.0
    assert "builder-supplied current sensor >=" in lead.note and "hall-effect" in lead.note
    module = [r for r in runs if run_set.POWER_MODULE in (r.from_part, r.to_part) and r.current_a is not None]
    assert module and all(r.current_a <= 5.0 for r in module)
    assert any(r.from_part == run_set.CURRENT_SENSOR and r.to_part == run_set.POWER_MODULE for r in runs)
    normal = next(r for r in _estimate_runs(sizing, sizing.avionics_set) if r.from_part == "battery")
    assert normal.to_part == run_set.POWER_MODULE  # within the rating it stays in-line


def test_resolve_cap_without_convergence_is_warned(wired: dict[str, Design], tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch,
                                                   caplog: pytest.LogCaptureFixture) -> None:
    _no_kit(monkeypatch)
    monkeypatch.setattr(cad_packer, "WIRING_RESOLVE_TOL_M", -1.0)  # never converges
    sizing, bom = wired["g1"]
    layout = _layout(wired["g1"])
    with caplog.at_level("WARNING", logger=cad_packer.logger.name):
        cad_packer.pack_layout(sizing, bom, _synthetic_aero(layout), layout,
                               _synthetic_oml(layout, tmp_path / "o.step"))
    assert any("without converging" in r.getMessage() for r in caplog.records)


def test_a_large_payload_bypasses_a_module_it_would_overload(wired: dict[str, Design]) -> None:
    """Review round 4: no row through the power module exceeds its current rating; a load that would is fed straight
    from the node (current sensor, or the DC-DC's LV bus), noted."""
    sizing, _ = wired["g1"]
    small = _with_module(sizing.avionics_set, max_current_a=5.0)  # the current-sensor topology (T5-12)
    runs = _estimate_runs(sizing, small, payload_w=400.0)
    assert all(r.current_a <= 5.0 for r in _module_rows(runs))
    # the payload's input range is unknown, so it takes a regulated rail (ruling F-1) fed from the bypass
    payload = next(r for r in runs if r.to_part == "payload_regulator" and r.kind == "feed")
    assert payload.from_part == run_set.CURRENT_SENSOR and "bypassing the power module" in payload.note
    assert "5 A rating" in payload.note
    pack = run_set.bus(sizing.propulsion_match)
    over_voltage = _with_module(sizing.avionics_set, max_voltage_v=pack.charged_v / 2, max_current_a=20.0)
    lv_runs = _estimate_runs(sizing, over_voltage, payload_w=2_000.0)  # the DC-DC's LV-bus topology
    assert all(r.current_a <= 20.0 for r in _module_rows(lv_runs))
    lv_payload = next(r for r in lv_runs if r.to_part == "payload_regulator" and r.kind == "feed")
    assert lv_payload.from_part == run_set.DC_DC and "bypassing the power module" in lv_payload.note
    for case in ("g1", "g2", "g3"):  # the references stay within their modules without any bypass
        aset = wired[case][0].avionics_set
        rows = _module_rows(_estimate_runs(wired[case][0], aset))
        assert all(r.current_a <= aset.power_module.max_current_a for r in rows), case

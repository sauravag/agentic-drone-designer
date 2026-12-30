"""Named avionics parts replace the avionics allowance inside sizing (spec 7.4; plan Task 3, rulings A1, A2, R2, R3)."""

import json
import math
from pathlib import Path
from typing import Final

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.avionics_set import ESTIMATE_LABEL, POWER_ESTIMATE_W, AvionicsSet
from src.schemas.components import SelectedBOM
from src.schemas.propulsion import PropulsionMatch
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.electrical.avionics_set import (PITOT_TUBE_ESTIMATE_KG, PITOT_TUBING_ESTIMATE_KG, PowerModuleError,
                                               airspeed_allowance_kg, matched_bus, select_airspeed, select_avionics,
                                               choose_power_module)
from src.tools.electrical.ampacity import GAUGE_BY_AWG, WiringError
from src.tools.electrical.run_set import Load, route_path, size_run
from src.tools.electrical.wiring_estimate import WiringGeometry, estimated_wiring_kg
from src.tools.database.seed_data import catalog_rows
from src.tools.sizing.mission_profile import hotel_power_w
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import G1_ELECTRIC_FW

RETIRED_ALLOWANCE_KEYS: Final[dict[str, float]] = {
    "avionics_base_mass_kg": 0.227, "avionics_mass_per_mtow": 0.01,
    "avionics_base_power_w": 10.0, "avionics_power_per_kg_w": 0.4,
}
KIT_DESIGN_DIR: Final[Path] = Path(__file__).parent / "data" / "kit_designs" / "g1"
JETSON_W: Final[float] = 25.0
HV_BUS_V: Final[float] = 210.0  # a 50S LiPo hybrid bus, beyond every COTS power module


def _req(**update: object) -> OperationalRequirements:
    return OperationalRequirements(**{**G1_ELECTRIC_FW.model_dump(), **update})


def _module(name_start: str):
    return next(m for m in catalog_rows("power_modules") if m.name.startswith(name_start))


@pytest.fixture(scope="module")
def g1() -> SizingOutput:
    return size_aircraft(G1_ELECTRIC_FW)


@pytest.fixture(scope="module")
def catalog(tmp_path_factory: pytest.TempPathFactory) -> Path:
    from src.tools.database.seed_data import seed_database
    path = tmp_path_factory.mktemp("db") / "catalog.db"
    seed_database(path)
    return path


# --------------------------------------------------------------------------------------------- the allowance ---
def test_named_parts_replace_the_allowance(g1: SizingOutput) -> None:
    assert not set(RETIRED_ALLOWANCE_KEYS) & set(DesignAssumptions.model_fields)
    aset = g1.avionics_set
    assert aset is not None and aset.airspeed is not None  # fitted by default (user decision)
    parts = (aset.flight_controller, aset.gps, aset.airspeed, aset.power_module, aset.receiver, aset.telemetry)
    assert aset.mass_kg == pytest.approx(sum(p.mass_kg for p in parts) + aset.airspeed_allowance_kg)
    assert g1.avionics_mass_kg == pytest.approx(aset.mass_kg)
    assert g1.empty_mass_breakdown["avionics"] == pytest.approx(aset.mass_kg)
    assert g1.estimated_wiring_kg is not None and g1.estimated_wiring_kg > 0
    assert g1.empty_mass_breakdown["wiring"] == pytest.approx(g1.estimated_wiring_kg)


def test_airspeed_sensor_not_fitted_drops_the_part() -> None:
    fitted = select_avionics(_req(), DEFAULT_ASSUMPTIONS, 8.4, 20.0)
    bare = select_avionics(_req(airspeed_sensor_fitted=False), DEFAULT_ASSUMPTIONS, 8.4, 20.0)
    assert bare.airspeed is None and fitted.airspeed is not None
    assert bare.mass_kg == pytest.approx(fitted.mass_kg - fitted.airspeed.mass_kg - fitted.airspeed_allowance_kg)


def test_other_parts_are_the_lightest_that_meet_the_requirement() -> None:
    aset = select_avionics(_req(), DEFAULT_ASSUMPTIONS, 8.4, 20.0)
    assert aset.gps.mass_kg == min(g.mass_kg for g in catalog_rows("gps_units"))
    assert aset.airspeed is not None  # like-for-like (T3-5): the installed mass, pitot and tubing included
    installed = {a.name: a.mass_kg + airspeed_allowance_kg(a) for a in catalog_rows("airspeed_sensors")}
    assert aset.airspeed.mass_kg + aset.airspeed_allowance_kg == pytest.approx(min(installed.values()))
    assert aset.telemetry.rated_range_km >= 1.25 * G1_ELECTRIC_FW.combat_radius_km


# ------------------------------------------------------------------------------------------------ the power ---
def test_hotel_power_is_the_sum_of_named_parts_plus_payload(g1: SizingOutput) -> None:
    req = _req()
    aset = select_avionics(req, DEFAULT_ASSUMPTIONS, 8.4, 20.0)
    lines = aset.power_lines()
    assert aset.power_w == pytest.approx(sum(line.power_w for line in lines))
    assert hotel_power_w(req, aset.power_w) == pytest.approx(req.payload_power_w + aset.power_w)
    assert g1.avionics_set is not None and g1.avionics_power_w == pytest.approx(g1.avionics_set.energy_power_w)
    jetson = select_avionics(_req(companion_computer=True), DEFAULT_ASSUMPTIONS, 8.4, 20.0)
    assert jetson.power_w - aset.power_w == pytest.approx(JETSON_W)


def test_undocumented_power_counts_at_named_estimates() -> None:
    aset = select_avionics(_req(), DEFAULT_ASSUMPTIONS, 8.4, 20.0)
    by_role = {line.role: line for line in aset.power_lines()}
    assert aset.gps.power_w is None  # neither Here unit publishes a draw
    assert by_role["gps"].power_w == POWER_ESTIMATE_W["gps"] == 1.0 and by_role["gps"].is_estimate
    assert POWER_ESTIMATE_W["receiver"] == 0.5 and POWER_ESTIMATE_W["airspeed"] == 0.1
    assert POWER_ESTIMATE_W["power_module"] == 0.0
    assert any(aset.gps.name in note and ESTIMATE_LABEL in note for note in aset.budget_notes)
    assert ESTIMATE_LABEL == "estimate — vendor gives no figure"
    assert all(row.power_w is None or row.power_w > 0 for row in catalog_rows("gps_units"))  # never written back


# --------------------------------------------------------------------------------------------- power module ---
def test_power_module_follows_matched_current_and_voltage(g1: SizingOutput) -> None:
    assert choose_power_module(catalog_rows("power_modules"), 8.4, 40.0).module == _module("ARK PAB")
    assert choose_power_module(catalog_rows("power_modules"), 50.4, 40.0).module == _module("Holybro PM06")
    assert choose_power_module(catalog_rows("power_modules"), 50.4, 120.0).module == _module("CSKY")
    match = g1.propulsion_match
    assert match is not None and g1.avionics_set is not None
    voltage, current = matched_bus(match, hotel_w=g1.avionics_power_w + G1_ELECTRIC_FW.payload_power_w)
    cell = next(c for c in catalog_rows("cells") if c.name == match.cell_name)
    assert voltage == pytest.approx(match.series * cell.max_voltage_v)
    cruise_w = max(p.electrical_power_w for p in match.operating_points)
    assert current > cruise_w / voltage  # the loaded (sagged) voltage carries the peak, plus the hotel load
    module = g1.avionics_set.power_module
    assert module.max_voltage_v >= voltage and module.max_current_a >= current


def test_pack_beyond_every_power_module_is_readable() -> None:
    # ruling T3-8: a current above every module is a readable note on the highest-current module, never a refusal
    choice = choose_power_module(catalog_rows("power_modules"), 50.4, 250.0)
    module, notes = choice.module, choice.notes
    assert module == _module("CSKY")
    assert notes == ("no catalogue power module carries 250 A; builder supplies a higher-current sensor (e.g. "
                     "hall-effect), price not found",)
    choice = choose_power_module(catalog_rows("power_modules"), HV_BUS_V, 100.0)
    module, notes = choice.module, choice.notes
    top = max(catalog_rows("power_modules"), key=lambda m: (m.max_voltage_v, m.max_current_a))
    assert module == top
    assert notes == ("no COTS power module covers the 210 V bus; builder supplies HV voltage/current sensing "
                     "(price not found)",)
    hv = select_avionics(_req(), DEFAULT_ASSUMPTIONS, HV_BUS_V, 100.0)
    assert notes[0] in hv.notes and notes[0] in hv.budget_notes
    with pytest.raises(PowerModuleError, match="no power modules"):
        choose_power_module([], 8.4, 10.0)


# ----------------------------------------------------------------------------------------------- wiring (A2) ---
def _geometry(**update: float) -> WiringGeometry:
    base = {"fuselage_length_m": 1.0, "semi_span_m": 1.0, "tail_arm_m": 0.8, "cruise_run_m": 0.5,
            "lift_run_m": 0.0, "lift_rotor_count": 0}
    return WiringGeometry(**{**base, **update})


def test_wiring_estimate_grows_with_runs_and_current(g1: SizingOutput) -> None:
    match = g1.propulsion_match
    assert match is not None
    aset = g1.avionics_set
    short = estimated_wiring_kg(_geometry(), match, aset)
    assert estimated_wiring_kg(_geometry(fuselage_length_m=2.0, cruise_run_m=1.0), match, aset) > short
    assert estimated_wiring_kg(_geometry(semi_span_m=2.0), match, aset) > short
    assert GAUGE_BY_AWG[4].mass_kg_per_m > GAUGE_BY_AWG[16].mass_kg_per_m
    huge = Load("battery", "cruise_motor", "power", 25.2, 25.2, 10_000.0, 10_000.0, 2, "class")
    with pytest.raises(WiringError, match="10000 A"):
        size_run(huge, route_path((0.0, 0.0, 0.0), (1.0, 0.0, 0.0)))


# ---------------------------------------------------------------------------------------------- BOM (by name) ---
def test_bom_lists_every_named_part(g1: SizingOutput, catalog: Path) -> None:
    from src.tools.database.matcher import select_bom
    aset = g1.avionics_set
    assert aset is not None
    bom = select_bom(catalog, component_needs(g1, G1_ELECTRIC_FW), DEFAULT_ASSUMPTIONS)
    pairs = ((bom.gps, aset.gps), (bom.airspeed_sensor, aset.airspeed), (bom.power_module, aset.power_module),
             (bom.rc_receiver, aset.receiver), (bom.telemetry_link, aset.telemetry))  # telemetry: the air unit only
    for in_bom, sized in pairs:  # the database adds its row id
        assert in_bom is not None and sized is not None
        assert in_bom.model_dump(exclude={"id"}) == sized.model_dump(exclude={"id"})
    assert bom.avionics_notes == aset.budget_notes
    named = sum(p.mass_kg for p in (aset.gps, aset.airspeed, aset.power_module, aset.receiver, aset.telemetry))
    bare = bom.model_copy(update={"gps": None, "airspeed_sensor": None, "power_module": None, "rc_receiver": None,
                                  "telemetry_link": None})
    assert bom.total_hardware_mass_kg == pytest.approx(bare.total_hardware_mass_kg + named)


# ------------------------------------------------------------------------------------------- legacy records ---
def test_legacy_assumptions_and_records_load(caplog: pytest.LogCaptureFixture) -> None:
    from src.schemas.changes import AssumptionChanges
    with caplog.at_level("INFO", logger="src.schemas.assumptions"):
        loaded = DesignAssumptions.model_validate({"bsfc_kg_per_kwh": 0.6, **RETIRED_ALLOWANCE_KEYS})
    assert loaded == DesignAssumptions(bsfc_kg_per_kwh=0.6)
    assert "avionics_base_mass_kg" in caplog.text and "named" in caplog.text
    assert AssumptionChanges.model_validate({**RETIRED_ALLOWANCE_KEYS}) == AssumptionChanges()
    sizing = SizingOutput.model_validate(json.loads((KIT_DESIGN_DIR / "sizing.json").read_text()))
    bom = SelectedBOM.model_validate(json.loads((KIT_DESIGN_DIR / "bom.json").read_text()))
    assert sizing.avionics_set is None and sizing.estimated_wiring_kg is None
    assert bom.gps is None and bom.power_module is None and bom.avionics_notes == ()
    needs = component_needs(sizing, OperationalRequirements.model_validate(
        json.loads((KIT_DESIGN_DIR / "requirements.json").read_text())))
    assert needs.gps_name is None and needs.power_module_name is None


def test_new_records_round_trip(g1: SizingOutput) -> None:
    again = SizingOutput.model_validate_json(g1.model_dump_json())
    assert again.avionics_set == g1.avionics_set and isinstance(again.avionics_set, AvionicsSet)


# ------------------------------------------------------------------------------------------ SYSTEMS_FRACTION ---
def test_systems_fraction_value_and_basis(g1: SizingOutput) -> None:
    from src.tools.sizing.mass_model import SYSTEMS_FRACTION, SYSTEMS_FRACTION_BASIS
    assert SYSTEMS_FRACTION == 0.03
    assert "servo" in SYSTEMS_FRACTION_BASIS and "wiring" in SYSTEMS_FRACTION_BASIS
    assert g1.empty_mass_breakdown["systems"] == pytest.approx(SYSTEMS_FRACTION * g1.mtow_kg)


# ------------------------------------------------------------------------- bus current basis (controller's call) ---
def _with_lift(match, hover_w: float, peak_w: float):
    from src.schemas.propulsion import OperatingPoint
    lift = tuple(OperatingPoint(flight_point=name, propulsor="lift", rpm=3000.0, current_a=10.0, throttle=0.5,
                                prop_efficiency=0.6, motor_efficiency=0.8, tip_mach=0.3, electrical_power_w=watts,
                                sagged=False)
                 for name, watts in (("Hover", hover_w), ("Hover_Peak", peak_w)))
    return match.model_copy(update={"operating_points": (*match.operating_points, *lift)})


def test_power_module_current_leaves_out_the_zero_duration_hover_peak(g1: SizingOutput) -> None:
    from src.tools.database.packs import loaded_min_voltage_v
    assert g1.propulsion_match is not None
    match = _with_lift(g1.propulsion_match, hover_w=500.0, peak_w=900.0)
    cell = next(c for c in catalog_rows("cells") if c.name == match.cell_name)
    loaded = loaded_min_voltage_v(cell.chemistry, match.series)
    _, current = matched_bus(match, hotel_w=10.0, lift_rotor_count=4)
    assert current == pytest.approx((4 * 500.0 + 10.0) / loaded)  # continuous ratings: not the 4 x 900 W peak
    with pytest.raises(ValueError, match="lift rotors"):
        matched_bus(match, hotel_w=10.0)


def test_hybrid_power_module_sees_the_deficit_above_the_generator(g1: SizingOutput) -> None:
    from src.tools.database.packs import loaded_min_voltage_v
    from src.tools.electrical.avionics_set import generator_share_w
    match = g1.propulsion_match
    assert match is not None
    cell = next(c for c in catalog_rows("cells") if c.name == match.cell_name)
    loaded = loaded_min_voltage_v(cell.chemistry, match.series)
    _, whole = matched_bus(match, hotel_w=10.0)
    generator = generator_share_w(match, hotel_w=10.0)
    ingress = next(p.electrical_power_w for p in match.operating_points if p.flight_point == "Ingress")
    assert generator == pytest.approx(1.15 * (ingress + 10.0))  # GENERATOR_MARGIN x (cruise-speed power + hotel)
    _, battery = matched_bus(match, hotel_w=10.0, generator_w=generator)
    assert battery == pytest.approx(max(whole - generator / loaded, 0.0))
    assert matched_bus(match, hotel_w=10.0, generator_w=1e9)[1] == 0.0  # the generator covers it all


# ------------------------------------------------------------------------------------- fix round 1 (T3-1, 4, 5) ---
def test_airspeed_sensors_are_compared_like_for_like() -> None:
    rows = {a.name: a for a in catalog_rows("airspeed_sensors")}
    board = rows["Matek ASPD-4525 digital airspeed sensor"]  # sensor board only
    with_pitot = rows["mRo I2C airspeed sensor MS4525DO with pitot (3DR store)"]  # tubing mass not listed
    complete = rows["3DR CAN Airspeed DLVR"]  # sensor, pitot and tubing
    assert PITOT_TUBE_ESTIMATE_KG == pytest.approx(0.0032) and PITOT_TUBING_ESTIMATE_KG == pytest.approx(0.006)
    assert airspeed_allowance_kg(board) == pytest.approx(0.0092)
    assert airspeed_allowance_kg(with_pitot) == pytest.approx(0.006)
    assert airspeed_allowance_kg(complete) == 0.0
    chosen, allowance = select_airspeed(rows.values())
    assert chosen.name == "3DR CAN Airspeed DLVR" and allowance == 0.0  # 12.2 g beats a 3.5 g board + 9.2 g
    only_board, board_allowance = select_airspeed([board])
    aset = select_avionics(_req(), DEFAULT_ASSUMPTIONS, 8.4, 20.0).model_copy(
        update={"airspeed": only_board, "airspeed_allowance_kg": board_allowance})
    assert aset.mass_kg == pytest.approx(select_avionics(_req(), DEFAULT_ASSUMPTIONS, 8.4, 20.0).mass_kg
                                         - chosen.mass_kg + board.mass_kg + 0.0092)
    assert any("pitot tube and tubing +9.2 g" in note for note in aset.budget_notes)


def test_flight_controller_draw_is_published_for_ark_and_estimated_for_the_cube() -> None:
    cube = {line.role: line for line in select_avionics(_req(), DEFAULT_ASSUMPTIONS, 8.4, 20.0).power_lines()}
    ark = {line.role: line for line in select_avionics(_req(flight_controller="ark_jetson_pab"), DEFAULT_ASSUMPTIONS,
                                                       8.4, 20.0).power_lines()}
    assert cube["flight_controller"].power_w == POWER_ESTIMATE_W["flight_controller"] == 2.5
    assert cube["flight_controller"].is_estimate
    assert ark["flight_controller"].power_w == pytest.approx(JETSON_W + 2.5)  # ARKV6X 5 V x 500 mA, published
    assert not ark["flight_controller"].is_estimate


def test_hover_peak_over_the_module_rating_is_noted_not_refused() -> None:
    aset = select_avionics(_req(), DEFAULT_ASSUMPTIONS, 50.4, 150.0, instant_peak_a=230.0)
    assert aset.power_module == _module("CSKY")
    assert aset.notes == ("the 230 A installed-peak hover current briefly exceeds the CSKY GaN DroneCAN PMU "
                          "(10S-14S) continuous rating (200 A); the module is rated for the continuous flight points",)
    assert select_avionics(_req(), DEFAULT_ASSUMPTIONS, 50.4, 150.0, instant_peak_a=190.0).notes == ()
    hv = select_avionics(_req(), DEFAULT_ASSUMPTIONS, HV_BUS_V, 150.0, instant_peak_a=900.0)
    assert len(hv.notes) == 1 and "210 V bus" in hv.notes[0]  # the HV note already says the builder senses it


def test_matched_bus_instant_peak_includes_the_hover_peak(g1: SizingOutput) -> None:
    assert g1.propulsion_match is not None
    match = _with_lift(g1.propulsion_match, hover_w=500.0, peak_w=900.0)
    _, continuous = matched_bus(match, hotel_w=10.0, lift_rotor_count=4)
    _, instant = matched_bus(match, hotel_w=10.0, lift_rotor_count=4, include_peak=True)
    assert instant == pytest.approx(continuous * (4 * 900.0 + 10.0) / (4 * 500.0 + 10.0))


# ------------------------------------------------------------------------------- fix round 2 (T3-7, T3-8, T3-9) ---
def _links(*names: str):
    rows = {link.name: link for link in catalog_rows("telemetry_links")}
    return [rows[name] for name in names]


def test_mission_energy_uses_the_typical_link_draw_and_sizing_the_maximum() -> None:
    from src.tools.electrical.links import energy_draw_w
    rows = {link.name: link for link in catalog_rows("telemetry_links")}
    assert rows["DTC BluSDR-90-UL"].typical_power_w == 55.0 and rows["DTC BluSDR-200"].typical_power_w == 120.0
    assert rows["DTC BluSDR-6"].typical_power_w == 4.0 and rows["DTC BluSDR-30"].typical_power_w == 18.0
    assert rows["Doodle Labs OEM Mesh Rider"].typical_power_w is None  # only a receive figure is published
    assert energy_draw_w(rows["Doodle Labs OEM Mesh Rider"]) == 14.0  # no typical: the maximum
    aset = select_avionics(_req(), DEFAULT_ASSUMPTIONS, 8.4, 20.0)
    link = aset.telemetry
    assert link.typical_power_w is not None and link.power_w is not None
    assert aset.power_w - aset.energy_power_w == pytest.approx(link.power_w - link.typical_power_w)


def test_link_choice_prices_its_draw_as_energy_mass() -> None:
    from src.tools.electrical.links import energy_draw_w, select_telemetry
    req = _req(combat_radius_km=60.0)  # needs 75 km
    cost = 0.02  # kg per W of whole-flight draw
    adequate = [lk for lk in catalog_rows("telemetry_links") if lk.rated_range_km >= 75.0]
    chosen = select_telemetry(req, catalog_rows("telemetry_links"), cost)
    assert chosen.name == min(adequate, key=lambda lk: lk.mass_kg + cost * energy_draw_w(lk)).name
    assert select_telemetry(req, catalog_rows("telemetry_links")).mass_kg == min(lk.mass_kg for lk in adequate)


# The price is sizing's first-order booking. At a fixed MTOW sizing also books two second-order effects the price
# leaves out: fuel burned for the hotel lightens the aircraft for the rest of a hybrid mission (G3, 14.5 h: the fuel
# delta is about 9 % under first order), and the generator's 1.15 margin on the extra load shrinks the hover buffer.
ENERGY_MASS_REL_TOL: Final[dict[str, float]] = {"electric": 0.03, "series_hybrid": 0.20}
EXTRA_DRAW_W: Final[float] = 10.0


def _storage_kg(ev) -> float:
    """What sizing books for energy at a fixed MTOW: battery + fuel + fuel system + generator."""
    parts = ev.empty_breakdown
    return ev.storage.battery_mass_kg + ev.storage.fuel_mass_kg + parts["fuel_system"] + parts["generator"]


@pytest.mark.parametrize(("case", "propulsion"), [("g1", "electric"), ("g3", "series_hybrid")])
def test_link_pricing_equals_the_continuous_storage_mass_per_watt(case: str, propulsion: str) -> None:
    # The price is first order: the continuous storage estimate's mass per watt. Sizing books whole pack strings
    # (kit-fix Task 3), which move in steps, so the price matches the continuous estimate, not the booked pack.
    from dataclasses import replace
    from src.tools.sizing import mission_solver as ms
    from src.tools.sizing.mission_profile import hotel_energy_kg_per_w
    from src.tools.sizing.topology import select_airframe
    from tests.reference_designs import CASES
    req = CASES[case]
    airframe = select_airframe(req)
    params = ms._validate_overrides({})
    ev = ms._size_powertrain(req, airframe, propulsion, params, DEFAULT_ASSUMPTIONS)
    assert ev.design.propulsion == propulsion
    link = ev.design.avionics.telemetry
    from src.tools.electrical.links import energy_draw_w
    louder = link.model_copy(update={"typical_power_w": energy_draw_w(link) + EXTRA_DRAW_W})
    # The price is the continuous mass per watt: compare on the continuous estimate, not the rounded pack sizing booked
    # (kit-fix Task 3), whose whole strings do not move for a 1 W draw.
    base = replace(ev.design, pack=None)
    design = replace(base, avionics=base.avionics.model_copy(update={"telemetry": louder}))
    delta = _storage_kg(ms._evaluate(ev.mtow_in, design)) - _storage_kg(ms._evaluate(ev.mtow_in, base))
    reserve = ms.reserve_fraction(params, propulsion, DEFAULT_ASSUMPTIONS)
    chemistry = ev.design.hardware.cell_chemistry if ev.design.hardware else "li_ion"
    # ruling L-17: a matched hybrid pass books the BOM's catalogue genset, so a watt prices its fuel side only
    generator_w = ev.generator_power_w if propulsion == "series_hybrid" else None
    price = hotel_energy_kg_per_w(req, airframe, propulsion, reserve, DEFAULT_ASSUMPTIONS, chemistry, generator_w)
    if propulsion == "electric":
        # Rebaseline fixes 2 (h): with a set matched, the electric pack is booked in whole strings (a 10 W draw moves
        # g1's 4S4P to 4S5P, +0.312 kg), so the price is compared with the matched class's UNROUNDED pack's growth,
        # and it is the price sizing hands the avionics choice (`hotel_price`: that pack per delivered joule)
        from src.tools.database.packs import class_cells, continuous_pack_mass_kg
        from src.tools.sizing.hotel_price import hotel_price_kg_per_w
        cells = class_cells(ev.design.match.cell_name, DEFAULT_ASSUMPTIONS)
        draws = (ms._evaluate(ev.mtow_in, design).storage.draw, ms._evaluate(ev.mtow_in, base).storage.draw)
        delta = (continuous_pack_mass_kg(cells, draws[0], DEFAULT_ASSUMPTIONS)
                 - continuous_pack_mass_kg(cells, draws[1], DEFAULT_ASSUMPTIONS))
        price = hotel_price_kg_per_w(req, airframe, propulsion, reserve, DEFAULT_ASSUMPTIONS, chemistry, generator_w,
                                     ev.design.match)
    assert price * EXTRA_DRAW_W == pytest.approx(delta, rel=ENERGY_MASS_REL_TOL[propulsion])
    assert price * EXTRA_DRAW_W >= delta * (1.0 - 1e-9)  # first order never under-prices a draw


def test_an_inferred_link_range_is_noted() -> None:
    aset = select_avionics(_req(combat_radius_km=78.0), DEFAULT_ASSUMPTIONS, 8.4, 20.0, energy_kg_per_w=0.0)
    if aset.telemetry.range_inferred:
        assert any(n.startswith(f"range inferred: {aset.telemetry.name}") for n in aset.notes)
    inferred = next(lk for lk in catalog_rows("telemetry_links") if lk.range_inferred)
    from src.tools.electrical.avionics_set import _range_note
    assert _range_note(inferred) == (f"range inferred: {inferred.name} - {inferred.range_note}",)


def test_wiring_refuses_only_on_the_settled_set(g1: SizingOutput) -> None:
    assert g1.propulsion_match is not None
    huge = _with_lift(g1.propulsion_match, hover_w=1e6, peak_w=1e6)
    geometry = _geometry(lift_run_m=1.0, lift_rotor_count=4)
    lenient = estimated_wiring_kg(geometry, huge, g1.avionics_set, strict=False)  # an intermediate pass: largest gauge
    assert math.isfinite(lenient) and lenient > 0
    with pytest.raises(WiringError, match="exceeds every gauge"):
        estimated_wiring_kg(geometry, huge, g1.avionics_set)


def test_the_li_ion_option_does_not_close_and_says_why() -> None:
    # Rebaseline fixes 2 (i): under the datasheet battery model REQ_FAILED's Li-ion option does not close at the 5 C
    # ceiling with the tentative cells: each kilogram assumed adds about 1.2 kg and the pack is sized by its energy (the
    # ceiling does not bind). The module notes this test once covered are pinned by the module-choice tests.
    from src.tools.sizing.errors import MassSpiralError
    from tests.reference_designs import REQ_FAILED
    with pytest.raises(MassSpiralError, match="found no take-off mass that carries this mission") as refused:
        size_aircraft(REQ_FAILED, None, DesignAssumptions(liion_power_cell_max_c_rate=5.0,
                                                          allow_tentative_or_unconfirmed_cells=1.0))
    assert "sized by the energy it delivers" in str(refused.value)


def test_bus_current_needs_an_operating_point() -> None:
    # Final review M5: the module and the battery lead share `battery_points`; a set with only a transient point
    # falls back to that peak (as the battery lead always did), and a set with no point at all is refused.
    from src.tools.electrical.avionics_set import battery_points
    from src.tools.sizing.errors import SizingDivergenceError
    from src.schemas.propulsion import OperatingPoint
    only_peak = OperatingPoint(flight_point="Hover_Peak", propulsor="lift", rpm=3000.0, current_a=10.0,
                               throttle=0.5, prop_efficiency=0.6, motor_efficiency=0.8, tip_mach=0.3,
                               electrical_power_w=500.0, sagged=False)
    match = PropulsionMatch.model_construct(cell_name="c", series=4, operating_points=(only_peak,))
    assert battery_points(match, 0.0, 4) == ((2000.0, True),)
    empty = PropulsionMatch.model_construct(cell_name="c", series=4, operating_points=())
    with pytest.raises(SizingDivergenceError, match="no operating points"):
        battery_points(empty, 0.0, 4)


def test_airspeed_allowance_is_keyed_on_the_structured_field() -> None:
    from src.tools.electrical.avionics_set import AIRSPEED_ALLOWANCE_KG
    assert set(AIRSPEED_ALLOWANCE_KG) == {"sensor", "sensor+pitot", "complete", "unstated"}
    for row in catalog_rows("airspeed_sensors"):
        assert airspeed_allowance_kg(row) == AIRSPEED_ALLOWANCE_KG[row.mass_covers]
    # every catalogue row states what its mass covers; "unstated" only where the vendor says nothing (CUAV)
    unstated = [row.name for row in catalog_rows("airspeed_sensors") if row.mass_covers == "unstated"]
    assert unstated == ["CUAV SKYE 2 NANO DroneCAN airspeed sensor"]


def test_choose_power_module_reports_the_hv_bus_gap() -> None:
    from src.tools.electrical.avionics_set import HV_BUS_NOTE
    modules = catalog_rows("power_modules")
    choice = choose_power_module(modules, 210.0, 10.0)
    assert choice.gap == "hv_bus" and choice.notes == (HV_BUS_NOTE.format(voltage=210.0),)
    assert choose_power_module(modules, 12.0, 5.0).gap is None


def test_legacy_avionics_set_derives_its_gap_from_its_notes() -> None:
    from src.tools.electrical.avionics_set import HV_BUS_NOTE
    dumped = json.loads(size_aircraft(G1_ELECTRIC_FW).avionics_set.model_dump_json())
    assert "power_module_gap" in dumped and dumped["power_module_gap"] is None
    del dumped["power_module_gap"]
    assert AvionicsSet.model_validate(dumped).power_module_gap is None
    dumped["notes"] = [HV_BUS_NOTE.format(voltage=210.0)]
    assert AvionicsSet.model_validate(dumped).power_module_gap == "hv_bus"


def test_the_power_module_pick_has_one_entry_point() -> None:
    """Later-queue final review M5: production calls `choose_power_module`; the tuple wrapper was test-only."""
    from src.tools.electrical import avionics_set
    assert not hasattr(avionics_set, "select_power_module")

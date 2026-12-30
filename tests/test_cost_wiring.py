"""Task 7: wiring quantities and pricing (estimate run set rebuilt from sizing, connection-table reader, wire /
connector / builder-supplied lines)."""

import math

import pytest

from src.schemas.price_list import ElectricalPriceRow
from src.tools.cost import CostEstimateError
from src.tools.cost.builder_supplied import REGULATOR_POWER_HEADROOM
from src.tools.cost.price_list import PriceList, default_price_list
from src.tools.cost.rules import NO_ESTIMATE_FLAG
from src.tools.cost.wiring_pricing import (BUILDER_SUPPLIED_FLAG, ESTIMATE_RUN_SET_FLAG, OVERSIZED_LISTING_FACTOR,
                                         wiring_lines)
from src.tools.cost.wiring_runs import (RunRow, estimate_run_rows, estimate_wire_runs, parse_awg,
                                        read_connection_table)
from src.tools.electrical.ampacity import awg_text
from src.tools.electrical.run_set import CURRENT_SENSOR, PM_CABLE
from src.tools.electrical.wiring import CONNECTIONS_COLUMNS, write_connections_csv
from src.tools.database.matcher import select_bom
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from tests.reference_designs import CASES, G1_CUSTOM_PAYLOAD
from tests.test_cost_rules import price_row

HV_TEXT = ("HV connector — builder supplies, touch-protected, rated >= 206 V DC / 232 A continuous (232 A peak), "
           "price not found")
OVER_TEXT = ("connector — builder supplies, rated >= 180 A continuous (200 A peak; above every catalogue class), "
             "price not found")
HV_LABEL = "Builder-supplied HV connector"


def _rows(designs: dict, case: str) -> tuple[RunRow, ...]:
    sizing, bom = designs[case]
    return estimate_run_rows(sizing, CASES[case], bom.battery)


def _payload_run_m(designs: dict, model: str) -> float:
    """The g1 airframe's payload feed length when its requirement names `model` (the mount decides the station)."""
    sizing, bom = designs["g1"]
    runs = estimate_wire_runs(sizing, CASES["g1"].model_copy(update={"payload_model": model}), bom.battery)
    return max(r.length_m for r in runs if r.to_part == "payload")


def test_an_external_payload_keeps_the_nose_bay_run(designs):  # Task 5: only an internal payload moves to 0.525 L
    external, internal = _payload_run_m(designs, "NextVision X80"), _payload_run_m(designs, "Mini SAR")
    assert external > internal > 0.0  # the nose bay is farther from the avionics bay than the section centre


def _by_item(lines: tuple) -> dict:
    return {ln.item: ln for ln in lines}


def run_row(from_part: str, to_part: str, *, voltage: float = 16.8, current: float | None = 10.0, awg: int = 12,
            length: float = 1.0, connector: str = "XT60", conductors: int = 2, kind: str = "power") -> RunRow:
    return RunRow(from_part, to_part, voltage, current, awg, length, connector, conductors, kind)


def electrical_row(key: str, price: float, line: int, **attrs) -> ElectricalPriceRow:
    return price_row(ElectricalPriceRow, key, price, line=line, **attrs)


def line_with(lines: tuple, prefix: str) -> list:
    return [ln for ln in lines if ln.label.startswith(prefix)]


# ------------------------------------------------------------------------------------------ the run set ---
@pytest.mark.parametrize("case", list(CASES))
def test_rebuilt_estimate_run_set_matches_sizing(designs, case):  # R8, all seven references
    sizing, bom = designs[case]
    runs = estimate_wire_runs(sizing, CASES[case], bom.battery)  # the booked pack places the node (kit-fix K-11)
    assert sum(r.mass_kg for r in runs) == pytest.approx(sizing.estimated_wiring_kg, rel=1e-9)
    rows = estimate_run_rows(sizing, CASES[case], bom.battery)
    assert [(r.from_part, r.to_part, r.gauge_awg, r.length_m, r.conductors) for r in rows] == [
        (r.from_part, r.to_part, r.gauge_awg, r.length_m, r.conductors) for r in runs]


def test_edited_named_payload_runs_use_the_booked_datasheet_power(designs):  # kit-fix K-3: sizing books datasheet
    sizing, bom = designs["g1_epp_hand"]  # NextVision NightHawk2-UZ, 6 W datasheet
    edited = CASES["g1_epp_hand"].model_copy(update={"payload_power_w": 40.0})
    assert estimate_wire_runs(sizing, edited, bom.battery) == estimate_wire_runs(sizing, CASES["g1_epp_hand"],
                                                                                bom.battery)


def test_no_rows_without_a_matched_set_or_avionics(designs):
    sizing, bom = designs["g1"]
    assert estimate_run_rows(sizing.model_copy(update={"propulsion_match": None}), CASES["g1"], bom.battery) == ()
    assert estimate_run_rows(sizing.model_copy(update={"avionics_set": None}), CASES["g1"], bom.battery) == ()


def test_quadplane_uses_four_lift_rotors(designs):
    names = {r.to_part for r in _rows(designs, "g2")}
    assert {f"vtol_motor_{i}" for i in range(4)} <= names


# -------------------------------------------------------------------------------- connection table reader ---
def test_connection_table_round_trips(designs, tmp_path):
    sizing, bom = designs["g1"]
    path = write_connections_csv(estimate_wire_runs(sizing, CASES["g1"], bom.battery),
                                 tmp_path / "electrical" / "connections.csv")
    read = read_connection_table(path)
    expected = estimate_run_rows(sizing, CASES["g1"], bom.battery)
    assert len(read) == len(expected)
    for got, want in zip(read, expected):
        assert (got.from_part, got.to_part, got.gauge_awg, got.connector, got.conductors, got.kind) == (
            want.from_part, want.to_part, want.gauge_awg, want.connector, want.conductors, want.kind)
        assert got.voltage_v == pytest.approx(want.voltage_v, abs=1e-2)
        assert got.length_m == pytest.approx(want.length_m, abs=1e-4)
        assert (got.current_a is None) == (want.current_a is None)
        if want.current_a is not None:
            assert got.current_a == pytest.approx(want.current_a, abs=1e-4)


def test_connection_table_reader_refuses_bad_header_and_rows(tmp_path):
    good = ",".join(CONNECTIONS_COLUMNS)
    row = "battery,power_module,16.80,20.0,12,0.5,XT60,30.0,0.5,2,0.001,power,"
    cases = {
        "header": ("from,to\nbattery,power_module\n", "header"),
        "gauge": (f"{good}\n{row.replace(',12,', ',twelve,')}\n", "gauge"),
        "length": (f"{good}\n{row.replace(',0.5,XT60', ',-0.5,XT60')}\n", "length"),
        "kind": (f"{good}\n{row.replace(',power,', ',bogus,')}\n", "kind"),
        "short": (f"{good}\nbattery,power_module\n", "cells"),
    }
    for name, (text, message) in cases.items():
        path = tmp_path / f"{name}.csv"
        path.write_text(text, encoding="utf-8")
        with pytest.raises(CostEstimateError, match=message):
            read_connection_table(path)
    with pytest.raises(CostEstimateError):
        read_connection_table(tmp_path / "missing.csv")


def test_connection_table_reader_refuses_non_ascii_digits_in_conductors(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text(",".join(CONNECTIONS_COLUMNS) + "\n"
                    "battery,power_module,16.80,20.0,12,0.5,XT60,30.0,0.5,²,0.001,power,\n", encoding="utf-8")
    with pytest.raises(CostEstimateError, match="conductors"):
        read_connection_table(path)


def test_connection_table_reader_accepts_blank_current(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text(",".join(CONNECTIONS_COLUMNS) + "\n"
                    "flight_controller,gps,5.00,,26,0.3,JST-GH (Pixhawk DS-009),,,4,0.0001,signal,\n",
                    encoding="utf-8")
    (row,) = read_connection_table(path)
    assert row.current_a is None and row.gauge_awg == 26


def test_parse_awg_inverts_awg_text():
    for awg in (26, 12, 0, -1):
        assert parse_awg(awg_text(awg)) == awg
    assert parse_awg("2/0") == -1
    for bad in ("", "x", "0", "-3", "1/2", "²", "²/0"):
        with pytest.raises(CostEstimateError):
            parse_awg(bad)


# --------------------------------------------------------------------------------------------- pricing ---
# Task 11c: the `designs` fixture's g1 is the standalone-sized G1 reference (size_aircraft), which on the NextVision
# Raptor flies an 18650 3S8P pack (the 1.0 kg Custom G1 before it flew 18650 2S16P: gauges {8, 10, 18, 26}, AS150,
# XT90); closed on its kit (the golden, the README) the Raptor G1 flies a 21700 3S5P instead. Its gauges are
# {12, 18, 26}; XT60 x2, XT30 x4, JST-GH x5, servo plugs x5.
def test_g1_wire_metres_and_connectors(designs):
    rows = _rows(designs, "g1")
    lines = _by_item(wiring_lines(rows, default_price_list(), routed=True))
    metres = {awg: sum(r.length_m * r.conductors for r in rows if r.gauge_awg == awg and r.connector != PM_CABLE)
              for awg in (12, 18, 26)}
    assert {int(k.rsplit(":", 1)[1]) for k in lines if k.startswith("wire:silicone:")} == {12, 18, 26}
    for awg, expected in metres.items():
        line = lines[f"wire:silicone:{awg}"]
        assert line.quantity == pytest.approx(expected) and line.unit == "m" and line.group == "wiring"
        assert line.label == f"Wire {awg} AWG silicone" and line.is_priced
    all_26 = sum(r.length_m * r.conductors for r in rows if r.gauge_awg == 26)
    assert lines["wire:silicone:26"].quantity < all_26  # the module cable's wire is not bought
    counts = {item: lines[item].quantity for item in lines if item.startswith("connector:")}
    # Task 17a re-pin (flat g1 of `designs`, pod-boom plan): gauges {12, 18, 26} as before; servo plugs 5 -> 6
    assert counts == {"connector:XT60": 2, "connector:XT30": 4, "connector:JST-GH": 5, "connector:servo-plug": 6}
    assert all(lines[f"connector:{name}"].is_priced for name in ("XT60", "XT30"))
    assert not lines["connector:JST-GH"].is_priced and NO_ESTIMATE_FLAG in lines["connector:JST-GH"].cost_flags


def test_the_heavy_pack_connectors_are_priced_by_the_pair(catalog):
    """The power connectors of the standalone-sized G1 mission with its 1.0 kg Custom payload, whichever class its
    currents need, are priced by the pair. Task 17a: on the cell-built packs it sizes on a 6S3P pack and draws 16 A, so
    its runs are an XT60 and an XT30 (it was a 2S pack drawing 47 A on AS150s, Task 13f); the rule is the same."""
    sizing = size_aircraft(G1_CUSTOM_PAYLOAD)
    bom = select_bom(catalog, component_needs(sizing, G1_CUSTOM_PAYLOAD))
    rows = estimate_run_rows(sizing, G1_CUSTOM_PAYLOAD, bom.battery)
    lines = _by_item(wiring_lines(rows, default_price_list(), routed=True))
    power = {f"connector:{r.connector}" for r in rows if r.kind == "power"}
    assert power and all(lines[name].is_priced and NO_ESTIMATE_FLAG not in lines[name].cost_flags for name in power)
    assert all(lines[name].unit == "pair" and lines[name].label == f"Connector {name.split(':')[1]}" for name in power)


def test_wire_and_connectors_are_bought_in_whole_units(round_designs):  # ruling C-17; a 12 AWG run
    # Task 13g: the round g1_epp_hand's, the pusher whose motor feed runs to the boom's end, as the retired g1_vtail's
    prices = default_price_list()
    lines = _by_item(wiring_lines(_rows(round_designs, "g1_epp_hand"), prices, routed=True))
    wire = lines["wire:silicone:12"]
    close = [r for r in prices.exact("wire:silicone:12") if r.unit_qty <= OVERSIZED_LISTING_FACTOR * wire.quantity]
    totals = [math.ceil(wire.quantity / r.unit_qty) * r.price_usd for r in close]
    assert wire.cost_low_usd == pytest.approx(min(totals)) and wire.cost_high_usd == pytest.approx(max(totals))
    # two 1 m listings, 2 of each
    assert wire.cost_low_usd == pytest.approx(2.40) and wire.cost_high_usd == pytest.approx(4.29)
    # Task 11c: the standalone G1 V-tail carried the NextVision Raptor (18650 4S5P), so its 12 AWG need was 1.848 m
    # (2.059 m with the 1.0 kg internal Custom payload). Task 13g: g1_epp_hand's need is 1.807 m (this test's own
    # run, 2026-12-26): 2 x 1 m bought. Task 17a: re-sized on the cell-built packs (4S2P), its only 12 AWG run is
    # 0.119 m: 1 x 1 m bought, still a whole listing
    assert any(f.startswith("bought 1 m (1 x 1)") and "need 0.1187" in f for f in wire.cost_flags), wire.cost_flags
    assert not any("30.48" in f for f in wire.cost_flags)  # review M1: the 100 ft spool is not one aircraft's buy
    assert wire.cost_basis == "exact"
    xt60 = lines["connector:XT60"]  # a 5-set pack for one pair (Task 17a: two before the re-size)
    assert xt60.cost_low_usd == pytest.approx(8.99) and xt60.cost_high_usd == pytest.approx(8.99)
    assert any("bought 5 pair (1 x 5); need 1" in f for f in xt60.cost_flags)
    exact_fit = wiring_lines((run_row("a", "b", length=5.0, conductors=1, awg=26),), prices, routed=True)[0]
    assert not any(f.startswith("bought") for f in exact_fit.cost_flags)  # a 5 m reel for 5 m: nothing left over


def test_parallel_run_wire_is_length_times_conductors():
    runs = (run_row("a", "b", length=0.4437, conductors=2, awg=12), run_row("c", "d", length=3.0, conductors=4, awg=6))
    lines = _by_item(wiring_lines(runs, default_price_list(), routed=True))
    assert lines["wire:silicone:12"].quantity == pytest.approx(0.8874)  # 0.4437 m x 2 conductors
    assert lines["wire:silicone:6"].quantity == pytest.approx(12.0)  # a parallel run: 3.0 m x 4 conductors


def test_connection_table_feeds_wiring_lines_end_to_end(tmp_path):
    path = tmp_path / "connections.csv"
    path.write_text(",".join(CONNECTIONS_COLUMNS) + "\n"
                    "battery,power_module,16.80,20.0,12,0.0,XT60,30.0,0.5,2,0.001,power,\n"
                    "power_module,cruise_motor,16.80,18.8,12,0.4437,XT60,30.0,0.5,2,0.001,power,\n"
                    "flight_controller,gps,5.00,0.2,26,0.1627,JST-GH (Pixhawk DS-009),,,4,0.0001,signal,\n",
                    encoding="utf-8")
    lines = _by_item(wiring_lines(read_connection_table(path), default_price_list(), routed=True))
    assert lines["wire:silicone:12"].quantity == pytest.approx(0.8874)
    assert lines["wire:silicone:26"].quantity == pytest.approx(0.6508)
    assert lines["connector:XT60"].quantity == 2 and lines["connector:JST-GH"].quantity == 1
    assert not any(ESTIMATE_RUN_SET_FLAG in ln.cost_flags for ln in lines.values())


def test_zero_length_runs_and_module_cable_add_no_lines(designs):  # Review Focus 4
    # g3: its 12 AWG DC-DC -> power module run is 0 m. (g2's 0 m 6 AWG battery lead now has the half-pack length: the
    # node sits at the booked pack's forward face, kit-fix K-11.) Payload placement Phase A Task 5 (4197bd1): the
    # internal payload's 25 A feed from its regulator now runs from the constant section, so it is 12 AWG too; the
    # 12 AWG line is the runs with length alone, so the 0 m run adds nothing to it.
    zero = _rows(designs, "g3")
    twelve = [r for r in zero if r.gauge_awg == 12]
    with_length = [r for r in twelve if r.length_m > 0.0]
    assert len(twelve) - len(with_length) == 1 and with_length  # the 0 m run is in the table, beside the feed
    zero_lines = _by_item(wiring_lines(zero, default_price_list(), routed=True))
    assert zero_lines["wire:silicone:12"].quantity == pytest.approx(sum(r.length_m * r.conductors for r in with_length))
    rows = _rows(designs, "g2")  # g2: a module cable with length
    lines = wiring_lines(rows, default_price_list(), routed=True)
    assert not any(PM_CABLE in ln.item or PM_CABLE in ln.label for ln in lines)
    assert all(ln.quantity > 0 for ln in lines)
    assert all(ln.cost_low_usd is None or ln.cost_low_usd > 0 for ln in lines)
    assert sum(r.length_m * r.conductors for r in rows if r.connector == PM_CABLE) > 0
    from src.tools.cost.wiring_pricing import _is_servo_run  # noqa: PLC0415  (review-17d M10: a servo run's wire: its lead)
    expected_26 = sum(r.length_m * r.conductors for r in rows
                      if r.gauge_awg == 26 and r.connector != PM_CABLE and not _is_servo_run(r))
    assert _by_item(lines)["wire:silicone:26"].quantity == pytest.approx(expected_26)


def test_regulators_are_builder_supplied_lines(designs):  # g1: two regulator lines, flag "builder-supplied"
    lines = wiring_lines(_rows(designs, "g1"), default_price_list(), routed=True)
    regulators = line_with(lines, "Builder-supplied regulator")
    assert {ln.label for ln in regulators} == {"Builder-supplied regulator (telemetry)",
                                               "Builder-supplied regulator (payload)"}
    for ln in regulators:
        assert BUILDER_SUPPLIED_FLAG in ln.cost_flags and ln.group == "wiring" and ln.quantity == 1
        # 8-15 W needs: the only comparable is a 300 W class, beyond the headroom -> no estimate
        assert not ln.is_priced and NO_ESTIMATE_FLAG in ln.cost_flags


def test_g3_regulator_in_class_is_priced_by_comparables(designs):
    lines = wiring_lines(_rows(designs, "g3"), default_price_list(), routed=True)
    (regulator,) = line_with(lines, "Builder-supplied regulator")
    assert regulator.is_priced and regulator.cost_basis == "comparables"
    assert BUILDER_SUPPLIED_FLAG in regulator.cost_flags
    assert any("few comparables" in f for f in regulator.cost_flags)  # one comparable: range widened
    assert regulator.cost_low_usd == pytest.approx(156.31 * 0.75, rel=1e-3)


def test_g3_hv_connectors_grouped_by_rating(designs):
    rows = _rows(designs, "g3")
    lines = wiring_lines(rows, default_price_list(), routed=True)
    hv_rows = [r for r in rows if r.connector.startswith("HV connector")]
    hv_lines = line_with(lines, HV_LABEL)
    assert len(hv_rows) == 8
    assert sum(ln.quantity for ln in hv_lines) == len(hv_rows)
    assert len(hv_lines) == len({r.connector for r in hv_rows})
    by_amps = {round(float(ln.item.split("/")[1].split(" A")[0])): ln for ln in hv_lines}
    # Task 11: the genset booked from the catalogue rows (bec8198, ruling L-10) moves g3 to 289.25 kg on a 49S20P buffer
    # pack (was 50S9P, 298.15 kg): the battery feed 237 -> 230 A and the lift feeds 76 -> 74 A (210 V DC class).
    # Ruling L-17 (d10c536, found at later-queue Task 15): matched passes book the BOM's 19.0 kg genset, so g3 moves to
    # 296.689 kg back on a 50S9P buffer pack: the battery feed 230 -> 235 A and the lift feeds 74 -> 75 A
    # Payload placement Phase A Task 5 (4197bd1): the internal payload's shorter wiring takes g3 to 290.065 kg on a
    # 49S20P 2.2Ah buffer pack: the battery feed 235 -> 231 A and the lift feeds 75 -> 74 A
    # Task 17a (g3 not worked on; re-pinned as it now sizes, 300.486 kg on a 50S5P Tattu G-Tech pack): the battery feed
    # 241 A, the lift feeds 77 A
    assert by_amps[241].quantity == 1 and by_amps[241].is_priced  # SB350: 350 A still within the class
    assert by_amps[77].quantity == 4 and not by_amps[77].is_priced  # four lift feeds, one line
    assert all(BUILDER_SUPPLIED_FLAG in ln.cost_flags and ln.unit == "pair" for ln in hv_lines)
    assert not any(ln.item.startswith("connector:HV") for ln in lines)


def test_g3_builder_supplied_dc_dc_has_no_estimate(designs):
    lines = wiring_lines(_rows(designs, "g3"), default_price_list(), routed=True)
    (dc_dc,) = [ln for ln in lines if ln.label == "Builder-supplied DC-DC converter"]
    assert not dc_dc.is_priced and BUILDER_SUPPLIED_FLAG in dc_dc.cost_flags and dc_dc.quantity == 1


def test_estimate_flag_only_without_routed_table(designs):
    rows = _rows(designs, "g3")
    estimated = wiring_lines(rows, default_price_list(), routed=False)
    routed = wiring_lines(rows, default_price_list(), routed=True)
    assert estimated and all(ESTIMATE_RUN_SET_FLAG in ln.cost_flags for ln in estimated)
    assert not any(ESTIMATE_RUN_SET_FLAG in ln.cost_flags for ln in routed)
    assert [ln.item for ln in estimated] == [ln.item for ln in routed]


def test_no_runs_no_lines():
    assert wiring_lines((), default_price_list(), routed=False) == ()


# ------------------------------------------------------------------------ builder-supplied matching rules ---
def test_regulator_band_input_voltage_and_oversize():
    runs = (run_row("power_module", "x_regulator", voltage=25.2, current=1.0, awg=18, connector="XT30", kind="feed"),
            run_row("x_regulator", "x", voltage=12.0, current=2.0, awg=18, connector="XT30", kind="feed"))  # 24 W
    rated = {"rated_w": 24.0 * REGULATOR_POWER_HEADROOM, "max_input_v": 30.0, "rated_v": 12.0, "rated_a": 8.0}

    def priced(**override) -> bool:
        prices = PriceList((electrical_row("cmp:regulator:a", 20.0, 1, **{**rated, **override}),))
        (line,) = line_with(wiring_lines(runs, prices, routed=True), "Builder-supplied regulator")
        return line.is_priced

    assert priced()  # exactly at the headroom edge
    assert not priced(rated_w=24.0 * REGULATOR_POWER_HEADROOM + 1.0)  # a larger class
    assert not priced(rated_w=23.0)  # cannot carry the load
    assert not priced(max_input_v=25.0)  # cannot take the input
    assert not priced(max_input_v=None)  # blank attribute the key needs: not shown to be inside


def test_current_sensor_matches_on_current_and_voltage():
    runs = (run_row("battery", CURRENT_SENSOR, voltage=25.2, current=60.0, connector="AS150"),)
    inside = electrical_row("cmp:current_sensor:s", 30.0, 1, rated_a=100.0, rated_v=60.0)
    low = electrical_row("cmp:current_sensor:t", 20.0, 2, rated_a=50.0, rated_v=60.0)
    for rows, priced in (((inside,), True), ((low,), False), ((), False)):
        lines = wiring_lines(runs, PriceList(rows), routed=True)
        (sensor,) = [ln for ln in lines if ln.label == "Builder-supplied current sensor"]
        assert sensor.is_priced is priced and BUILDER_SUPPLIED_FLAG in sensor.cost_flags


def test_each_connector_row_is_doubled_to_a_mated_pair_and_pair_rows_are_not():
    runs = (run_row("battery", "power_distribution", voltage=205.8, current=232.0, connector=HV_TEXT),)
    each = electrical_row("cmp:hv_connector:a", 59.55, 1, rated_v=600.0, rated_a=350.0)
    pair = electrical_row("cmp:hv_connector:b", 100.0, 2, rated_v=600.0, rated_a=350.0, unit="pair")
    (only_each,) = line_with(wiring_lines(runs, PriceList((each,)), True), HV_LABEL)
    assert only_each.cost_low_usd == pytest.approx(59.55 * 2 * 0.75)  # one comparable: widened; two housings a pair
    (only_pair,) = line_with(wiring_lines(runs, PriceList((pair,)), True), HV_LABEL)
    assert only_pair.cost_low_usd == pytest.approx(100.0 * 0.75)
    (mixed,) = line_with(wiring_lines(runs, PriceList((each, pair)), True), HV_LABEL)
    assert not mixed.is_priced  # mixed units cannot be put on one per-pair basis


def test_over_current_connector_uses_the_high_current_class():
    runs = (run_row("battery", "power_module", voltage=25.2, current=180.0, connector=OVER_TEXT),)
    row = electrical_row("cmp:high_current_connector:a", 40.0, 1, rated_v=60.0, rated_a=200.0)
    (line,) = line_with(wiring_lines(runs, PriceList((row,)), True), "Builder-supplied")
    assert line.is_priced and "over-current" in line.label


def test_unknown_connector_text_is_a_counted_no_estimate_line():
    runs = (run_row("a", "b", connector="Deans T-plug"),)
    lines = wiring_lines(runs, PriceList(()), routed=True)
    connector = lines[-1]
    assert connector.item == "connector:Deans T-plug" and not connector.is_priced


def test_a_servo_run_its_own_lead_covers_buys_no_wire_or_plugs():
    """review-17d M10: a servo's run that needs no extension bought its wire by the metre, though the servo's own lead
    covers it. A servo's run buys neither wire nor plugs of its own: its lead, and any extension, are its wire."""
    from src.tools.cost.wiring_pricing import wiring_lines  # noqa: PLC0415
    from src.tools.electrical.run_set import SERVO_PLUG  # noqa: PLC0415

    servo = RunRow("flight_controller", "aileron servo left", 5.0, None, 26, 0.20, SERVO_PLUG, 3, "signal")
    other = RunRow("flight_controller", "gps", 5.0, None, 26, 0.30, "JST-GH 6-pin", 6, "signal")
    lines = {ln.item: ln for ln in wiring_lines([servo, other], default_price_list(), routed=True)}
    assert lines["wire:silicone:26"].quantity == pytest.approx(0.30 * 6)
    assert not any(SERVO_PLUG in key for key in lines)

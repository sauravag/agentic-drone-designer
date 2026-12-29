"""Pricing rules (Task 5): exact, bundle and comparable prices, matching keys, widening and cost lines."""

import datetime as dt
from types import SimpleNamespace
from typing import Any, Optional

import pytest
from pydantic import ValidationError

from src.schemas.components import (Cell, CruiseMotor, Esc, FlightController, Payload, Propeller, TelemetryLink,
                                    VtolMotor)
from src.schemas.cost import CostLine
from src.schemas.price_list import (
    COMPARABLE_FILES,
    AvionicsPriceRow,
    CellPriceRow,
    EscPriceRow,
    MotorPriceRow,
    PackAssemblyPriceRow,
    PayloadPriceRow,
    PriceRow,
    PropellerPriceRow,
)
from src.tools.cost import comparables, parts, rules
from src.tools.cost.price_list import PriceList, default_price_list
from src.tools.cost.rules import Priced
from src.tools.database.matcher import ARK_STACK_PRICE_KEYS

RETRIEVED: dt.date = dt.date(2026, 12, 2)
INCH_M: float = 0.0254


def price_row(model: type[PriceRow], key: str, price: float, *, vendor: str = "Shop", line: int = 1,
              **extra: Any) -> PriceRow:
    """An in-memory price row (USD, dated, sourced); a comparable row sits in its category's file."""
    key_parts = key.split(":")
    source_file = COMPARABLE_FILES[key_parts[1]] if key.startswith("cmp:") else "test.csv"
    fields: dict[str, Any] = {"item_key": key, "vendor": vendor, "product": f"{key} at {vendor}", "price_usd": price,
                              "currency_original": "USD", "price_original": price,
                              "source_url": "https://example.com/p", "retrieved": RETRIEVED, "unit": "each",
                              "unit_qty": 1, "vat": "excl", "source_file": source_file, "line": line}
    return model(**{**fields, **extra})


def motor_row(slug: str, price: float, line: int, **attrs: Any) -> PriceRow:
    return price_row(MotorPriceRow, f"cmp:motor:{slug}", price, line=line, **attrs)


def cruise_motor(name: str, kv: float, continuous_w: float = 200.0) -> CruiseMotor:
    return CruiseMotor(name=name, mass_kg=0.06, max_power_w=continuous_w * 1.5, continuous_power_w=continuous_w,
                       kv=kv, voltage_v=16.8, diameter_m=0.028, length_m=0.03)


def propeller(d_in: float, p_in: float, folding: bool = False) -> Propeller:
    return Propeller(name=f"Prop {d_in}x{p_in}", mass_kg=0.02, diameter_m=d_in * INCH_M, pitch_m=p_in * INCH_M,
                     max_power_w=450.0, application="cruise", is_folding=folding)


def payload(name: str, sensor: str, mass: float, vendor: Optional[str] = None) -> Payload:
    return Payload(name=name, mass_kg=mass, sensor_type=sensor, power_w=10.0, length_m=0.1, width_m=0.1,
                   height_m=0.1, vendor=vendor)


def matches(prices: list[float]) -> tuple[tuple[PriceRow, float], ...]:
    return tuple((motor_row(f"m{i}", p, i + 1, kv=1000), float(i)) for i, p in enumerate(prices))


# ----------------------------------------------------------------------------------------------- rules ---
def test_exact_single_retailer_is_a_point() -> None:
    priced = rules.exact_price((price_row(AvionicsPriceRow, "CubePilot Here4", 267.59),))
    assert priced is not None
    assert (priced.low_usd, priced.high_usd, priced.basis) == (267.59, 267.59, "exact")


def test_exact_several_retailers_give_min_max() -> None:
    rows = (price_row(AvionicsPriceRow, "X", 546.0, vendor="A", line=1),
            price_row(AvionicsPriceRow, "X", 450.0, vendor="B", line=2))
    priced = rules.exact_price(rows)
    assert priced is not None and (priced.low_usd, priced.high_usd) == (450.0, 546.0)
    four = rules.scaled(priced, 4)
    assert (four.low_usd, four.high_usd) == (1800.0, 2184.0)


def test_exact_uses_the_unit_price_of_a_pack() -> None:
    pack = price_row(AvionicsPriceRow, "connector:XT30", 9.99, unit="pair", unit_qty=5)
    priced = rules.exact_price((pack,))
    assert priced is not None and priced.low_usd == pytest.approx(1.998)


def test_no_rows_is_no_exact_price() -> None:
    assert rules.exact_price(()) is None


def test_three_comparables_are_not_widened() -> None:
    priced = rules.comparable_price(matches([100.0, 140.0, 120.0]))
    assert priced is not None
    assert (priced.low_usd, priced.high_usd) == (100.0, 140.0)
    assert priced.flags == ("comparable-based",)
    assert priced.basis == "comparables"


def test_two_comparables_are_widened() -> None:
    priced = rules.comparable_price(matches([100.0, 140.0]))
    assert priced is not None
    assert (priced.low_usd, priced.high_usd) == pytest.approx((75.0, 175.0))
    assert "few comparables (2): range widened ±25%" in priced.flags
    assert "comparable-based" in priced.flags


def test_one_comparable_is_widened() -> None:
    priced = rules.comparable_price(matches([100.0]))
    assert priced is not None
    assert (priced.low_usd, priced.high_usd) == pytest.approx((75.0, 125.0))
    assert "few comparables (1): range widened ±25%" in priced.flags


def test_no_comparables_is_no_estimate() -> None:
    assert rules.comparable_price(()) is None
    line = rules.line("Cruise motor", "Outrunner X", "propulsion", 1, "each", None, bom_field="cruise_motor")
    assert line.cost_low_usd is None and line.cost_high_usd is None and line.cost_basis is None
    assert "no estimate" in line.cost_flags
    assert line.bom_field == "cruise_motor"


def test_more_than_four_takes_the_closest() -> None:
    rows = [motor_row(f"m{i}", 10.0 + i, i + 1, kv=1000) for i in range(6)]
    distances = [0.5, 0.1, 0.9, 0.2, 0.3, 0.05]
    priced = rules.comparable_price(tuple(zip(rows, distances)))
    assert priced is not None
    assert {r.item_key for r in priced.sources} == {"cmp:motor:m5", "cmp:motor:m1", "cmp:motor:m3", "cmp:motor:m4"}


def test_ties_break_by_item_key_then_vendor_not_price() -> None:
    # ruling C-11: a price tie-break would keep the cheapest rows and bias the range low
    rows = [motor_row(f"m{i}", p, i + 1, kv=1000) for i, p in enumerate([50.0, 10.0, 30.0, 20.0, 5.0])]
    priced = rules.comparable_price(tuple((r, 0.0) for r in reversed(rows)))
    assert priced is not None
    assert [r.item_key for r in priced.sources] == ["cmp:motor:m0", "cmp:motor:m1", "cmp:motor:m2", "cmp:motor:m3"]
    assert (priced.low_usd, priced.high_usd) == (10.0, 50.0)
    same_key = [motor_row("x", 9.0, 1, kv=1000, vendor="B"), motor_row("x", 1.0, 2, kv=1000, vendor="A")]
    first = rules.comparable_price(((same_key[0], 0.0), (same_key[1], 0.0)))
    assert first is not None and [r.vendor for r in first.sources] == ["A", "B"]


def test_bundle_sums_components_and_fails_if_one_missing() -> None:
    a = rules.exact_price((price_row(AvionicsPriceRow, "A", 800.0),))
    b = rules.exact_price((price_row(AvionicsPriceRow, "B", 400.0, line=2),))
    priced = rules.bundle_price((a, b))
    assert priced is not None
    assert (priced.low_usd, priced.high_usd, priced.basis) == (1200.0, 1200.0, "exact")
    assert len(priced.sources) == 2
    assert rules.bundle_price((a, None)) is None
    assert rules.bundle_price(()) is None


def test_bundle_with_a_comparable_part_is_comparable_based() -> None:
    a = rules.exact_price((price_row(AvionicsPriceRow, "A", 800.0),))
    b = rules.comparable_price(matches([100.0, 120.0, 140.0]))
    priced = rules.bundle_price((a, b))
    assert priced is not None and priced.basis == "comparables" and "comparable-based" in priced.flags


def test_line_costs_quantity_times_unit_price() -> None:
    priced = rules.exact_price((price_row(AvionicsPriceRow, "X", 450.0, vendor="A"),
                                price_row(AvionicsPriceRow, "X", 546.0, vendor="B", line=2)))
    line = rules.line("Lift ESC", "ESC 30A 12S", "propulsion", 4, "each", priced)
    assert (line.cost_low_usd, line.cost_high_usd) == (1800.0, 2184.0)
    assert line.cost_sources == ("test.csv:1", "test.csv:2")
    assert line.cost_basis == "exact"


def test_line_flags_a_vat_inclusive_price() -> None:
    priced = rules.exact_price((price_row(AvionicsPriceRow, "X", 10.0, vat="incl"),))
    assert "price includes VAT" in rules.line("X", "X", "avionics", 1, "each", priced).cost_flags


def test_unstated_vat_basis_is_not_a_line_flag() -> None:  # review M7: the estimate's footnote says it once
    priced = rules.exact_price((price_row(AvionicsPriceRow, "X", 10.0, vat="unknown"),))
    assert rules.VAT_UNKNOWN_FLAG not in rules.line("X", "X", "avionics", 1, "each", priced).cost_flags


def test_line_flags_a_not_representative_price_note() -> None:
    row = price_row(AvionicsPriceRow, "CubePilot Here3", 1240.0, notes="IR-Lock premium; not representative")
    line = rules.line("GPS", "CubePilot Here3", "avionics", 1, "each", rules.exact_price((row,)))
    assert any("not representative" in f for f in line.cost_flags)


def test_line_from_a_cautioned_row_sets_price_caution() -> None:
    row = price_row(AvionicsPriceRow, "CubePilot Here3", 1240.0, notes="IR-Lock premium; not representative")
    line = rules.line("GPS", "CubePilot Here3", "avionics", 1, "each", rules.exact_price((row,)))
    assert line.price_caution is True


def test_line_from_clean_rows_has_no_price_caution() -> None:
    row = price_row(AvionicsPriceRow, "CubePilot Here3", 1240.0, notes="catalogue price")
    line = rules.line("GPS", "CubePilot Here3", "avionics", 1, "each", rules.exact_price((row,)))
    assert line.price_caution is False


def test_legacy_cost_line_derives_price_caution_from_its_flags() -> None:
    data = {"label": "X", "item": "X", "group": "avionics", "quantity": 1, "unit": "each",
            "cost_flags": ["price note: refurbished (X)"]}  # a record saved before the field: no "price_caution" key
    assert CostLine.model_validate(data).price_caution is True
    assert CostLine.model_validate({**data, "cost_flags": ["no estimate"]}).price_caution is False


def test_cost_line_refuses_a_figure_without_a_source() -> None:
    with pytest.raises(ValidationError):
        CostLine(label="X", item="X", group="avionics", quantity=1, unit="each", cost_low_usd=1, cost_high_usd=2,
                 cost_basis="exact", cost_sources=())


def test_cost_line_refuses_one_figure_low_above_high_or_no_basis() -> None:
    common: dict[str, Any] = {"label": "X", "item": "X", "group": "avionics", "quantity": 1, "unit": "each",
                              "cost_basis": "exact", "cost_sources": ("a.csv:2",)}
    with pytest.raises(ValidationError):
        CostLine(**common, cost_low_usd=1)
    with pytest.raises(ValidationError):
        CostLine(**common, cost_low_usd=3, cost_high_usd=2)
    with pytest.raises(ValidationError):
        CostLine(**{**common, "cost_basis": None}, cost_low_usd=1, cost_high_usd=2)


# ------------------------------------------------------------------------------------------ comparables ---
def test_motor_key_stator_and_kv_band() -> None:
    prices = PriceList(rows=(
        motor_row("x2212-1000", 15.0, 1, stator_diameter_mm=22, stator_height_mm=12, kv=1000),
        motor_row("x2216-1000", 18.0, 2, stator_diameter_mm=22, stator_height_mm=16.5, kv=1000),
        motor_row("x2212-1400", 16.0, 3, stator_diameter_mm=22, stator_height_mm=12, kv=1400),
        motor_row("blank-stator", 9.0, 4, kv=1000),
    ))
    found = comparables.motor_matches(cruise_motor("Outrunner 2212-966KV", 966.0), prices)
    assert [r.item_key for r, _ in found] == ["cmp:motor:x2212-1000"]
    assert found[0][1] == pytest.approx(abs(1000 - 966) / 966)


def test_axial_motor_matches_by_power() -> None:
    prices = PriceList(rows=(
        motor_row("ax-28kw", 900.0, 1, kv=26, rated_power_w=28_000),
        motor_row("ax-50kw", 1500.0, 2, kv=26, rated_power_w=50_000),
        motor_row("ax-no-power", 700.0, 3, kv=25),
    ))
    found = comparables.motor_matches(cruise_motor("Axial-flux AX-40-25KV", 25.0, continuous_w=30_000), prices)
    assert [r.item_key for r, _ in found] == ["cmp:motor:ax-28kw"]


def lift_motor(name: str) -> VtolMotor:
    return VtolMotor(name=name, mass_kg=0.38, max_thrust_n=50, max_power_w=1800, voltage_v=50.4, diameter_m=0.068,
                     length_m=0.03)


def test_lift_motor_without_kv_field_takes_kv_from_its_name() -> None:
    # ruling C-4: the 210 KV 6215 is outside any band around 111 KV and must never price "Lift 6215-111KV"
    prices = PriceList(rows=(motor_row("6215-210", 140.0, 1, stator_diameter_mm=62, stator_height_mm=15, kv=210),
                             motor_row("6215-120", 150.0, 2, stator_diameter_mm=62, stator_height_mm=15, kv=120)))
    found = comparables.motor_matches(lift_motor("Lift 6215-111KV"), prices)
    assert [r.item_key for r, _ in found] == ["cmp:motor:6215-120"]


def test_motor_with_no_kv_anywhere_matches_nothing() -> None:
    prices = PriceList(rows=(motor_row("6215", 140.0, 1, stator_diameter_mm=62, stator_height_mm=15, kv=111),))
    assert comparables.motor_matches(lift_motor("Lift 6215"), prices) == ()


def test_prop_key_dp_within_ten_percent_and_folding() -> None:
    def prop_row(slug: str, d: float, p: float, folding: str, line: int) -> PriceRow:
        return price_row(PropellerPriceRow, f"cmp:propeller:{slug}", 5.0, line=line, diameter_in=d, pitch_in=p,
                         folding=folding)

    prices = PriceList(rows=(prop_row("11x8.5", 11, 8.5, "no", 1), prop_row("12x8", 12, 8, "no", 2),
                             prop_row("10x8-folding", 10, 8, "yes", 3)))
    found = comparables.propeller_matches(propeller(10, 8), prices)
    assert [r.item_key for r, _ in found] == ["cmp:propeller:11x8.5"]
    assert found[0][1] == pytest.approx(0.10 + 0.0625)
    folded = comparables.propeller_matches(propeller(10, 8, folding=True), prices)
    assert [r.item_key for r, _ in folded] == ["cmp:propeller:10x8-folding"]


def test_esc_key_current_and_voltage_headroom() -> None:
    def esc_row(slug: str, amps: float, volts: float, line: int) -> PriceRow:
        return price_row(EscPriceRow, f"cmp:esc:{slug}", 20.0, line=line, continuous_a=amps, max_voltage_v=volts)

    prices = PriceList(rows=(esc_row("40a-14s", 40, 60, 1), esc_row("30a-4s", 30, 16.8, 2),
                             esc_row("80a-12s", 80, 50.4, 3), esc_row("40a-30s", 40, 126, 4)))
    esc = Esc(name="ESC 40A 12S", mass_kg=0.06, continuous_current_a=40, burst_current_a=60, max_voltage_v=50.4,
              efficiency=0.95, length_m=0.05, width_m=0.03, height_m=0.01)
    assert [r.item_key for r, _ in comparables.esc_matches(esc, prices)] == ["cmp:esc:40a-14s"]


def test_cell_key_chemistry_format_capacity() -> None:
    def cell_row(slug: str, chem: str, fmt: str, ah: float, line: int) -> PriceRow:
        return price_row(CellPriceRow, f"cmp:cell:{slug}", 7.0, line=line, chemistry=chem, cell_format=fmt,
                         capacity_ah=ah)

    prices = PriceList(rows=(cell_row("p42a", "li_ion", "21700", 4.2, 1), cell_row("p45b", "li_ion", "21700", 4.5, 2),
                             cell_row("30q", "li_ion", "18650", 4.2, 3), cell_row("big", "li_ion", "21700", 5.0, 4),
                             cell_row("lipo", "lipo", "21700", 4.2, 5)))
    cell = Cell(name="Li-ion 21700 power 4.2Ah", mass_kg=0.07, chemistry="li_ion", cell_class="power",
                nominal_voltage_v=3.6, max_voltage_v=4.2, capacity_wh=4.2 * 3.6, max_current_a=45, length_m=0.07,
                width_m=0.021, height_m=0.021)
    found = comparables.cell_matches(cell, prices)
    assert [r.item_key for r, _ in found] == ["cmp:cell:p42a", "cmp:cell:p45b"]


def test_payload_key_sensor_type_and_mass() -> None:
    prices = PriceList(rows=(
        price_row(PayloadPriceRow, "cmp:payload:a", 1000.0, line=1, sensor_type="eo_ir", mass_kg=0.6),
        price_row(PayloadPriceRow, "cmp:payload:b", 1000.0, line=2, sensor_type="eo_ir", mass_kg=0.9),
        price_row(PayloadPriceRow, "cmp:payload:c", 1000.0, line=3, sensor_type="multispectral", mass_kg=0.5),
        price_row(PayloadPriceRow, "cmp:payload:d", 1000.0, line=4, sensor_type="eo_ir"),
    ))
    found = comparables.payload_matches(payload("Gimbal 0.5", "eo_ir", 0.5), prices)
    assert [r.item_key for r, _ in found] == ["cmp:payload:a"]  # d: mass not stated, cannot be shown in key


def test_named_payload_with_type_and_mass_is_a_comparable() -> None:
    prices = PriceList(rows=(
        price_row(PayloadPriceRow, "SIYI UniPod MT11", 5038.95, line=1, sensor_type="eo_ir", mass_kg=0.5335),
        price_row(PayloadPriceRow, "SIYI ZT6", 3158.25, line=2),  # no recorded type/mass: never matches
    ))
    priced = parts.price_part(payload("NextVision Raptor", "eo_ir", 0.5, vendor="NextVision"), prices)
    assert priced is not None and priced.basis == "comparables"
    assert [r.item_key for r in priced.sources] == ["SIYI UniPod MT11"]


def test_datalink_key_range_band() -> None:
    prices = PriceList(rows=(
        price_row(AvionicsPriceRow, "cmp:datalink:a", 1700.0, line=1, rated_range_km=50),
        price_row(AvionicsPriceRow, "cmp:datalink:b", 900.0, line=2, rated_range_km=10),
    ))
    link = TelemetryLink(name="Radio", mass_kg=0.03, band="2.4 GHz", rated_range_km=40, serial_protocol=2)
    assert [r.item_key for r, _ in comparables.datalink_matches(link, prices)] == ["cmp:datalink:a"]


def test_pack_assembly_series_band() -> None:
    prices = PriceList(rows=tuple(
        price_row(PackAssemblyPriceRow, f"cmp:pack_assembly:{s}s", 10.0, line=s, chemistry="li_ion", max_series=s,
                  continuous_a=40)
        for s in (3, 4, 8, 9)))
    found = comparables.pack_assembly_matches("li_ion", 4, 30.0, prices)
    assert [r.item_key for r, _ in found] == ["cmp:pack_assembly:4s", "cmp:pack_assembly:8s"]


def test_pack_assembly_bms_must_carry_the_pack_current() -> None:
    prices = PriceList(rows=(
        price_row(PackAssemblyPriceRow, "cmp:pack_assembly:12a", 20.70, line=1, chemistry="li_ion", max_series=4,
                  continuous_a=12),
        price_row(PackAssemblyPriceRow, "cmp:pack_assembly:30a", 57.50, line=2, chemistry="li_ion", max_series=4,
                  continuous_a=30),
    ))
    at_30 = comparables.pack_assembly_matches("li_ion", 4, 30.0, prices)
    assert [r.item_key for r, _ in at_30] == ["cmp:pack_assembly:30a"]  # 12 A board would under-price the pack
    assert comparables.pack_assembly_matches("li_ion", 4, 40.0, prices) == ()  # none carries 40 A: no estimate
    assert comparables.pack_assembly_matches("li_ion", 4, None, prices) == ()  # current unknown: key unchecked
    assert rules.line("Pack", "pack assembly", "energy", 1, "each", rules.comparable_price(
        comparables.pack_assembly_matches("li_ion", 4, 40.0, prices))).cost_flags == ("no estimate",)


def test_pack_peak_current_sums_cruise_and_lift_escs() -> None:
    esc = Esc(name="ESC 30A 12S", mass_kg=0.05, continuous_current_a=30, burst_current_a=40, max_voltage_v=50.4,
              efficiency=0.95, length_m=0.05, width_m=0.03, height_m=0.01)
    bom = SimpleNamespace(cruise_esc=esc.model_copy(update={"continuous_current_a": 60.0}), vtol_esc=esc,
                          vtol_motor_count=4)
    assert parts.pack_peak_current_a(bom) == 180.0  # type: ignore[arg-type]
    assert parts.pack_peak_current_a(SimpleNamespace(cruise_esc=None, vtol_esc=None, vtol_motor_count=0)) is None  # type: ignore[arg-type]


# ------------------------------------------------------------------------------------------------ parts ---
def test_named_payload_is_priced_as_its_product() -> None:
    prices = PriceList(rows=(price_row(PayloadPriceRow, "SIYI ZR10", 549.57),))
    priced = parts.price_part(payload("SIYI ZR10", "eo", 0.4, vendor="SIYI"), prices)
    assert priced is not None and (priced.low_usd, priced.basis) == (549.57, "exact")


def test_custom_payload_is_priced_by_its_class() -> None:
    prices = PriceList(rows=(
        price_row(PayloadPriceRow, "cmp:payload:hs", 12430.0, line=1, sensor_type="hyperspectral", mass_kg=2.5),
        price_row(PayloadPriceRow, "cmp:payload:big", 90000.0, line=2, sensor_type="hyperspectral", mass_kg=28.0),
    ))
    priced = parts.price_part(payload("Hyperspectral imager", "hyperspectral", 3.0), prices)
    assert priced is not None and priced.basis == "comparables"
    assert [r.item_key for r in priced.sources] == ["cmp:payload:hs"]


def test_ark_stack_is_a_bundle_of_its_three_parts() -> None:
    prices = PriceList(rows=tuple(price_row(AvionicsPriceRow, k, p, line=i)
                                  for i, (k, p) in enumerate(zip(ARK_STACK_PRICE_KEYS, (800.0, 400.0, 1199.99)))))
    stack = next(name for name, keys in parts.BUNDLES.items() if keys == ARK_STACK_PRICE_KEYS)
    priced = parts.price_part(FlightController(name=stack, mass_kg=0.3, reference_price_usd="x"), prices)
    assert priced is not None and priced.low_usd == pytest.approx(2399.99)
    assert parts.price_key(stack, PriceList(rows=prices.rows[:2])) is None


def test_unpriced_bundle_falls_back_to_comparables() -> None:
    # rulings C-7/C-10: a quote-only pair (air or ground) is priced from its kind's comparables, flagged
    link = TelemetryLink(name="Doodle Labs Mini Mesh Rider + Boost S-Band (assumed pair)", mass_kg=0.39,
                         band="S", rated_range_km=100, serial_protocol=2,
                         ground_unit_name="Doodle Labs Mini Mesh Rider + Boost S-Band (assumed ground pair)")
    prices = PriceList(rows=(price_row(AvionicsPriceRow, "cmp:datalink:x", 1700.0, rated_range_km=80),))
    air = parts.price_part(link, prices)
    assert air is not None and air.basis == "comparables" and "comparable-based" in air.flags
    ground = parts.price_key(str(link.ground_unit_name), prices, part=link)
    assert ground is not None and ground.low_usd == air.low_usd
    assert parts.price_key(str(link.ground_unit_name), prices) is None  # no part: exact or bundle only


def test_ark_stack_with_a_missing_part_has_no_estimate_without_comparables() -> None:
    prices = PriceList(rows=(price_row(AvionicsPriceRow, ARK_STACK_PRICE_KEYS[0], 800.0),))
    stack = next(name for name, keys in parts.BUNDLES.items() if keys == ARK_STACK_PRICE_KEYS)
    assert parts.price_part(FlightController(name=stack, mass_kg=0.3, reference_price_usd="x"), prices) is None


def test_assumed_pairs_bundle_radio_and_boost() -> None:
    assert parts.BUNDLES["Doodle Labs Mini Mesh Rider + Boost S-Band (assumed pair)"] == (
        "Doodle Labs Mini Mesh Rider", "Doodle Labs Boost S-Band")
    assert parts.BUNDLES["Doodle Labs OEM Mesh Rider + Boost C-Band (assumed ground pair)"] == (
        "Doodle Labs OEM Mesh Rider", "Doodle Labs Boost C-Band")


def test_airspeed_sensor_with_pitot_in_its_mass_is_priced_with_the_pitot() -> None:
    priced = parts.price_key("3DR CAN Airspeed DLVR", default_price_list())
    assert priced is not None
    assert (priced.low_usd, priced.high_usd) == pytest.approx((136.90 + 26.00, 136.90 + 26.00))
    # one row per component: the sensor and the pitot option from the same (DLVR) page, nothing else
    assert [r.item_key for r in priced.sources] == ["3DR CAN Airspeed DLVR", parts.PITOT_SET_KEYS["3DR CAN Airspeed DLVR"]]
    assert all("airspeed-sensor-dlvr" in r.source_url for r in priced.sources)


def test_pitot_bundles_name_sensors_whose_mass_includes_the_pitot() -> None:
    from src.schemas.avionics_catalog import AIRSPEED_SENSORS
    covers = {s.name: s.mass_covers for s in AIRSPEED_SENSORS}
    assert all(covers[name] in ("sensor+pitot", "complete") for name in parts.PITOT_SET_KEYS)


def test_unpriced_part_is_none() -> None:
    assert parts.price_part(cruise_motor("Outrunner 9999-1KV", 1.0), PriceList(rows=())) is None


def test_repo_prices_g1_cruise_parts_by_comparables() -> None:
    prices = default_price_list()
    motor = parts.price_part(cruise_motor("Outrunner 2212-966KV", 966.0), prices)
    assert motor is not None and len(motor.sources) == 3 and (motor.low_usd, motor.high_usd) == (14.50, 20.99)
    prop = parts.price_part(propeller(10, 8), prices)
    assert prop is not None and (prop.low_usd, prop.high_usd) == pytest.approx((3.69 * 0.75, 4.59 * 1.25))


def test_repo_prices_reference_pack_assemblies() -> None:
    prices = default_price_list()
    # g1_epp_hand: one 30 A ESC -> the 30 A board. Task 5: the 100 A Batteryspace board (added 2026-12-10 for the 2S
    # g1) also meets the same key (4S li_ion, continuous A within the band), so the pack has two comparables, widened
    # x0.75 / x1.25: 57.50 x 0.75 to 143.75 x 1.25. g1_vtail (40 A) now gets the 100 A board alone (the key is
    # "at least the need"); g2 (180 A) -> none. 6S board price added (bf39f1bd): the 6S 70 A board is a price
    # comparable for a 4S pack too (PACK_SERIES_BAND), so 30 A gets three boards, enough to go unwidened (57.50 to
    # 143.75), and 40 A two, widened from 58.65 and 143.75 (its low end falls: the estimate's range honestly widens)
    four = rules.comparable_price(comparables.pack_assembly_matches("li_ion", 4, 30.0, prices))
    assert four is not None
    assert sorted(r.continuous_a for r in four.sources) == [30.0, 70.0, 100.0]  # type: ignore[attr-defined]
    assert four.low_usd == pytest.approx(57.50)
    assert four.high_usd == pytest.approx(143.75)
    forty = comparables.pack_assembly_matches("li_ion", 4, 40.0, prices)
    assert sorted(r.continuous_a for r, _ in forty) == [70.0, 100.0]
    forty_price = rules.comparable_price(forty)
    assert forty_price is not None
    assert (forty_price.low_usd, forty_price.high_usd) == pytest.approx((58.65 * 0.75, 143.75 * 1.25))
    assert comparables.pack_assembly_matches("li_ion", 12, 180.0, prices) == ()
    assert len(comparables.pack_assembly_matches("li_ion", 12, 15.0, prices)) == 2
    assert comparables.pack_assembly_matches("lipo", 49, 1.0, prices) == ()


def test_priced_is_frozen() -> None:
    priced = Priced(low_usd=1.0, high_usd=2.0, basis="exact", sources=(), flags=())
    with pytest.raises(AttributeError):
        priced.low_usd = 3.0  # type: ignore[misc]

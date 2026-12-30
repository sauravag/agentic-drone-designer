"""Bus-fed loads never see a pack voltage outside their input rating (final review I1, ruling F-1, amends T5-5).

A datalink, companion computer or payload whose sourced input range covers the feed (charged to end-of-reserve
voltage) is fed straight from the node; one whose range excludes it, or whose range is unknown, takes a
builder-supplied regulated rail at a voltage inside its range, with a named mass estimate booked through the run set.
"""

from typing import Final, Optional

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.avionics_set import AvionicsSet
from src.schemas.components import Payload, TelemetryLink
from src.schemas.payload_catalog import PAYLOADS
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical import run_set, supply_rails
from src.tools.electrical.avionics_set import select_avionics
from src.tools.electrical.supply_rails import SupplyRange
from src.tools.sizing.mission_solver import size_aircraft
from tests.reference_designs import G1_ELECTRIC_FW
from tests.reference_designs import CASES

BUS_FED: Final[frozenset[str]] = frozenset({"telemetry", "companion_computer", "payload"})
SOURCED: Final[dict[str, tuple[float, float]]] = {
    "DTC BluSDR-6": (6.0, 18.0), "DTC BluSDR-30": (8.0, 17.0), "DTC BluSDR-90-UL": (10.0, 32.0),
    "DTC BluSDR-90-R": (10.0, 32.0), "DTC BluSDR-200": (12.0, 32.0),
}
PAYLOAD_W: Final[float] = 10.0


def _link(name: str) -> TelemetryLink:
    return next(t for t in catalog_rows("telemetry_links") if t.name == name)


def _pass0_set(link: str) -> AvionicsSet:
    """A set on the pass-0 bus (6S Li-ion, 25.2 V charged and loaded) with `link` as the datalink."""
    base = select_avionics(G1_ELECTRIC_FW, DEFAULT_ASSUMPTIONS, 25.2, 40.0)
    return base.model_copy(update={"telemetry": _link(link)})


def _loads(avionics: AvionicsSet, match=None, payload: SupplyRange = SupplyRange()) -> tuple[run_set.Load, ...]:
    inputs = run_set.RunInputs(match, avionics, PAYLOAD_W, False, (), (), payload)
    return run_set.run_loads(inputs, strict=False)[1]


def _feeds_to(loads: tuple[run_set.Load, ...], part: str) -> list[run_set.Load]:
    return [ld for ld in loads if ld.kind == "feed" and ld.to_part == part]


# ------------------------------------------------------------------------------------------------ catalogue ---
def test_link_input_ranges_are_sourced_or_none() -> None:
    for link in catalog_rows("telemetry_links"):
        assert (link.supply_min_v, link.supply_max_v) == SOURCED.get(link.name, (None, None)), link.name


def test_payloads_and_companion_have_no_unsourced_range() -> None:
    assert all(p.supply_min_v is None and p.supply_max_v is None for p in PAYLOADS)
    avionics = select_avionics(G1_ELECTRIC_FW.model_copy(update={"companion_computer": True}), DEFAULT_ASSUMPTIONS,
                               25.2, 40.0)
    assert avionics.companion_computer is not None and avionics.companion_computer.supply_max_v is None


def test_an_inverted_range_is_refused() -> None:
    raw = {**_link("DTC BluSDR-6").model_dump(), "supply_min_v": 20.0, "supply_max_v": 10.0}
    with pytest.raises(ValueError, match="supply_min_v"):
        TelemetryLink.model_validate(raw)


def test_records_saved_before_the_ranges_load() -> None:
    raw = _link("DTC BluSDR-6").model_dump(exclude={"supply_min_v", "supply_max_v"})
    assert TelemetryLink.model_validate(raw).supply_max_v is None
    payload = PAYLOADS[0].model_dump(exclude={"supply_min_v", "supply_max_v"})
    assert Payload.model_validate(payload).supply_min_v is None


# ---------------------------------------------------------------------------------------------- rail choice ---
def test_rail_voltage_sits_inside_the_range() -> None:
    assert supply_rails.rail_voltage(SupplyRange(6.0, 18.0)) == 12.0
    assert supply_rails.rail_voltage(SupplyRange(12.0, 32.0)) == 24.0
    assert supply_rails.rail_voltage(SupplyRange(13.0, 15.0)) == 14.0  # no standard rail fits: the middle
    assert supply_rails.rail_voltage(SupplyRange()) == supply_rails.UNKNOWN_RANGE_RAIL_V
    assert SupplyRange(10.0, 32.0).accepts(18.0, 25.2) and not SupplyRange(6.0, 18.0).accepts(18.0, 25.2)
    assert not SupplyRange().accepts(5.0, 5.0)


# ------------------------------------------------------------------------------------------ connection table ---
def test_an_in_range_link_on_a_matching_pack_stays_direct() -> None:
    feeds = _feeds_to(_loads(_pass0_set("DTC BluSDR-90-UL")), "telemetry")  # 10-32 V on 25.2 V
    assert [ld.from_part for ld in feeds] == [run_set.POWER_MODULE] and feeds[0].voltage_v == pytest.approx(25.2)


@pytest.mark.parametrize(("link", "rail_v"), [("DTC BluSDR-6", 12.0), ("DTC BluSDR-30", 12.0)])
def test_an_out_of_range_link_goes_through_a_rail(link: str, rail_v: float) -> None:
    loads = _loads(_pass0_set(link))
    (feed,) = _feeds_to(loads, "telemetry")
    assert feed.from_part == "telemetry_regulator" and feed.voltage_v == rail_v
    (rail_in,) = _feeds_to(loads, "telemetry_regulator")
    assert rail_in.voltage_v == pytest.approx(25.2) and rail_in.device_kg > 0.0
    assert "builder-supplied" in rail_in.note and "price not found" in rail_in.note


def test_an_unknown_range_goes_through_a_labelled_rail() -> None:
    loads = _loads(_pass0_set("Doodle Labs Mini Mesh Rider"))
    (feed,) = _feeds_to(loads, "telemetry")
    assert feed.from_part == "telemetry_regulator" and "range not found" in feed.note
    (payload,) = _feeds_to(loads, "payload")
    assert payload.from_part == "payload_regulator"
    direct = _loads(_pass0_set("DTC BluSDR-90-UL"), payload=SupplyRange(10.0, 30.0))
    assert _feeds_to(direct, "payload")[0].from_part == run_set.POWER_MODULE


@pytest.fixture(scope="module")
def g2():
    sizing = size_aircraft(CASES["g2"])
    assert sizing.avionics_set is not None and sizing.propulsion_match is not None
    return sizing


def test_g2_twelve_s_pack_feeds_no_radio_or_payload_directly(g2) -> None:
    pack = run_set.bus(g2.propulsion_match)
    assert pack.charged_v > 50.0  # 12S Li-ion
    loads = _loads(g2.avionics_set, g2.propulsion_match)
    for load in (ld for ld in loads if ld.kind == "feed" and ld.to_part in BUS_FED):
        assert load.from_part.endswith("_regulator"), load
        assert load.voltage_v < pack.charged_v


@pytest.mark.parametrize(("link", "rail_v"), [("DTC BluSDR-6", 12.0), ("DTC BluSDR-200", 24.0)])
def test_blusdr_on_twelve_s_goes_through_a_rail(g2, link: str, rail_v: float) -> None:
    avionics = g2.avionics_set.model_copy(update={"telemetry": _link(link)})
    loads = _loads(avionics, g2.propulsion_match)
    (feed,) = _feeds_to(loads, "telemetry")
    low, high = SOURCED[link]
    assert feed.from_part == "telemetry_regulator" and low <= feed.voltage_v == rail_v <= high


def test_no_feed_exceeds_a_known_rating_on_any_reference() -> None:
    for case in ("g1", "g2", "g3", "g1_epp_hand"):
        sizing = size_aircraft(CASES[case])
        ranges: dict[str, Optional[float]] = {"telemetry": sizing.avionics_set.telemetry.supply_max_v}
        for load in _loads(sizing.avionics_set, sizing.propulsion_match):
            limit = ranges.get(load.to_part)
            if load.kind == "feed" and limit is not None:
                assert load.voltage_v <= limit, (case, load)


# -------------------------------------------------------------------------------------------- mass booking ---
def test_rail_mass_is_booked_in_the_routed_and_estimated_wiring(g2) -> None:
    inputs = run_set.RunInputs(g2.propulsion_match, g2.avionics_set, PAYLOAD_W, False, (), ())
    _, loads = run_set.run_loads(inputs, strict=False)
    regulators = [ld for ld in loads if ld.to_part.endswith("_regulator")]
    assert regulators and all(ld.device_kg == supply_rails.regulator_mass_kg(ld.current_a * ld.basis_v)
                              for ld in regulators)
    sized = run_set.size_run(regulators[0], ((0.0, 0.0, 0.0), (0.1, 0.0, 0.0)), strict=False)
    assert sized.mass_kg > regulators[0].device_kg and supply_rails.MASS_NOTE in sized.note
    assert g2.estimated_wiring_kg is not None
    assert g2.estimated_wiring_kg > sum(ld.device_kg for ld in regulators)


# ------------------------------------------------------------------------- report / UI (final re-review minor) ---
def test_sizing_records_its_regulators_and_their_estimate(g2) -> None:
    assert g2.estimated_regulator_kg is not None and g2.estimated_regulator_kg > 0.0
    assert g2.estimated_regulator_kg < g2.estimated_wiring_kg  # included in the wiring estimate
    assert len(g2.regulated_rails) == 2  # the datalink and the payload (no sourced range)
    assert all("builder-supplied" in line and "price not found" in line and "g (estimate, in the wiring mass)" in line
               for line in g2.regulated_rails)
    assert any(line.startswith("telemetry") for line in g2.regulated_rails)


def test_wiring_totals_say_they_include_the_regulators(g2) -> None:
    from src.schemas.state import CADArtifacts
    from src.ui import electrical_presenters
    cad = CADArtifacts(oml_vsp3_path="o.vsp3", oml_step_path="o.step", assembly_step_path="a.step", x_cg_m=0.3,
                       static_margin=0.11, collision_count=0, as_built_mass_kg=4.0, ixx_kgm2=1.0, iyy_kgm2=1.0,
                       izz_kgm2=1.0, ixz_kgm2=0.0, routed_wiring_kg=1.0, routed_regulator_kg=0.039)
    rows = dict(electrical_presenters.wiring_rows(g2, cad))
    grams = g2.estimated_regulator_kg * 1000.0
    assert f"incl. {grams:.0f} g regulator estimate" in rows["Wiring (sizing estimate)"]
    assert "incl. 39 g regulator estimate" in rows["Wiring (routed)"]
    legacy = dict(electrical_presenters.wiring_rows(g2.model_copy(update={"estimated_regulator_kg": None}),
                                                    cad.model_copy(update={"routed_regulator_kg": None})))
    assert "regulator" not in legacy["Wiring (sizing estimate)"] + legacy["Wiring (routed)"]


def test_report_notes_list_the_builder_supplied_regulators(g2) -> None:
    from src.ui import electrical_presenters
    from tests.matched_design import matched_g1
    _, bom = matched_g1()
    lines = electrical_presenters.avionics_note_lines(bom, g2.regulated_rails, power_module_gap=None)
    assert all(rail in lines for rail in g2.regulated_rails)
    # no rails passed: none listed
    assert electrical_presenters.avionics_note_lines(bom, power_module_gap=None) == list(bom.avionics_notes)

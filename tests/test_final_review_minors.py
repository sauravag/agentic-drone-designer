"""Final whole-branch review minors M1-M6 and M8-M11 (ledger: "All 11 Minors fixed"; M7 is tests/test_sitl_rc_loss.py)."""

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import Final

import pytest

from src.schemas.components import SelectedBOM
from src.schemas.state import SizingOutput
from src.tools.electrical import ampacity, avionics_set, run_set, wiring_estimate
from src.tools.electrical.avionics_set import HV_BUS_NOTE, OVER_CURRENT_NOTE
from src.tools.flight_control import avionics_params as ap
from src.ui import electrical_presenters, presenters
from tests.matched_design import matched_g1

SITL_VALIDATOR: Final[Path] = Path(__file__).parents[1] / "src" / "tools" / "flight_control" / "sitl_validator.py"
MAX_FUNCTION_LINES: Final[int] = 49
PAYLOAD_W: Final[float] = 10.0


@pytest.fixture(scope="module")
def g1() -> tuple[SizingOutput, SelectedBOM]:
    return matched_g1()


def test_m1_a_legacy_parameter_file_discloses_the_failsafe_it_writes() -> None:
    assert ap.avionics_params(None)["THR_FAILSAFE"] == 2
    assert ap.avionics_comments(None) == ap.RC_LOSS_DISCLOSURE


def test_m3_dead_code_and_duplicates_are_gone() -> None:
    assert not hasattr(ampacity, "gauge_for")
    assert not hasattr(wiring_estimate, "AWG_TABLE") and not hasattr(wiring_estimate, "CONSTANT_SECTION")
    from src.schemas import avionics_catalog
    from src.tools.electrical import links
    assert "RC_PROTOCOLS_BIT_CRSF: Final" not in Path(links.__file__).read_text()
    assert links.FC_RC_PROTOCOL_BITS[avionics_catalog.CUBE_ORANGE_PLUS] == {avionics_catalog.RC_PROTOCOLS_BIT_CRSF}


def test_m4_the_gauge_table_has_24_awg() -> None:
    row = ampacity.GAUGE_BY_AWG[24]
    assert (row.area_mm2, row.ampacity_a) == (0.205, 3.5)  # PowerStream: 0.205 mm2, 3.5 A chassis wiring
    assert ampacity.HV_MIN_AWG in ampacity.GAUGE_BY_AWG  # the HV floor names a gauge that can be chosen


def test_m5_module_and_battery_lead_share_one_current_basis(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, _ = g1
    aset, match = sizing.avionics_set, sizing.propulsion_match
    assert aset is not None and match is not None
    hotel: float = aset.power_w + PAYLOAD_W
    _, loads = run_set.run_loads(run_set.RunInputs(match, aset, PAYLOAD_W, False, (), ()), strict=False)
    lead = next(ld for ld in loads if ld.from_part == run_set.BATTERY)
    _, module_a = avionics_set.matched_bus(match, hotel)
    assert lead.current_a == pytest.approx(module_a)
    # a short burst (within the ESC window) is transient for both: neither the module nor the lead is rated on it
    burst = match.operating_points[0].model_copy(update={"flight_point": "Burst", "duration_s": 1.0,
                                                         "electrical_power_w": 1e5})
    bursty = match.model_copy(update={"operating_points": (*match.operating_points, burst)})
    assert avionics_set.matched_bus(bursty, hotel)[1] == pytest.approx(module_a)
    assert avionics_set.matched_bus(bursty, hotel, include_peak=True)[1] > module_a
    _, bursty_loads = run_set.run_loads(run_set.RunInputs(bursty, aset, PAYLOAD_W, False, (), ()), strict=False)
    assert next(ld for ld in bursty_loads if ld.from_part == run_set.BATTERY).current_a == pytest.approx(module_a)


def test_m5_the_generator_share_uses_the_typical_draw(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, _ = g1
    aset, match = sizing.avionics_set, sizing.propulsion_match
    inputs = run_set.RunInputs(match, aset, PAYLOAD_W, True, (), ())
    expected = avionics_set.generator_share_w(match, aset.energy_power_w + PAYLOAD_W)
    assert run_set._generator_w(inputs) == pytest.approx(expected)


def test_m6_generate_and_verify_fcs_is_under_the_function_limit() -> None:
    tree = ast.parse(SITL_VALIDATOR.read_text())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "generate_and_verify_fcs")
    assert fn.end_lineno - fn.lineno + 1 <= MAX_FUNCTION_LINES


@pytest.mark.parametrize("note, gap", [(HV_BUS_NOTE.format(voltage=210.0), "hv_bus"),
                                       (OVER_CURRENT_NOTE.format(current=250.0), "over_current")])
def test_m8_builder_sensing_scaling_warning_reaches_the_report(g1: tuple[SizingOutput, SelectedBOM],
                                                               note: str, gap: str) -> None:
    bom = g1[1].model_copy(update={"avionics_notes": (note,)})
    lines = electrical_presenters.avionics_note_lines(bom, power_module_gap=gap)
    assert electrical_presenters.SCALING_LINE in lines
    assert "BATT_VOLT_MULT" in electrical_presenters.SCALING_LINE
    no_gap_lines = electrical_presenters.avionics_note_lines(g1[1], power_module_gap=None)
    assert electrical_presenters.SCALING_LINE not in no_gap_lines


def test_m9_a_record_without_named_avionics_shows_the_allowance(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    bom = g1[1]
    legacy = bom.model_copy(update={"gps": None, "airspeed_sensor": None, "power_module": None,
                                    "rc_receiver": None, "telemetry_link": None, "avionics_notes": ()})
    row = next(r for r in presenters.bom_rows(legacy) if r["Part"] == "Flight controller")
    assert row["Power (W)"] == presenters.LEGACY_ALLOWANCE_TEXT
    current = next(r for r in presenters.bom_rows(bom) if r["Part"] == "Flight controller")
    assert "estimate" in current["Power (W)"]


def test_m10_the_hv_dc_dc_says_its_mass_is_not_booked() -> None:
    assert "mass is not booked" in run_set.DC_DC_NOTE


def test_m11_partial_bom_is_a_readable_design_error() -> None:
    pytest.importorskip("build123d")
    from src.pipeline import DESIGN_ERRORS
    from src.tools.electrical.placement import IncompleteAvionicsError
    assert IncompleteAvionicsError in DESIGN_ERRORS


def test_m11_a_routing_failure_rules_out_only_that_station(g1: tuple[SizingOutput, SelectedBOM],
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("build123d")
    from src.tools.aero_cad import build

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise ampacity.WiringError("A 900 A wire run exceeds every gauge")

    monkeypatch.setattr(build, "pack_layout", refuse)
    clear_of_breaks = SimpleNamespace(wing=SimpleNamespace(x_le_root_m=0.45, root_chord_m=0.2), fuselage_length_m=1.0)
    monkeypatch.setattr(build, "layout_from_sizing", lambda *a, **k: clear_of_breaks)
    monkeypatch.setattr(build, "with_bom_propeller", lambda layout, _bom: layout)  # a stand-in layout has no propeller
    search = build._Search(*g1, analyse=lambda layout: build.OmlAnalysis(None, Path("x"), Path("y")))
    assert search.evaluate(0.45) is None
    assert "wiring (A 900 A wire run" in build._infeasibility(search)


def test_panel_crush_finds_the_peak_just_outboard_of_a_member_step() -> None:
    # Found by the final-review re-baseline: the worst crush station sits just outboard of a spar step (the OD drops),
    # which uniform sampling can miss; the check also samples each member break.
    from src.schemas.fabrication import DEFAULT_FABRICATION
    from src.tools.fabrication.foam_checks import PanelLoad, panel_crush_check
    step: float = 0.1234567  # between two uniform samples of a 0-1 m panel
    panel = PanelLoad("p", "y", (0.0, 1.0), lambda s: 100.0 * (1.0 - s), lambda s: 0.0,
                      lambda s: 0.02 if s <= step else 0.01, member_breaks=(step,))
    peak = DEFAULT_FABRICATION.safety_factor * 100.0 * (1.0 - step) / 0.01
    assert panel_crush_check(panel, DEFAULT_FABRICATION).value_pa == pytest.approx(peak, rel=1e-5)

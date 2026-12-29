"""The named avionics in the parts list and the design report (plan Task 7): every part with its reference price, the
notes the earlier tasks attach, the link range against the radius and the radio horizon, the power budget, the wiring
estimate against the routed mass, the pod as built against the pod sized, the connection table and the RC-loss
script."""

from pathlib import Path
from typing import Final

import pytest

from src.tools.sizing.pod_record import pod_size_text, record_of, sized_pod
from src.tools.sizing.pod_shape import PodShape

from src.agent import report
from src.ui.cost_presenters import NOT_PRICED_TEXT
from src.schemas.avionics_set import ESTIMATE_LABEL, POWER_ESTIMATE_W
from src.schemas.components import SelectedBOM
from src.schemas.state import CADArtifacts, FCSArtifacts, SizingOutput
from src.tools.electrical.avionics_set import HV_BUS_NOTE, OVER_CURRENT_NOTE
from src.tools.electrical.links import LINK_RANGE_MARGIN, RC_LOCAL_RANGE_KM, radio_horizon_km
from src.ui import electrical_presenters, presenters
from tests.matched_design import matched_g1
from tests.reference_designs import G1_ELECTRIC_FW

AVIONICS_LABELS: Final[dict[str, str]] = {"GPS": "gps", "Airspeed sensor": "airspeed_sensor",
                                          "Power module": "power_module", "RC receiver": "rc_receiver",
                                          "Datalink (air unit)": "telemetry_link"}
ESTIMATE_ROLES: Final[dict[str, str]] = {"GPS": "gps", "Airspeed sensor": "airspeed", "Power module": "power_module",
                                         "RC receiver": "receiver"}


@pytest.fixture(scope="module")
def g1() -> tuple[SizingOutput, SelectedBOM]:
    return matched_g1()


def _cad(**update: object) -> CADArtifacts:
    base = dict(oml_vsp3_path="oml.vsp3", oml_step_path="oml.step", assembly_step_path="assembly.step", x_cg_m=0.3,
                static_margin=0.11, collision_count=0, as_built_mass_kg=4.0, ixx_kgm2=1.0, iyy_kgm2=1.0,
                izz_kgm2=1.0, ixz_kgm2=0.0)
    return CADArtifacts(**{**base, **update})


def _report(tmp_path: Path, design: tuple[SizingOutput, SelectedBOM], cad: CADArtifacts | None = None,
            fcs: FCSArtifacts | None = None) -> str:
    sizing, bom = design
    inputs = report.ReportInputs(run_id="r", out_dir=tmp_path, requirements=G1_ELECTRIC_FW, sizing=sizing, bom=bom,
                                 aero=None, cad=cad, fcs=fcs, converged=True, iterations=1)
    return report.render(inputs, report.fallback_narrative(inputs, "no LLM"))


def _section(text: str, heading: str) -> str:
    return text.split(f"## {heading}", 1)[1].split("\n## ", 1)[0]


# ------------------------------------------------------------------------------------------------ parts list ---
def test_bom_shows_named_avionics_with_prices(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    _, bom = g1
    rows = {r["Part"]: r for r in presenters.bom_rows(bom)}
    for label, field in AVIONICS_LABELS.items():
        part = getattr(bom, field)
        assert part is not None, field
        row = rows[label]
        assert row["Item"] == part.name and row["Qty"] == 1
        assert row["Mass (kg)"] == pytest.approx(round(part.mass_kg, 3))
        assert row["Cost (USD)"] == NOT_PRICED_TEXT  # no estimate passed: the saved-design text
        assert isinstance(row["Power (W)"], str)  # one column type (Arrow)
        if part.power_w is None and label in ESTIMATE_ROLES:  # each row its own role's estimate (Task 3 M4)
            assert row["Power (W)"] == f"{POWER_ESTIMATE_W[ESTIMATE_ROLES[label]]:g} ({ESTIMATE_LABEL})"
    assert rows["Total"]["Mass (kg)"] == pytest.approx(round(bom.total_hardware_mass_kg, 3))


def test_bom_without_an_airspeed_sensor_has_no_sensor_row(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    bare = g1[1].model_copy(update={"airspeed_sensor": None})
    assert "Airspeed sensor" not in {r["Part"] for r in presenters.bom_rows(bare)}


def test_legacy_bom_without_named_avionics_still_lists() -> None:
    _, bom = matched_g1()
    legacy = bom.model_copy(update={f: None for f in AVIONICS_LABELS.values()} | {"avionics_notes": ()})
    parts = {r["Part"] for r in presenters.bom_rows(legacy)}
    assert not parts & set(AVIONICS_LABELS)
    assert electrical_presenters.avionics_note_lines(legacy, power_module_gap=None) == []


def test_note_lines_carry_every_selection_note(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    _, bom = g1
    lines = electrical_presenters.avionics_note_lines(bom, power_module_gap=None)
    assert all(note in lines for note in bom.avionics_notes)


def test_hv_bus_note_adds_the_dc_dc_and_usb_link_notes(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    _, bom = g1
    assert bom.telemetry_link is not None
    hv = bom.model_copy(update={"avionics_notes": (HV_BUS_NOTE.format(voltage=210.0),),
                                "telemetry_link": bom.telemetry_link.model_copy(update={"has_serial_port": False})})
    text = " ".join(electrical_presenters.avionics_note_lines(hv, power_module_gap="hv_bus"))
    assert "DC-DC" in text and electrical_presenters.dc_dc_line(None) in text  # review M5: price from the estimate
    assert "USB/RNDIS" in text


# ---------------------------------------------------------------------------------------------------- report ---
def test_report_has_avionics_and_link_budget(tmp_path: Path, g1: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, bom = g1
    aset = sizing.avionics_set
    assert aset is not None
    section = _section(_report(tmp_path, g1), electrical_presenters.SECTION_ELECTRICAL)
    req = G1_ELECTRIC_FW
    horizon = radio_horizon_km(req.ground_antenna_height_m, req.service_ceiling_m - req.takeoff_altitude_m)
    assert aset.telemetry.name in section and f"{aset.telemetry.rated_range_km:g} km" in section
    assert f"{LINK_RANGE_MARGIN * req.combat_radius_km:g} km" in section  # the range the radius needs
    assert f"{horizon:.1f} km" in section
    assert aset.receiver.name in section and f"{RC_LOCAL_RANGE_KM:g} km" in section
    for line in aset.power_lines():  # power budget: every part, its maximum draw
        assert line.name in section
    assert f"{aset.power_w:.1f} W" in section and f"{sizing.avionics_power_w:.1f} W" in section
    assert sizing.estimated_wiring_kg is not None and f"{sizing.estimated_wiring_kg:.3f} kg" in section
    assert "connections.csv" in section  # named even when not written (host run, ruling T5-2)
    for note in bom.avionics_notes:
        assert report.inline(note) in section


def test_report_sets_routed_wiring_and_pod_against_sizing(tmp_path: Path,
                                                          g1: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, _ = g1
    assert sizing.estimated_wiring_kg is not None
    # Task 17a (plan Task 15's words): the pods are given with their shape; the CAD's packed pod is 20 mm wider
    sized = sized_pod(sizing)
    packed = PodShape(sized.width_m + 0.02, sized.height_m, min(sized.corner_radius_m, 0.5 * sized.height_m),
                      sized.length_m, sized.nose_length_m)
    cad = _cad(connections_path=str(tmp_path / "electrical" / "connections.csv"), routed_wiring_kg=0.15,
               pod=record_of(packed))
    section = _section(_report(tmp_path, g1, cad), electrical_presenters.SECTION_ELECTRICAL)
    assert "0.150 kg" in section and f"{0.15 / sizing.estimated_wiring_kg:.2f}" in section
    assert "electrical/connections.csv (from, to" in section
    assert f"| Pod, sized | {pod_size_text(sized)} |" in section
    assert f"| Pod, as built | {pod_size_text(packed)} (+20 mm width, +0 mm height, +0 mm length)" in section


def test_report_references_the_rc_loss_script(tmp_path: Path, g1: tuple[SizingOutput, SelectedBOM]) -> None:
    fcs = FCSArtifacts(param_path="ardupilot.param", sitl_report_path="sitl_report.json", passed=True,
                       roll_overshoot=0.05, pitch_overshoot=0.05, roll_settling_s=1.0, pitch_settling_s=1.0,
                       max_transition_altitude_loss_m=0.0, rc_loss_script_path="scripts/rc_loss_rtl.lua")
    section = _section(_report(tmp_path, g1, fcs=fcs), electrical_presenters.SECTION_ELECTRICAL)
    assert "rc_loss_rtl.lua" in section


def test_report_without_named_avionics_has_no_electrical_section(tmp_path: Path,
                                                                 g1: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, bom = g1
    legacy = (sizing.model_copy(update={"avionics_set": None, "estimated_wiring_kg": None}), bom)
    assert f"## {electrical_presenters.SECTION_ELECTRICAL}" not in _report(tmp_path, legacy)


# ------------------------------------------------------------------------------- fix round 1 (review I1, M6) ---
def test_over_current_note_adds_the_builder_current_sensor_line(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    """Ruling T5-12: no catalogue module carries the battery current, so a builder-supplied sensor takes the lead."""
    _, bom = g1
    over = bom.model_copy(update={"avionics_notes": (OVER_CURRENT_NOTE.format(current=250.0),)})
    lines = electrical_presenters.avionics_note_lines(over, power_module_gap="over_current")
    assert lines[0] == OVER_CURRENT_NOTE.format(current=250.0)
    assert electrical_presenters.current_sensor_line(None) in lines
    no_gap_lines = electrical_presenters.avionics_note_lines(bom, power_module_gap=None)
    assert electrical_presenters.current_sensor_line(None) not in no_gap_lines


def test_inferred_range_link_is_flagged_in_the_link_budget_and_report(tmp_path: Path,
                                                                      g1: tuple[SizingOutput, SelectedBOM]) -> None:
    """User decision: a Boost pair's inferred range is flagged wherever the link is chosen."""
    sizing, bom = g1
    aset = sizing.avionics_set
    assert aset is not None
    link = aset.telemetry.model_copy(update={"range_inferred": True, "range_note": "Boost spec-table figure"})
    inferred = sizing.model_copy(update={"avionics_set": aset.model_copy(update={"telemetry": link})})
    rows = dict(electrical_presenters.link_budget_rows(G1_ELECTRIC_FW, inferred.avionics_set))
    assert rows["Rated range"] == f"{link.rated_range_km:g} km (inferred: see the notes)"
    section = _section(_report(tmp_path, (inferred, bom)), electrical_presenters.SECTION_ELECTRICAL)
    assert "(inferred: see the notes)" in section
    assert "(inferred" not in dict(electrical_presenters.link_budget_rows(G1_ELECTRIC_FW, aset))["Rated range"]


def test_pitot_allowance_note_appears_only_when_an_allowance_is_booked(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, _ = g1
    aset = sizing.avionics_set
    assert aset is not None and aset.airspeed is not None
    assert aset.airspeed_allowance_kg == 0.0 and not any("pitot" in n for n in aset.budget_notes)  # DLVR: complete
    booked = aset.model_copy(update={"airspeed_allowance_kg": 0.0092})
    assert any("pitot tube and tubing +9.2 g" in n for n in booked.budget_notes)


def test_power_budget_rows_carry_units_on_every_row(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, _ = g1
    assert sizing.avionics_set is not None
    rows = electrical_presenters.power_budget_rows(sizing.avionics_set, 5.0, sizing.avionics_power_w)
    assert all(r["Max (W)"].endswith(" W") and r["Energy (W)"].endswith(" W") for r in rows)


def test_range_needed_row_uses_the_radius_from_base_wording(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, _ = g1
    text = dict(electrical_presenters.link_budget_rows(G1_ELECTRIC_FW, sizing.avionics_set))["Range needed"]
    assert "radius from base" in text and "combat radius" not in text


def test_link_errors_use_the_radius_from_base_wording() -> None:
    from src.tools.electrical import links

    far = G1_ELECTRIC_FW.model_copy(update={"combat_radius_km": 400.0, "ground_antenna_height_m": 1.0})
    with pytest.raises(links.LinkError) as horizon:
        links._check_horizon(far)
    assert "radius from base" in str(horizon.value) and "combat radius" not in str(horizon.value)
    with pytest.raises(links.LinkError) as rated:
        links.select_telemetry(G1_ELECTRIC_FW, [], "cube_orange_plus")
    assert "combat radius" not in str(rated.value)


# --------------------------------------------------------------------------- structured power-module gap (G3) ---
def test_dc_dc_line_follows_the_structured_hv_bus_gap(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    bom = g1[1].model_copy(update={"avionics_notes": ()})
    lines = electrical_presenters.avionics_note_lines(bom, power_module_gap="hv_bus")
    assert electrical_presenters.dc_dc_line(None) in lines and electrical_presenters.SCALING_LINE in lines
    assert electrical_presenters.current_sensor_line(None) not in lines


def test_current_sensor_line_follows_the_over_current_gap(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    bom = g1[1].model_copy(update={"avionics_notes": ()})
    lines = electrical_presenters.avionics_note_lines(bom, power_module_gap="over_current")
    assert electrical_presenters.current_sensor_line(None) in lines and electrical_presenters.SCALING_LINE in lines
    assert electrical_presenters.dc_dc_line(None) not in lines


def test_note_text_alone_no_longer_adds_the_dc_dc_line(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    bom = g1[1].model_copy(update={"avionics_notes": (HV_BUS_NOTE.format(voltage=210.0),)})
    lines = electrical_presenters.avionics_note_lines(bom, power_module_gap=None)
    assert electrical_presenters.dc_dc_line(None) not in lines and electrical_presenters.SCALING_LINE not in lines


def test_power_module_gap_of_reads_the_sizing_record(g1: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing = g1[0]
    assert sizing.avionics_set is not None
    assert electrical_presenters.power_module_gap_of(sizing) is None
    hv_set = sizing.avionics_set.model_copy(update={"power_module_gap": "hv_bus"})
    assert electrical_presenters.power_module_gap_of(sizing.model_copy(update={"avionics_set": hv_set})) == "hv_bus"
    assert electrical_presenters.power_module_gap_of(sizing.model_copy(update={"avionics_set": None})) is None

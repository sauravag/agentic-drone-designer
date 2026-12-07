"""Pure helpers for the web form: form -> validated requirements, and results -> display tables.

Kept free of Streamlit so they are unit-testable; app.py only lays out widgets and calls these.
"""

import re
from collections import Counter
from pathlib import Path
from typing import Any, Final, Optional, Sequence

from pydantic import ValidationError

from src.schemas.assumptions import DesignAssumptions
from src.schemas.avionics_set import ESTIMATE_LABEL, POWER_ESTIMATE_W
from src.schemas.components import SelectedBOM
from src.schemas.cost import CostEstimate
from src.schemas.fabrication import UNCHECKED_KIT_LOAD_CASES_TEXT, FabricationSettings
from src.schemas.propulsion import OperatingPoint, PropulsionMatch
from src.schemas.electrical_files import ELECTRICAL_DOWNLOADS, ELECTRICAL_SUBDIR
from src.ui.cost_presenters import COST_COLUMN, cost_cell, cost_total_cell
from src.schemas.kit_files import KIT_DOWNLOADS, KIT_SUBDIR, SHEET_GLOB, SHEETS_DIR, stock_slug
from src.schemas.payload_catalog import (booked_mass_power, custom_envelope_name, payload_booking_note,
                                         payload_display_name)
from src.schemas.requirements import (ARK_JETSON_PAB, CUBE_ORANGE_PLUS, GROUND_ANTENNA_MAX_M, GROUND_ANTENNA_MIN_M,
                                      HAND_LAUNCH_DEFAULTS, HAND_LAUNCH_MTOW_CEILING_KG, LAYOUT_LABELS,
                                      MAX_HAND_LAUNCH_STALL_CAP_MS, OperationalRequirements)
from src.schemas.state import AeroStabilityOutput, CADArtifacts, FCSArtifacts, PlantCaseResult, SizingOutput
from src.tools.flight_control.runtime import MAX_OVERSHOOT, MAX_SETTLING_S, MAX_TRANSITION_ALT_LOSS_M
from src.tools.sizing.topology import EXPERIMENTAL_GROUP_NOTE, is_experimental_group
from src.units import WH_TO_J

FIELD_LABELS: Final[dict[str, str]] = {
    "mission_name": "Mission name",
    "group_constraint": "Size class (US DoD group)",
    "propulsion_type": "Propulsion",
    "airframe_topology": "Airframe",
    "airframe_layout": "Airframe layout",
    "payload_model": "Payload",
    "payload_mass_kg": "Payload mass (kg)",
    "payload_power_w": "Payload power (W)",
    "endurance_hours": "Endurance (h)",
    "combat_radius_km": "Range: radius from base (km)",
    "ground_antenna_height_m": "Ground antenna height (m)",
    "airspeed_sensor_fitted": "Airspeed sensor fitted",
    "cruise_speed_ms": "Cruise speed (m/s)",
    "service_ceiling_m": "Service ceiling (m)",
    "max_stall_speed_ms": "Max stall speed at take-off (m/s)",
    "design_wind_ms": "Design headwind (m/s)",
    "takeoff_altitude_m": "Take-off altitude (m)",
    "isa_temperature_offset_c": "Day temperature vs standard (°C)",
    "runway_available": "Runway available", "launch_method": "Launch",
    "wing_material": "Wing material",
    "hand_launch_max_mtow_kg": "Max take-off mass for a hand launch (kg)",
    "hand_launch_max_stall_speed_ms": "Max stall speed for a hand launch (m/s)",
    "flight_controller": "Flight controller",
    "companion_computer": "Jetson companion computer",
}
FLIGHT_CONTROLLER_NAMES: Final[dict[str, str]] = {
    CUBE_ORANGE_PLUS: "Cube Orange+", ARK_JETSON_PAB: "ARK Jetson PAB (Orin NX 16 GB)",
}
# The two avionics inputs; the form-fill test sets them before the other fields.
HARDWARE_KEYS: Final[tuple[str, ...]] = ("flight_controller", "companion_computer")
COMPANION_CUBE_KEY: Final[str] = "companion_computer_cube"  # editable box (Cube); writes "companion_computer"
ARK_BUILT_IN: Final[str] = "built into the ARK stack"
AUTO: Final[str] = "auto"
# Form sections -> (field, min, max, step, format). Bounds sit inside OperationalRequirements'
# constraints; tests/test_ui.py pins that, and that every preset fits.
NUMBER_FIELDS: Final[dict[str, tuple[tuple[str, float, float, float, str], ...]]] = {
    # Payload formats keep every catalogue value exact (0.5335 kg, 3.5 W): the box rounds what it holds.
    "Payload": (("payload_mass_kg", 0.01, 200.0, 0.1, "%.4f"), ("payload_power_w", 0.0, 5000.0, 5.0, "%.1f")),
    "Mission": (("endurance_hours", 0.2, 48.0, 0.5, "%.1f"), ("combat_radius_km", 1.5, 1000.0, 5.0, "%.0f"),
                ("cruise_speed_ms", 8.5, 120.0, 1.0, "%.1f"), ("design_wind_ms", 0.0, 40.0, 1.0, "%.1f"),
                ("ground_antenna_height_m", GROUND_ANTENNA_MIN_M, GROUND_ANTENNA_MAX_M, 0.5, "%.1f")),
    "Envelope": (("service_ceiling_m", 150.0, 10000.0, 100.0, "%.0f"), ("max_stall_speed_ms", 5.5, 45.0, 0.5, "%.1f"),
                 ("takeoff_altitude_m", 0.0, 5000.0, 100.0, "%.0f"),
                 ("isa_temperature_offset_c", -40.0, 40.0, 1.0, "%.0f")),
    # Hand-launch limits: the form always holds a number; one equal to the default is stored as "unedited" (None).
    "Hand launch": (("hand_launch_max_mtow_kg", 0.5, HAND_LAUNCH_MTOW_CEILING_KG, 0.1, "%.2f"),
                    ("hand_launch_max_stall_speed_ms", 4.0, MAX_HAND_LAUNCH_STALL_CAP_MS, 0.1, "%.2f")),
}
HAND_LIMIT_FORM_TOLERANCE: Final[float] = 0.005  # a typed 8.33 is the default 8.3333 (the box shows two decimals)
DOWNLOAD_SUFFIXES: Final[frozenset[str]] = frozenset({".json", ".step", ".vsp3", ".param", ".md", ".pdf", ".xml", ".lua"})
SHEET_STEM_NUMBER: Final[re.Pattern[str]] = re.compile(r"-\d+$")
SECONDS_PER_MINUTE: Final[float] = 60.0
WORST_PLANT_LABEL: Final[str] = ", worst plant"  # suffix for step rows that hold the worst over the plants
# BOM row label -> the avionics role whose named estimate (ruling R3) a part without a published draw counts at.
AVIONICS_ROLES: Final[dict[str, str]] = {"Flight controller": "flight_controller", "GPS": "gps",
                                         "Airspeed sensor": "airspeed", "Power module": "power_module",
                                         "RC receiver": "receiver", "Datalink (air unit)": "telemetry"}
# BOM row label -> SelectedBOM field of the named avionics (rows follow the flight controller and companion).
NAMED_AVIONICS_FIELDS: Final[tuple[tuple[str, str], ...]] = (
    ("GPS", "gps"), ("Airspeed sensor", "airspeed_sensor"), ("Power module", "power_module"),
    ("RC receiver", "rc_receiver"), ("Datalink (air unit)", "telemetry_link"))
NO_POWER_FIGURE: Final[str] = "not published"  # a part without a draw and without a named estimate


def estimate_power_text(role: str) -> str:
    """The power column for a part without a published draw: its role's estimate, labelled (none named: says so)."""
    return f"{POWER_ESTIMATE_W[role]:g} ({ESTIMATE_LABEL})" if role in POWER_ESTIMATE_W else NO_POWER_FIGURE


FC_POWER_ESTIMATE_TEXT: Final[str] = estimate_power_text("flight_controller")
PAYLOAD_CAPTION: Final[str] = ("Masses and powers are datasheet values (typical power). NextVision masses are "
                                "probably the bare camera, so add your mount if it's separate.")


def parse_form(values: dict[str, Any]) -> tuple[Optional[OperationalRequirements], list[str]]:
    """Validate raw widget values against the requirements schema; errors use form labels."""
    cleaned: dict[str, Any] = dict(values)
    if cleaned.get("group_constraint") == AUTO:
        cleaned["group_constraint"] = None
    for name, default in HAND_LAUNCH_DEFAULTS.items():  # unedited limits stay None, so other designs are unchanged
        value = cleaned.get(name)
        if value is not None and abs(value - default) < HAND_LIMIT_FORM_TOLERANCE:
            cleaned[name] = None
    try:
        return OperationalRequirements(**cleaned), []
    except ValidationError as exc:
        errors = [
            f"{FIELD_LABELS.get(str(err['loc'][0]), str(err['loc'][0])) if err['loc'] else 'Form'}: {err['msg']}"
            for err in exc.errors()
        ]
        return None, errors


def form_defaults(req: OperationalRequirements) -> dict[str, Any]:
    """Widget values for a preset (None group -> 'auto')."""
    values: dict[str, Any] = req.model_dump()
    values["group_constraint"] = AUTO if req.group_constraint is None else req.group_constraint
    for name, default in HAND_LAUNCH_DEFAULTS.items():  # the form's boxes always hold a number
        if values[name] is None:
            values[name] = default
    return values


def form_widget_values(req: OperationalRequirements) -> dict[str, Any]:
    """Every widget value an example sets: the form fields plus the Cube-mode Jetson box."""
    return {**form_defaults(req), COMPANION_CUBE_KEY: req.companion_computer}


def avionics_values(req: OperationalRequirements) -> dict[str, str]:
    """Display values for the two avionics requirement rows (names, and whether a Jetson is fitted)."""
    is_ark: bool = req.flight_controller == ARK_JETSON_PAB
    return {"flight_controller": FLIGHT_CONTROLLER_NAMES[req.flight_controller],
            "companion_computer": ARK_BUILT_IN if is_ark else ("yes" if req.companion_computer else "no")}


def payload_display(req: OperationalRequirements) -> str:
    """The payload's name (Custom or a catalogue model); an edited model carries the booking note."""
    note = payload_booking_note(req.payload_model, req.payload_mass_kg, req.payload_power_w)
    name = payload_display_name(req.payload_model)
    return name if note is None else f"{name} ({note})"


def booked_payload_power_w(req: OperationalRequirements) -> float:
    """The payload power sizing booked (datasheet for a named model, stated for Custom)."""
    return booked_mass_power(req.payload_model, req.payload_mass_kg, req.payload_power_w)[1]


def payload_summary(req: OperationalRequirements) -> str:
    """One line for the results headline, e.g. 'SIYI ZT30 (0.854 kg, 9 W)': the booked mass and power."""
    mass, power = booked_mass_power(req.payload_model, req.payload_mass_kg, req.payload_power_w)
    return f"{payload_display(req)} ({mass:g} kg, {power:g} W)"


def avionics_summary(req: OperationalRequirements, assumptions: DesignAssumptions) -> str:
    """One line naming the fitted avionics stack, with the Jetson's power and mass when one is fitted."""
    a = assumptions
    if req.flight_controller == ARK_JETSON_PAB:
        return f"ARK Jetson PAB + Orin NX 16 GB ({a.jetson_power_w:g} W, {a.ark_pab_stack_mass_kg:g} kg)"
    if req.companion_computer:
        return f"Cube Orange+ · Jetson Orin NX companion ({a.jetson_power_w:g} W, {a.companion_computer_mass_kg:g} kg)"
    return "Cube Orange+ · no Jetson"


def experimental_banner(s: SizingOutput) -> Optional[str]:
    """The warning to show above a Group 3 result, else None."""
    return EXPERIMENTAL_GROUP_NOTE if is_experimental_group(s.dod_group) else None


def sizing_summary(s: SizingOutput) -> list[tuple[str, str]]:
    """Headline sizing results as (label, formatted value) pairs."""
    return [
        ("MTOW", f"{s.mtow_kg:.2f} kg"),
        ("Size class (US DoD group)", f"Group {s.dod_group}"),
        ("Airframe", s.airframe_topology.replace("_", " ")),
        ("Layout", LAYOUT_LABELS[s.airframe_layout]),
        ("Launch", s.launch_method),
        ("Propulsion", s.propulsion_type.replace("_", " ")),
        ("Airfoil", s.airfoil),
        ("Wingspan", f"{s.wingspan_m:.2f} m"),
        ("Wing area", f"{s.wing_area_m2:.3f} m²"),
        ("Aspect ratio", f"{s.aspect_ratio:.1f}"),
        ("Fuselage (L × D)", f"{s.fuselage_length_m:.2f} × {s.fuselage_diameter_m:.2f} m"),
        ("Cruise L/D", f"{s.assumed_ld_cruise:.1f}"),
        ("Stall speed (SL)", f"{s.v_stall_ms:.1f} m/s"),
        *([("Stall speed at take-off site", f"{s.v_stall_takeoff_ms:.1f} m/s")]
          if s.v_stall_takeoff_ms is not None else []),
        ("Loiter speed", f"{s.v_loiter_ms:.1f} m/s"),
        ("Empty mass", f"{s.empty_mass_kg:.2f} kg"),
        ("Battery mass", f"{s.battery_mass_kg:.2f} kg"),
        ("Fuel mass", f"{s.fuel_mass_kg:.2f} kg"),
        ("Cruise power", f"{s.cruise_power_w:.0f} W"),
        ("Peak hover power", f"{s.hover_power_w:.0f} W"),
    ]


def phase_rows(s: SizingOutput) -> list[dict[str, Any]]:
    """One row per mission phase (duration, power, energy, fuel)."""
    return [
        {"Phase": p.name, "Duration (min)": round(p.duration_s / SECONDS_PER_MINUTE, 1),
         "Propulsive power (W)": round(p.propulsive_power_w), "Total power (W)": round(p.total_power_w),
         "Energy (Wh)": round(p.energy_j / WH_TO_J, 1), "Fuel burned (kg)": round(p.fuel_burned_kg, 3)}
        for p in s.phases
    ]


def bom_rows(bom: SelectedBOM, cost: Optional[CostEstimate] = None) -> list[dict[str, Any]]:
    """One row per part (quantity-weighted), then the total hardware mass. The cost column comes from the run's cost
    estimate (`cost`); a design saved before cost estimates says so in every cell."""
    parts: list[tuple[str, str, Any, int]] = [
        ("Cruise motor", "cruise_motor", bom.cruise_motor, 1), ("Cruise propeller", "cruise_propeller",
                                                                bom.cruise_propeller, 1),
        ("Cruise ESC", "cruise_esc", bom.cruise_esc, 1),
        ("Battery", "battery", bom.battery, 1), ("Payload", "payload", _payload_line(bom), 1),
        ("Generator", "ice_generator", bom.ice_generator, 1),
        ("Lift motor", "vtol_motor", bom.vtol_motor, bom.vtol_motor_count),
        ("Lift propeller", "vtol_propeller", bom.vtol_propeller, bom.vtol_motor_count),
        ("Lift ESC", "vtol_esc", bom.vtol_esc, bom.vtol_motor_count),
    ]
    rows = [
        {"Part": label, "Item": _item_name(label, part), "Qty": qty, "Unit mass (kg)": round(part.mass_kg, 3),
         "Mass (kg)": round(qty * part.mass_kg, 3), "Power (W)": None, COST_COLUMN: cost_cell(cost, field)}
        for label, field, part, qty in parts if part is not None
    ]
    avionics: list[tuple[str, str, Any]] = [("Flight controller", "flight_controller", bom.flight_controller),
                                            ("Companion computer", "companion_computer", bom.companion_computer),
                                            *((label, name, getattr(bom, name)) for label, name
                                              in NAMED_AVIONICS_FIELDS)]
    legacy: bool = bom.gps is None  # sized before named avionics: the 10 W allowance carried their power (M9)
    rows += [_avionics_row(label, part, cost_cell(cost, field), legacy) for label, field, part in avionics
             if part is not None]
    rows.append({"Part": "Total", "Item": "", "Qty": None, "Unit mass (kg)": None,
                 "Mass (kg)": round(bom.total_hardware_mass_kg, 3), "Power (W)": None,
                 COST_COLUMN: cost_total_cell(cost)})
    return rows


def _payload_line(bom: SelectedBOM) -> Any:
    """The payload row at the mass it is built with (ruling K-17): a Custom payload's stated mass, named after the
    catalogue class whose envelope it takes (a size and power reference only)."""
    if bom.payload_booked is None:
        return bom.payload
    return bom.payload_booked.model_copy(update={"name": custom_envelope_name(bom.payload.name)})


def _item_name(label: str, part: Any) -> str:
    """The part's name; a battery built from cells reads `<cell> <S>S<P>P`."""
    if label == "Battery" and part.cell_name and part.series and part.parallel:
        return f"{part.cell_name} {part.series}S{part.parallel}P"
    return part.name


def operating_point_row(op: OperatingPoint) -> dict[str, Any]:
    """One row of the propulsion-match table. Lift rotors hover, so their efficiency is a figure of merit (FM)."""
    efficiency: str = f"FM {op.prop_efficiency:.2f}" if op.propulsor == "lift" else f"{op.prop_efficiency:.2f}"
    point: str = f"{op.flight_point} (end-of-reserve voltage)" if op.sagged else op.flight_point
    return {"Flight point": point, "Propulsor": op.propulsor, "RPM": f"{op.rpm:.0f}",
            "Current (A)": f"{op.current_a:.1f}", "Throttle": f"{op.throttle:.0%}",
            "Propeller efficiency": efficiency, "Motor efficiency": f"{op.motor_efficiency:.2f}",
            "Tip Mach": f"{op.tip_mach:.2f}"}


def propulsion_match_rows(match: PropulsionMatch) -> list[dict[str, Any]]:
    """The matched propulsion set's operating points, one row per flight point and propulsor."""
    return [operating_point_row(op) for op in match.operating_points]


KIT_LOAD_CASES_LABEL: Final[str] = "Kit load cases"  # ruling K-54: shown on every run that built a kit
LEGACY_ALLOWANCE_TEXT: Final[str] = "in the avionics allowance (record sized before named avionics)"


def _avionics_row(label: str, part: Any, cost_text: str, legacy: bool = False) -> dict[str, Any]:
    """One avionics row. Text throughout the power column (the estimate text or "25"), so Streamlit's Arrow table has
    one type; a record sized before named avionics shows its allowance, not today's per-part estimate (M9)."""
    if part.power_w is not None:
        power: str = f"{part.power_w:g}"
    else:
        power = LEGACY_ALLOWANCE_TEXT if legacy else estimate_power_text(AVIONICS_ROLES[label])
    return {"Part": label, "Item": part.name, "Qty": 1, "Unit mass (kg)": round(part.mass_kg, 3),
            "Mass (kg)": round(part.mass_kg, 3), "Power (W)": power,
            COST_COLUMN: cost_text}


def aero_rows(aero: AeroStabilityOutput) -> list[dict[str, str]]:
    """VSPAERO stability and control derivatives (body axes, per radian)."""
    entries: list[tuple[str, str, float, str]] = [
        ("Zero-alpha lift", "CL0", aero.cl0, ""), ("Lift-curve slope", "CLα", aero.cl_alpha_per_rad, "/rad"),
        ("Zero-lift drag", "CD0", aero.cd0, ""), ("Cruise lift-to-drag", "L/D", aero.ld_cruise, ""),
        ("Pitch stability", "Cmα", aero.cm_alpha_per_rad, "/rad"),
        ("Weathercock stability", "Cnβ", aero.cn_beta_per_rad, "/rad"),
        ("Dihedral effect", "Clβ", aero.cl_beta_per_rad, "/rad"),
        ("Aileron power", "Clδa", aero.cl_delta_a_per_rad, "/rad"),
        ("Elevator power", "Cmδe", aero.cm_delta_e_per_rad, "/rad"),
        ("Rudder power", "Cnδr", aero.cn_delta_r_per_rad, "/rad"),
        ("Neutral point", "X_np", aero.x_np_m, "m aft of nose"),
    ]
    return [{"Quantity": q, "Symbol": sym, "Value": f"{v:.4g}", "Unit": u} for q, sym, v, u in entries]


def kit_summary(cad: CADArtifacts, settings: Optional[FabricationSettings] = None) -> Optional[str]:
    """E.g. "Laser kit: 1.84 kg, 6 sheets (4 × Birch ply 1.5 mm, 2 × Birch ply 3 mm)"; None without a kit.

    The sheet count comes from the DXF files actually in the kit folder, grouped by stock; `settings` supplies the
    stock names (the file names only carry their slugs)."""
    if cad.kit_dir is None:
        return None
    names = {stock_slug(sheet.name): sheet.name for sheet in settings.sheets} if settings else {}
    per_stock = Counter(SHEET_STEM_NUMBER.sub("", p.stem) for p in (Path(cad.kit_dir) / SHEETS_DIR).glob(SHEET_GLOB))
    total = sum(per_stock.values())
    groups = ", ".join(f"{n} × {names.get(slug, slug.replace('-', ' '))}" for slug, n in sorted(per_stock.items()))
    mass = "" if cad.kit_mass_kg is None else f"{cad.kit_mass_kg:.2f} kg, "
    return f"Laser kit: {mass}{total} sheet{'' if total == 1 else 's'}" + (f" ({groups})" if groups else "")


def cad_rows(cad: CADArtifacts, settings: Optional[FabricationSettings] = None) -> list[tuple[str, str]]:
    """Packing, mass and inertia results as (label, formatted value) pairs; the kit follows the as-built mass."""
    kit = kit_summary(cad, settings)
    return [
        ("Static margin", f"{cad.static_margin:.1%}"),
        ("CG", f"{cad.x_cg_m:.3f} m aft of nose"),
        ("Interferences", str(cad.collision_count)),
        ("As-built mass", f"{cad.as_built_mass_kg:.2f} kg"),
        *([("Laser kit", kit.removeprefix("Laser kit: ")), (KIT_LOAD_CASES_LABEL, UNCHECKED_KIT_LOAD_CASES_TEXT)]
          if kit else []),
        ("Ixx / Iyy / Izz", f"{cad.ixx_kgm2:.3g} / {cad.iyy_kgm2:.3g} / {cad.izz_kgm2:.3g} kg·m²"),
        ("Ixz", f"{cad.ixz_kgm2:.3g} kg·m²"),
    ]


def gate_rows(gates: Sequence[dict[str, Any]]) -> list[dict[str, str]]:
    """The critic gates as Gate / Status / Detail (review M3: "not gated" is its own status); a gate dict saved before
    the status existed reads it from `passed`."""
    return [{"Gate": str(g.get("name", "")), "Status": str(g.get("status") or ("pass" if g.get("passed") else "fail")),
             "Detail": str(g.get("detail", ""))} for g in gates]


def fcs_rows(fcs: FCSArtifacts) -> list[dict[str, str]]:
    """SITL doublet-test results against the SRS limits; with perturbed plants the step rows are the worst plant."""
    worst: str = WORST_PLANT_LABEL if fcs.perturbation_cases else ""
    entries: list[tuple[str, float, float, str]] = [
        (f"Roll overshoot{worst} (+15° step)", fcs.roll_overshoot, MAX_OVERSHOOT, "%"),
        (f"Roll settling time{worst}", fcs.roll_settling_s, MAX_SETTLING_S, "s"),
        (f"Pitch overshoot{worst} (+10° step)", fcs.pitch_overshoot, MAX_OVERSHOOT, "%"),
        (f"Pitch settling time{worst}", fcs.pitch_settling_s, MAX_SETTLING_S, "s"),
        ("Transition altitude loss", fcs.max_transition_altitude_loss_m, MAX_TRANSITION_ALT_LOSS_M, "m"),
    ]
    rows = [{"Check": name, "Result": _fmt(value, unit), "Limit": f"< {_fmt(limit, unit)}",
             "Pass": "yes" if value < limit else "no"} for name, value, limit, unit in entries]
    rows.append({"Check": "Rate-gain scale / attempts", "Result": f"{fcs.gain_scale:.3f} / {fcs.attempts}",
                 "Limit": "", "Pass": "yes" if fcs.passed else "no"})
    if fcs.perturbation_cases:
        names: str = ", ".join(c.case for c in fcs.perturbation_cases)
        rows.append({"Check": f"Worst case (of {names})", "Result": fcs.governing_case, "Limit": "",
                     "Pass": "yes" if fcs.passed else "no"})
        rows += [_plant_row(c) for c in fcs.perturbation_cases]
    return rows


def _plant_row(case: PlantCaseResult) -> dict[str, str]:
    """One plant's roll/pitch result, gated on the same SRS limits as the nominal rows."""
    if case.error:
        return {"Check": f"Plant: {case.case}", "Result": f"crashed: {case.error}", "Limit": "", "Pass": "no"}
    passed: bool = (max(case.roll_overshoot, case.pitch_overshoot) < MAX_OVERSHOOT
                    and max(case.roll_settling_s, case.pitch_settling_s) < MAX_SETTLING_S)
    result: str = (f"roll {case.roll_overshoot:.0%} / {case.roll_settling_s:.1f} s, "
                   f"pitch {case.pitch_overshoot:.0%} / {case.pitch_settling_s:.1f} s")
    return {"Check": f"Plant: {case.case}", "Result": result, "Limit": "", "Pass": "yes" if passed else "no"}


def _fmt(value: float, unit: str) -> str:
    return f"{value:.0%}" if unit == "%" else f"{value:.2f} {unit}"


def read_report(out_dir: Optional[Path], report_path: Optional[Path]) -> Optional[str]:
    """design_report.md text if it sits directly in the run folder and is still readable, else None."""
    if out_dir is None or report_path is None:
        return None
    path: Path = report_path.resolve()
    if path.parent != out_dir.resolve() or path.is_symlink():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except OSError:  # run folder deleted while the result is still on screen
        return None


def _is_plain_file_in(path: Path, folder: Path) -> bool:
    return path.is_file() and not path.is_symlink() and path.resolve().parent == folder


def _real_folder(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _kit_files(kit: Path) -> list[Path]:
    """The build sheet and parts list, then the DXF sheets (regular files only, never through a symlink)."""
    if not _real_folder(kit):
        return []
    files = [p for p in (kit / name for name in KIT_DOWNLOADS) if _is_plain_file_in(p, kit.resolve())]
    sheets = kit / SHEETS_DIR
    if _real_folder(sheets):
        files += sorted(p for p in sheets.glob(SHEET_GLOB) if _is_plain_file_in(p, sheets.resolve()))
    return files


def _electrical_files(folder: Path) -> list[Path]:
    """The connection table from the `electrical` folder (a regular file only, never through a symlink)."""
    if not _real_folder(folder):
        return []
    return [p for p in (folder / name for name in ELECTRICAL_DOWNLOADS) if _is_plain_file_in(p, folder.resolve())]


def downloadable_files(out_dir: Path) -> list[Path]:
    """Regular artifact files directly inside the run folder (no symlinks, no sub-folders), then the connection table
    from its `electrical` folder and the kit's build sheet, parts list and DXF sheets from its `kit` folder."""
    root: Path = out_dir.resolve()
    if not root.is_dir():  # run folder deleted while the result is still on screen
        return []
    files = sorted(p for p in root.iterdir() if p.suffix in DOWNLOAD_SUFFIXES and _is_plain_file_in(p, root))
    return [*files, *_electrical_files(root / ELECTRICAL_SUBDIR), *_kit_files(root / KIT_SUBDIR)]

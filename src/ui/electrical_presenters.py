"""Display rows for the named avionics and the electrical system (plan Task 7), shared by the design report and the web
form: the selection notes, the link budget (rated range against the radius and the radio horizon), the power budget,
the wiring estimate against the routed mass, and the pod as built against the pod sized.

Pure functions of the saved records (no Streamlit, no catalogue lookups), so a saved run re-renders identically.
"""

from pathlib import Path
from typing import Any, Final, Optional, Sequence

from src.schemas.avionics_set import ESTIMATE_LABEL, AvionicsSet, PowerModuleGap
from src.schemas.components import SelectedBOM
from src.schemas.cost import CostEstimate
from src.schemas.electrical_files import CONNECTIONS_FILE, ELECTRICAL_SUBDIR
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import CADArtifacts, SizingOutput
from src.tools.as_built.pod_growth import OVERWRAP_GROWTH_LABEL, overwrap_growth_text
from src.tools.cost.builder_supplied import CURRENT_SENSOR_LABEL, DC_DC_LABEL
from src.tools.electrical.links import LINK_RANGE_MARGIN, RC_LOCAL_RANGE_KM, radio_horizon_km
from src.tools.sizing.pod_record import cad_pod, pod_size_text, sized_pod
from src.ui.cost_presenters import NOT_PRICED_TEXT, cost_text

SECTION_ELECTRICAL: Final[str] = "Avionics and electrical"
M_TO_MM: Final[float] = 1000.0
G_PER_KG: Final[float] = 1000.0
CONNECTIONS_REF: Final[str] = f"{ELECTRICAL_SUBDIR}/{CONNECTIONS_FILE}"
# Ruling T5-5: above every module's voltage the avionics take a builder-supplied DC-DC from the battery node.
DC_DC_LINE: Final[str] = ("DC-DC converter from the pack to an LV avionics bus: builder supplies ({price}); the power "
                          "module senses only that LV bus (ruling T5-5)")
# Ruling T5-12: no catalogue module carries the battery current, so a builder-supplied sensor takes the battery lead.
CURRENT_SENSOR_LINE: Final[str] = ("builder-supplied current sensor in the battery lead ({price}); the power module "
                                   "stays for voltage sensing and the avionics supply only (ruling T5-12)")
# Review M5: the price status comes from the run's cost estimate (its builder-supplied lines), never a fixed text.
COST_STATUS: Final[str] = "cost estimate: {text}"
NOT_IN_ESTIMATE_TEXT: Final[str] = "not in the cost estimate"
# Final review M8: builder-supplied sensing leaves the scale out of the parameter file; say it where the build is read.
SCALING_LINE: Final[str] = ("builder-supplied battery sensing: set BATT_VOLT_MULT / BATT_AMP_PERVLT (or the sensor's "
                            "own settings) from its datasheet before flight - the battery failsafes read these")
USB_LINK_LINE: Final[str] = ("{name} has no serial port: MAVLink runs over USB/RNDIS (bridge it through the companion "
                             "computer or the radio's MAVLink bridge)")
NO_CONNECTIONS_TEXT: Final[str] = (f"{CONNECTIONS_REF} is written by the CAD packing stage; not written on this run "
                                   "(no aero/CAD toolchain, ruling T5-2)")
NOT_ROUTED_TEXT: Final[str] = "not routed (no CAD packing on this run)"


def _price_status(cost: Optional[CostEstimate], label: str) -> str:
    """A builder-supplied item's price as the run's estimate gives it (review M5)."""
    if cost is None:
        return NOT_PRICED_TEXT
    found = next((ln for ln in cost.lines if ln.label == label), None)
    if found is None:
        return NOT_IN_ESTIMATE_TEXT
    return COST_STATUS.format(text=cost_text(found.cost_low_usd, found.cost_high_usd))


def dc_dc_line(cost: Optional[CostEstimate]) -> str:
    return DC_DC_LINE.format(price=_price_status(cost, DC_DC_LABEL))


def current_sensor_line(cost: Optional[CostEstimate]) -> str:
    return CURRENT_SENSOR_LINE.format(price=_price_status(cost, CURRENT_SENSOR_LABEL))


def power_module_gap_of(sizing: SizingOutput) -> Optional[PowerModuleGap]:
    """Why no catalogue power module fits this run's pack (None: one does, or the record has no named avionics)."""
    return sizing.avionics_set.power_module_gap if sizing.avionics_set is not None else None


def avionics_note_lines(bom: SelectedBOM, rails: Sequence[str] = (), cost: Optional[CostEstimate] = None,
                        *, power_module_gap: Optional[PowerModuleGap]) -> list[str]:
    """The BOM's selection and estimate notes, then what each implies for the build: the DC-DC on a pack above every
    module's voltage, the builder-supplied current sensor (priced as the run's `cost` estimate says), the scaling
    warning for either (all from the structured `power_module_gap`, never from note text), a datalink without a serial
    port; then the builder-supplied regulated rails (`SizingOutput.regulated_rails`, ruling F-1). Empty for a legacy
    BOM."""
    notes: list[str] = list(bom.avionics_notes)
    if power_module_gap == "hv_bus":
        notes.append(dc_dc_line(cost))
    if power_module_gap == "over_current":
        notes.append(current_sensor_line(cost))
    if power_module_gap in ("hv_bus", "over_current"):
        notes.append(SCALING_LINE)
    if bom.telemetry_link is not None and not bom.telemetry_link.has_serial_port:
        notes.append(USB_LINK_LINE.format(name=bom.telemetry_link.name))
    return [*notes, *rails]


def _ground_unit_text(aset: AvionicsSet) -> str:
    link = aset.telemetry
    name: str = link.ground_unit_name or "not named by the vendor"
    mass: str = f"{link.ground_mass_kg:g} kg" if link.ground_mass_kg is not None else "mass not documented"
    return f"{name} ({mass}; on the ground, not in the aircraft mass)"


def link_budget_rows(req: OperationalRequirements, aset: AvionicsSet) -> list[tuple[str, str]]:
    """The datalink's rated range against the range the radius needs and the radio horizon, and the RC receiver's
    local zone (spec 7.2)."""
    link, receiver = aset.telemetry, aset.receiver
    aircraft_m: float = req.service_ceiling_m - req.takeoff_altitude_m
    horizon: float = radio_horizon_km(req.ground_antenna_height_m, aircraft_m)
    inferred: str = " (inferred: see the notes)" if link.range_inferred else ""
    rc_range: str = (f"{receiver.rated_range_km:g} km rated" if receiver.rated_range_km is not None
                     else "no vendor range figure")
    return [
        ("Datalink (air unit)", f"{link.name} ({link.band})"),
        ("Datalink ground unit", _ground_unit_text(aset)),
        ("Rated range", f"{link.rated_range_km:g} km{inferred}"),
        ("Range needed", f"{LINK_RANGE_MARGIN * req.combat_radius_km:g} km ({LINK_RANGE_MARGIN:g} x the "
                         f"{req.combat_radius_km:g} km radius from base)"),
        ("Radio horizon", f"{horizon:.1f} km (ground antenna {req.ground_antenna_height_m:g} m, aircraft "
                          f"{aircraft_m:g} m above the ground station)"),
        ("RC receiver", f"{receiver.name} ({receiver.protocol}): covers the {RC_LOCAL_RANGE_KM:g} km take-off and "
                        f"landing zone, {rc_range}; beyond it the aircraft flies on the datalink"),
    ]


def power_budget_rows(aset: AvionicsSet, payload_power_w: float, energy_power_w: float) -> list[dict[str, Any]]:
    """Each part's maximum draw (electrical sizing) and the draw mission energy books (typical datalink draw where
    published, ruling T3-9), estimates labelled (ruling R3); then the avionics, payload and hotel totals."""
    typical = {line.role: line.power_w for line in aset.power_lines(typical=True)}
    rows: list[dict[str, Any]] = [
        {"Part": line.role.replace("_", " "), "Item": line.name, "Max (W)": f"{line.power_w:g} W",
         "Energy (W)": f"{typical[line.role]:g} W", "Basis": ESTIMATE_LABEL if line.is_estimate else "published"}
        for line in aset.power_lines()]
    totals: tuple[tuple[str, float, float], ...] = (
        ("Avionics total", aset.power_w, energy_power_w), ("Payload", payload_power_w, payload_power_w),
        ("Hotel total", aset.power_w + payload_power_w, energy_power_w + payload_power_w))
    rows += [{"Part": label, "Item": "", "Max (W)": f"{peak:.1f} W", "Energy (W)": f"{energy:.1f} W", "Basis": ""}
             for label, peak, energy in totals]
    return rows


def _regulators(kg: Optional[float]) -> str:
    """" (incl. N g regulator estimate)" when the wiring total carries builder-supplied regulators (ruling F-1)."""
    return f" (incl. {kg * G_PER_KG:.0f} g regulator estimate)" if kg else ""


def wiring_rows(sizing: SizingOutput, cad: Optional[CADArtifacts]) -> list[tuple[str, str]]:
    """Sizing's geometric wiring estimate against the packer's routed wiring (ruling A2), and the connection table."""
    estimate: Optional[float] = sizing.estimated_wiring_kg
    routed: Optional[float] = cad.routed_wiring_kg if cad else None
    est_text: str = "-" if estimate is None else f"{estimate:.3f} kg{_regulators(sizing.estimated_regulator_kg)}"
    rows: list[tuple[str, str]] = [("Wiring (sizing estimate)", est_text)]
    if routed is None:
        rows.append(("Wiring (routed)", NOT_ROUTED_TEXT))
    else:
        ratio: str = f" ({routed / estimate:.2f} x the estimate)" if estimate else ""
        included: str = _regulators(cad.routed_regulator_kg if cad else None)
        rows.append(("Wiring (routed)", f"{routed:.3f} kg{included}{ratio}; the as-built mass books the routed runs"))
    written: bool = cad is not None and cad.connections_path is not None
    rows.append(("Connection table", f"{CONNECTIONS_REF} (from, to, voltage, current, gauge, length, connector)"
                 if written else NO_CONNECTIONS_TEXT))
    return rows


def pod_rows(sizing: SizingOutput, cad: Optional[CADArtifacts]) -> list[tuple[str, str]]:
    """The pod sizing booked against the pod that is built (ruling T4-4): the packed layout widens it for the parts
    and the laser-cut kit; the as-built mass and the OML aerodynamics book the built pod. Each with its shape
    (`pod_record.pod_size_text`, plan Task 15)."""
    sized_shape = sized_pod(sizing)
    rows: list[tuple[str, str]] = [("Pod, sized", pod_size_text(sized_shape))]
    growth = sizing.overwrap_pod_growth  # Task 6f2: the pod search widened the pod for the centreline overwrap
    grown: list[tuple[str, str]] = [] if growth is None else [(OVERWRAP_GROWTH_LABEL,
                                                               overwrap_growth_text(growth, sizing.cd0))]
    packed = None if cad is None else cad_pod(cad)
    if packed is None:
        return [*rows, *grown]
    deltas = ", ".join(f"{(b - a) * M_TO_MM:+.0f} mm {side}" for side, a, b in (
        ("width", sized_shape.width_m, packed.width_m), ("height", sized_shape.height_m, packed.height_m),
        ("length", sized_shape.length_m, packed.length_m)))
    built: str = f"{pod_size_text(packed)} ({deltas}); the as-built mass and the aerodynamics book this pod"
    return [*rows, ("Pod, as built", built), *grown]


def rc_loss_text(script_path: Optional[str]) -> Optional[str]:
    """Where the RC-loss script is (copy to APM/scripts on the SD card), when the flight-control stage wrote one."""
    if script_path is None:
        return None
    return (f"RC-loss script: `{Path(script_path).name}` (copy to APM/scripts on the SD card; SCR_ENABLE 1): RTL / "
            "QRTL on RC loss in the stick-flown modes; AUTO, GUIDED and LOITER continue on the datalink")

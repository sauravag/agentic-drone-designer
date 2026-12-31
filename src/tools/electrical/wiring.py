"""Routed wiring and the connection table (spec 7.3, rulings A2, A3, T5-1..T5-10). The run set, gauges, connectors
and masses are `run_set`'s (shared with sizing's estimate); this module supplies the packed end positions, books the
runs in the packer and writes `electrical/connections.csv` and the build sheet's "Electrical" section.

End positions: each placed part's centre; the distribution node (or builder-supplied current sensor) at the
battery's forward face; the DC-DC (HV,
builder-supplied, not a solid) beside the power module; the servos (not solids) at their layout stations. Routes are
rectilinear: along the fuselage axis (x), then spanwise (y: the wing or out to a boom), then z. No slack or service
loop is added (none is sourced).
"""

import csv
import dataclasses
from pathlib import Path
from typing import Collection, Final, Optional, Sequence

from src.schemas.avionics_set import AvionicsSet
from src.schemas.components import SelectedBOM
from src.schemas.propulsion import PropulsionMatch
from src.schemas.state import SizingOutput
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.layout import AircraftLayout, PlacedTailSurface
from src.tools.aero_cad.nose_gear import SERVO_NAME as NOSE_SERVO_NAME
from src.tools.aero_cad.placed import COMPONENT_GAP_M, PlacedComponent
from src.tools.aero_cad.servo_record import SG92R
from src.tools.electrical import placement
from src.tools.electrical.ampacity import awg_text
from src.tools.electrical.run_set import (AILERON_SERVO_SPAN_FRACTION, AILERON_SERVOS, BATTERY, CURRENT_SENSOR, DC_DC,
                                          DISTRIBUTION,
                                          POWER_MODULE, RunInputs, Vec3, WireRun, servo_names, wire_runs)
from src.tools.electrical.supply_rails import UNKNOWN, SupplyRange, supply_of
from src.tools.fabrication.tail_parts import panel_planform, panel_point, tail_panels
from src.tools.fabrication.wing_parts import SERVO_CHORD_FRACTION
from src.tools.flight_control.control_channels import STEERING_SURFACE, servo_outputs
from src.tools.gear import has_wheels as launch_has_wheels
from src.units import MM_PER_M

WIRING_ITEM_PREFIX: Final[str] = "wiring:"
# Ruling A2/T5-1: estimate and routed wiring share the run set and mass basis, so they differ by geometry only (pod
# centre vs packed positions); the routed total is held within this fraction of sizing's estimate (tested on the
# references at the default wing station and on the balanced packing).
ROUTED_GEOMETRY_TOL: Final[float] = 0.5
CONNECTIONS_COLUMNS: Final[tuple[str, ...]] = ("from", "to", "voltage_v", "current_a", "gauge_awg", "length_m",
                                               "connector", "peak_current_a", "drop_pct", "conductors", "mass_kg",
                                               "kind", "note")
CSV_DECIMALS: Final[int] = 4
FLAT_TAIL_SERVO_CHORD: Final[float] = 0.375  # between a tail panel's spar and the pin half a chord back
FLAT_TAIL_SERVO_OUT_M: Final[float] = 0.030  # from the boom's axis: rib, plate and half a servo beyond its wall
G_PER_KG: Final[float] = 1e3


def servo_stations(layout: AircraftLayout) -> dict[str, Vec3]:
    """Aileron servos at AILERON_SERVO_SPAN_FRACTION of each semi-span; tail servos (`run_set.servo_names`) at the
    surface root; each at the kit's servo-plate chord fraction (ahead of the hinge)."""
    wing = layout.wing
    stations: dict[str, Vec3] = {}
    for name, sign in zip(AILERON_SERVOS, (1.0, -1.0)):
        y: float = sign * AILERON_SERVO_SPAN_FRACTION * wing.semi_span_m
        x: float = placement.leading_edge_x_m(layout, y) + SERVO_CHORD_FRACTION * wing.chord_at(y)
        stations[name] = (x, y, wing.z_at(y))
    for tail in layout.tail_surfaces:
        p = tail.planform
        if not layout.pod.is_round:
            stations.update(_tail_servos_on_the_boom(tail))
            continue
        for name in servo_names(tail.name, tail.control, p.is_symmetric):
            stations[name] = (p.x_le_root_m + SERVO_CHORD_FRACTION * p.root_chord_m, 0.0, p.z_root_m)
    return stations


def _tail_servos_on_the_boom(tail: PlacedTailSurface) -> dict[str, Vec3]:
    """A flat pod's: one for each half, on the outer face of its root rib's plate (`fabrication.control_servos`)."""
    plan = panel_planform(tail)
    x: float = plan.x_le_at(FLAT_TAIL_SERVO_OUT_M) + FLAT_TAIL_SERVO_CHORD * plan.chord_at(FLAT_TAIL_SERVO_OUT_M)
    by_side = {name.rsplit("_", 1)[-1]: name for name in servo_names(
        tail.name, tail.control, plan.is_symmetric, each_half=True)}
    return {by_side.get("right" if side > 0.0 else "left", f"{tail.name}_servo"):
            panel_point(tail, side, FLAT_TAIL_SERVO_OUT_M, x, 0.0) for side, _ in tail_panels(tail)}


def servo_roles(layout: AircraftLayout, names: Collection[str]) -> dict[str, str]:
    """What each servo is to the flight controller (`control_channels.servo_outputs`' names)."""
    roles = {servo: f"aileron {servo.rsplit('_', 1)[-1]}" for servo in AILERON_SERVOS}
    for tail in layout.tail_surfaces:
        for servo in servo_names(tail.name, tail.control, tail.planform.is_symmetric, not layout.pod.is_round):
            half = servo.rsplit("_", 1)[-1]
            roles[servo] = {"ruddervator": f"ruddervator_{half}", "rudder": "rudder"}.get(
                tail.control, f"elevator {'left' if half == 'left' else 'right'}")
    return {**roles, **({NOSE_SERVO_NAME: STEERING_SURFACE} if NOSE_SERVO_NAME in names else {})}


def output_numbers(layout: AircraftLayout, names: Collection[str], quad_motors: bool,
                   has_wheels: bool) -> dict[str, int]:
    """The controller's output for each servo of a flat pod's aircraft, as the parameter file sets them
    (`param_generator.fw_servo_functions`), which steers a nose wheel wherever there are
    wheels (`gear.has_wheels`), with a servo of the kit's or not; none on a round pod, whose
    servos of one surface share its output."""
    if layout.pod.is_round:
        return {}
    roles = servo_roles(layout, names)
    surfaces = tuple(dict.fromkeys(role.split(" ")[0] for role in roles.values() if role != STEERING_SURFACE))
    outputs = servo_outputs(surfaces, quad_motors, has_wheels)
    return {name: outputs[role][0] for name, role in roles.items()}


def _servos(layout: AircraftLayout, names: Collection[str]) -> tuple[str, ...]:
    """Every servo: the surfaces', and the one that steers a nose wheel, where it is packed."""
    tails = (n for t in layout.tail_surfaces 
             for n in servo_names(t.name, t.control, t.planform.is_symmetric, not layout.pod.is_round))
    return (*AILERON_SERVOS, *tails, *((NOSE_SERVO_NAME,) if NOSE_SERVO_NAME in names else ()))


def _positions(components: Sequence[PlacedComponent], layout: AircraftLayout) -> dict[str, Vec3]:
    """Every end part's packed position (module docstring)."""
    by_name = {c.name: c for c in components}
    positions: dict[str, Vec3] = {name: c.center_m for name, c in by_name.items()}
    battery = by_name.get(BATTERY)
    if battery is not None:
        x, y, z = battery.center_m
        positions[DISTRIBUTION] = positions[CURRENT_SENSOR] = (battery.x_min - COMPONENT_GAP_M / 2.0, y, z)
    module = by_name.get(POWER_MODULE)
    if module is not None:
        positions[DC_DC] = module.center_m
    return {**positions, **servo_stations(layout)}


def route_wiring(components: Sequence[PlacedComponent], layout: AircraftLayout, match: PropulsionMatch,
                 avionics: AvionicsSet, payload_power_w: float = 0.0, strict: bool = True,
                 payload_supply: SupplyRange = UNKNOWN, has_wheels: bool = True) -> tuple[WireRun, ...]:
    """Every run of the aircraft from the packed `components` (`run_set`). Raises WiringError for a run no gauge
    carries, a bus above the wire's insulation rating or a missing end part."""
    names = {c.name for c in components}
    lifts = tuple(sorted(n for n in names if n.startswith("vtol_motor_")))
    servos = _servos(layout, names)
    inputs = RunInputs(match, avionics, payload_power_w, "generator" in names, lifts, servos, payload_supply,
                       output_numbers(layout, names, bool(lifts), has_wheels))
    return with_lead_notes(wire_runs(inputs, _positions(components, layout), strict), servos)


def routed_wiring(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout,
                  components: Sequence[PlacedComponent]) -> tuple[WireRun, ...]:
    """The routed runs of a packed design; none for a record without named avionics or a matched set (its systems
    booking still carries the wiring)."""
    if sizing.avionics_set is None or sizing.propulsion_match is None or not placement.has_named_avionics(bom):
        return ()
    return route_wiring(components, layout, sizing.propulsion_match, sizing.avionics_set, bom.built_payload.power_w,
                        payload_supply=supply_of(bom.built_payload), has_wheels=launch_has_wheels(sizing.launch_method))


def wiring_mass_items(runs: Sequence[WireRun]) -> tuple[mp.MassItem, ...]:
    """Each run's mass at its route centroid."""
    return tuple(mp.point_item(f"{WIRING_ITEM_PREFIX}{r.kind}:{r.from_part}-{r.to_part}", r.mass_kg,
                               path_centroid_m(r.path_m)) for r in runs)


def path_centroid_m(path: Sequence[Vec3]) -> Vec3:
    """Length-weighted centroid of the route's legs (its start when it has no length)."""
    legs = [(sum(abs(p - q) for p, q in zip(s, e)), s, e) for s, e in zip(path, path[1:])]
    total: float = sum(length for length, _, _ in legs)
    if total <= 0.0:
        return path[0]
    x, y, z = (sum(length * (s[i] + e[i]) / 2.0 for length, s, e in legs) / total for i in range(3))
    return (x, y, z)


# ------------------------------------------------------------------------------------ the table ---
def _num(value: Optional[float], decimals: int = CSV_DECIMALS) -> str:
    return "" if value is None else f"{value:.{decimals}f}"


def _cells(run: WireRun) -> tuple[str, ...]:
    return (run.from_part, run.to_part, f"{run.voltage_v:.2f}", _num(run.current_a), awg_text(run.gauge_awg),
            _num(run.length_m), run.connector, _num(run.peak_a), _num(run.drop_pct, 2), str(run.conductors),
            _num(run.mass_kg, CSV_DECIMALS + 2), run.kind, run.note)


def write_connections_csv(runs: Sequence[WireRun], path: Path) -> Path:
    """The connection table (CONNECTIONS_COLUMNS, unit-suffixed: ruling T5-8), one row per run; parent folders are
    created."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(CONNECTIONS_COLUMNS)
        writer.writerows(_cells(run) for run in runs)
    return path


def electrical_section(runs: Sequence[WireRun]) -> list[str]:
    """The build sheet's "Electrical" section body: the connection table with plain names and units (T5-8)."""
    if not runs:
        return []
    head = ["The full table, with peak current, voltage drop, conductors, mass and notes, is "
            f"`electrical/connections.csv`. Total wiring {sum(r.mass_kg for r in runs) * G_PER_KG:.0f} g.", "",
            "| From | To | Voltage (V) | Current (A) | Gauge (AWG) | Length (m) | Connector |",
            "|---|---|---|---|---|---|---|"]
    rows = [f"| {r.from_part} | {r.to_part} | {r.voltage_v:.1f} | {_num(r.current_a, 1)} | {awg_text(r.gauge_awg)} "
            f"| {r.length_m:.2f} | {r.connector} |" for r in runs]
    buy = extension_lines(runs)
    return [*head, *rows, *(["", *buy] if buy else [])]


SOLD_EXTENSIONS_M: Final[tuple[float, ...]] = (0.15, 0.30, 0.45, 0.60, 0.90, 1.20)
EXTENSIONS_BASIS: Final[str] = (
    "BenchCraft's servo extension cables at Motion RC (motionrc.com/collections/servo-extensions, read 2026-12-30): "
    "150, 300, 450, 600, 900 and 1200 mm; the next one up is bought. Not priced: the page's prices read "
    "ambiguously (the 900 mm shown as $129, given as about $12.90 elsewhere)")
LEAD_TOL_M: Final[float] = 1e-9  # float tolerance on a lead's length
PLUG_KG: Final[float] = 0.001
PLUG_BASIS: Final[str] = (
    "an upper bound, 2026-12-30: HobbyKing's 30 mm JR male-to-male 26 AWG servo lead weighs 2 g with its two plugs and "
    "its wire; no bare plug's mass is published. An extension adds its two plugs to a run whose wire is booked already")
EXTENSION_NOT_PRICED: Final[str] = "not priced: " + EXTENSIONS_BASIS.split("Not priced: ")[1]


def extension_m(run: WireRun, servos: Collection[str]) -> tuple[float, ...]:
    """The sold extension leads a run to a servo needs (EXTENSIONS_BASIS); none where the servo's own lead reaches."""
    return extensions_for(run.to_part, run.length_m) if run.to_part in servos else ()


def is_hatch_servo(name: str) -> bool:
    """The steering servo, changed through its belly hatch (review-17d I5): its lead plugs in at the hatch."""
    return name.replace(" ", "_") == NOSE_SERVO_NAME


def extensions_for(to_part: str, run_m: float) -> tuple[float, ...]:
    """The steering servo's run, covered whole by an extension at its hatch, so that the servo comes out with its own
    lead; any other servo's run, what its own lead falls short of (`sold_extensions_m`)."""
    return _covering_m(run_m) if is_hatch_servo(to_part) else sold_extensions_m(run_m)


def sold_extensions_m(run_m: float) -> tuple[float, ...]:
    """The sold extension leads a servo run `run_m` long needs, joined end to end: none where the servo's own lead
    reaches; else the shortest sold that reaches, and past the longest sold as many of it as it takes and then the
    shortest that reaches the rest (review-17d I6: it was bought as one of the longest, silently)."""
    return _covering_m(run_m - SG92R.lead_m)


def _covering_m(need: float) -> tuple[float, ...]:
    """Sold leads joined end to end that cover `need`: none for nothing."""
    longest, leads = SOLD_EXTENSIONS_M[-1], []
    if need <= LEAD_TOL_M:
        return ()
    while need > longest + LEAD_TOL_M:
        leads.append(longest)
        need -= longest
    return (*leads, next(m for m in SOLD_EXTENSIONS_M if m >= need - LEAD_TOL_M))

def with_lead_notes(runs: Sequence[WireRun], servos: Collection[str]) -> tuple[WireRun, ...]:
    """Each run to a servo longer than the servo's own lead (`servo_record.SG92R`, every servo of the kit's class) told
    the extension it needs and the sold one bought, and its mass the extension's two plugs (PLUG_BASIS) (task 17d: g1's
    steering servo's run was 264 mm, past its 25 cm lead, and nothing said so)."""
    lead_mm = SG92R.lead_m * MM_PER_M
    out = []
    for r in runs:
        sold = extension_m(r, servos)
        if not sold:
            out.append(r)
            continue
        bought = (f"bought as one of {sold[0] * MM_PER_M:.0f} mm" if len(sold) == 1 else
                  "longer than any sold: bought as leads of " + " + ".join(f"{m * MM_PER_M:.0f}" for m in sold)
                  + " mm joined end to end")
        note = (f"{r.note}; the steering servo's lead plugs into an extension at its hatch, {bought}, so that the "
                "servo comes out with its own lead" if is_hatch_servo(r.to_part) else
                f"{r.note}; the kit's servo ({SG92R.name}) has a {lead_mm:.0f} mm lead: an extension of "
                f"{(r.length_m - SG92R.lead_m) * MM_PER_M:.0f} mm, {bought}")
        out.append(dataclasses.replace(r, note=note, mass_kg=r.mass_kg + 2.0 * PLUG_KG * len(sold)))
    return tuple(out)


def bought_mm(note: str) -> list[int]:
    """The sold leads a run's note says it is bought as (`with_lead_notes`), in mm."""
    if ", bought as one of " in note:
        return [int(note.rsplit(", bought as one of ", 1)[1].split(" ")[0])]
    if ": bought as leads of " in note:
        return [int(mm) for mm in note.rsplit(": bought as leads of ", 1)[1].split(" mm")[0].split(" + ")]
    return []


def extension_lines(runs: Sequence[WireRun]) -> list[str]:
    """What to buy for them, by length: read back from the runs' notes."""
    by_length: dict[int, list[str]] = {}
    for r in runs:
        for mm in bought_mm(r.note):
            by_length.setdefault(mm, []).append(r.to_part)
    return [f"Buy {len(parts)} servo extension lead{'s' if len(parts) > 1 else ''} of {mm} mm ({', '.join(parts)}); "
            f"{EXTENSION_NOT_PRICED}" for mm, parts in sorted(by_length.items())]

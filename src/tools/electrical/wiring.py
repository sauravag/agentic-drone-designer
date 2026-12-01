"""Routed wiring and the connection table (spec 7.3, rulings A2, A3). The packer books this wiring in place of sizing's
geometric estimate (`wiring_estimate`), each run as a point mass at its route's centroid.

Routes: every run leaves its source along the fuselage axis direction (x) to the far end's station, then goes out
spanwise (y, along the wing or out to a boom), then up or down (z): a rectilinear path between the packed positions.
No slack or service loop is added (none is sourced).

Runs (all from the packed component positions; the servos are not solids, so their stations come from the layout):
- power, a +/- pair, through the power module (the distribution point on the battery lead): the battery lead (the
  continuous peak battery current, as the power module is rated: `avionics_set.matched_bus`), one feed per ESC, the
  ESC at its motor (the peak electrical power of that propulsor on the loaded voltage, as the estimate gauges it:
  `wiring_estimate.run_current_a`), and a hybrid's generator lead (its sized share, `generator_share_w`).
- feed, a +/- pair from the power module to each bus-fed load: datalink air unit, companion computer, payload (its
  maximum draw on the loaded voltage). On a bus above SELV_LIMIT_V the load needs a DC-DC converter the builder
  supplies (said in the run's note).
- signal, from the flight controller: the power-module cable to the controller (which feeds the GPS, airspeed sensor
  and receiver on its AVIONICS_RAIL_V peripheral rail; Pixhawk connector standard DS-009), a harness to each of those
  and a data harness to each bus-fed load, an ESC signal lead per motor and a lead per aileron and tail servo. Servo
  current is not modelled (the servos are in the systems allowance): those rows carry no current and the signal gauge.

Gauge: `ampacity.gauge_for` (PowerStream chassis ampacity), never below the signal gauge; mass:
`ampacity.routed_mass_kg_per_m` (HELUKABEL silicone single core) x conductors x length. Connectors: power and feed
runs by current class (`ampacity.connector_for`); harnesses JST-GH (Pixhawk standard); servo and ESC signal leads
the 3-pin 2.54 mm servo plug; the power-module cable as supplied with the module.
"""

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, Optional, Sequence

from src.schemas.avionics_set import AvionicsSet
from src.schemas.components import SelectedBOM
from src.schemas.propulsion import PropulsionMatch
from src.schemas.state import SizingOutput
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.placed import PlacedComponent
from src.tools.database.packs import charged_voltage_v, loaded_min_voltage_v
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical import placement
from src.tools.electrical.ampacity import (AWG_TABLE, SELV_LIMIT_V, Gauge, WiringError, check_insulation, connector_for,
                                           gauge_for, mass_is_estimate, routed_mass_kg_per_m)
from src.tools.electrical.avionics_set import generator_share_w, matched_bus
from src.tools.electrical.wiring_estimate import (AILERON_SERVO_SPAN_FRACTION, CONDUCTORS_PER_HARNESS,
                                                  CONDUCTORS_PER_POWER_RUN, CONDUCTORS_PER_SERVO_LEAD, run_current_a)
from src.tools.fabrication.wing_parts import SERVO_CHORD_FRACTION

Vec3 = tuple[float, float, float]
RunKind = Literal["power", "feed", "signal"]

AVIONICS_RAIL_V: Final[float] = 5.0  # Pixhawk DS-009 peripheral supply; servo leads taken at the same rail
WIRING_ITEM_PREFIX: Final[str] = "wiring:"
JST_GH: Final[str] = "JST-GH (Pixhawk DS-009)"
SERVO_PLUG: Final[str] = "servo plug (3-pin 2.54 mm)"
PM_CABLE: Final[str] = "power-module cable (supplied with the module)"
POWER_MODULE: Final[str] = "power_module"
FLIGHT_CONTROLLER: Final[str] = "flight_controller"
FC_RAIL_ROLES: Final[dict[str, str]] = {"gps": "gps", "airspeed": "pitot", "receiver": "rc_receiver"}  # role -> part
BUS_FED_ROLES: Final[dict[str, str]] = {"telemetry": "telemetry", "companion_computer": "companion_computer"}
ESC_NOTE: Final[str] = "DC pair to the ESC mounted at the motor"
DC_DC_NOTE: Final[str] = "HV bus: feed through a DC-DC converter to the load's input range (builder supplies)"
SERVO_NOTE: Final[str] = "servo current not modelled (servos are in the systems allowance)"
ESTIMATE_NOTE: Final[str] = "mass per metre is an estimate (no datasheet row for this gauge)"
# Ruling A2 bounds, as fractions of sizing's estimate (measured 2026-12-01 on g1, g2, g3, g1_epp_hand, g1_vtail,
# g2_vtail; task-5 report). The two differ in (1) the runs and routes: the estimate is a pod-centre star without the
# battery and generator leads, accessory feeds or a harness per part - on the estimate's own mass per metre the routed
# runs are 1.18-1.43 x the estimate (ROUTED_GEOMETRY_TOL); and (2) the mass per metre: the estimate books copper x 1.3,
# the routed wiring the HELUKABEL silicone rows (2-3.3 x the copper for the thin signal gauges, the 26 AWG harness at
# the 24 AWG figure as an upper bound), so the totals are 1.46-4.15 x the estimate at the test's packing (wing station
# 0.30), 1.57-5.04 x on the balanced designs (g1 148 g vs 29 g), widest on the smallest designs whose wiring is mostly
# signal harness. ROUTED_VS_ESTIMATE_TOL states that gap explicitly (reported in the task-5 report as an open
# concern), it is not a fit: aligning the estimate's mass per metre with `routed_mass_kg_per_m` (a sizing
# re-baseline) would leave only (1), and the total could then be held to ROUTED_GEOMETRY_TOL.
ROUTED_GEOMETRY_TOL: Final[float] = 0.5
ROUTED_VS_ESTIMATE_TOL: Final[float] = 4.5
CONNECTIONS_COLUMNS: Final[tuple[str, ...]] = ("from", "to", "voltage_v", "current_a", "gauge_awg", "length_m",
                                               "connector", "conductors", "mass_kg", "kind", "note")
CSV_DECIMALS: Final[int] = 4
G_PER_KG: Final[float] = 1e3


@dataclass(frozen=True)
class WireRun:
    """One run of the connection table. `current_a` None: a signal lead whose draw is not modelled."""

    from_part: str
    to_part: str
    voltage_v: float
    current_a: Optional[float]
    gauge_awg: int
    length_m: float
    connector: str
    mass_kg: float
    conductors: int
    kind: RunKind
    note: str
    path_m: tuple[Vec3, ...]  # the route's corners, source first


@dataclass(frozen=True)
class _Bus:
    charged_v: float  # what the connectors and insulation are rated for
    loaded_v: float  # end-of-reserve: the lowest voltage, so the highest current

    @property
    def is_hv(self) -> bool:
        return self.charged_v > SELV_LIMIT_V


# ----------------------------------------------------------------------------------------- routes ---
def route_path(a: Sequence[float], b: Sequence[float]) -> tuple[Vec3, ...]:
    """Along x (the fuselage), then y (wing or boom), then z."""
    return ((a[0], a[1], a[2]), (b[0], a[1], a[2]), (b[0], b[1], a[2]), (b[0], b[1], b[2]))


def _leg_m(start: Vec3, end: Vec3) -> float:
    return sum(abs(p - q) for p, q in zip(start, end))


def path_length_m(path: Sequence[Vec3]) -> float:
    return sum(_leg_m(s, e) for s, e in zip(path, path[1:]))


def path_centroid_m(path: Sequence[Vec3]) -> Vec3:
    """Length-weighted centroid of the route's legs (its start when it has no length)."""
    legs = [(_leg_m(s, e), s, e) for s, e in zip(path, path[1:])]
    total: float = sum(length for length, _, _ in legs)
    if total <= 0.0:
        return path[0]
    x, y, z = (sum(length * (s[i] + e[i]) / 2.0 for length, s, e in legs) / total for i in range(3))
    return (x, y, z)


def _run(ends: tuple[str, str], points: tuple[Sequence[float], Sequence[float]], voltage_v: float,
         current_a: Optional[float], conductors: int, connector: str, kind: RunKind, note: str = "") -> WireRun:
    gauge: Gauge = gauge_for(current_a if current_a is not None else 0.0)
    path = route_path(*points)
    length: float = path_length_m(path)
    notes = [n for n in (note, ESTIMATE_NOTE if mass_is_estimate(gauge) else "") if n]
    return WireRun(ends[0], ends[1], voltage_v, current_a, gauge.awg, length, connector,
                   length * conductors * routed_mass_kg_per_m(gauge), conductors, kind, "; ".join(notes), path)


# ------------------------------------------------------------------------------------------ runs ---
def _bus(match: PropulsionMatch) -> _Bus:
    cell = next((c for c in catalog_rows("cells") if c.name == match.cell_name), None)
    if cell is None:
        raise WiringError(f"matched cell {match.cell_name!r} is not in the cells catalogue")
    return _Bus(charged_voltage_v(cell, match.series), loaded_min_voltage_v(cell.chemistry, match.series))


def _power_runs(pos: dict[str, Vec3], match: PropulsionMatch, bus: _Bus, hotel_w: float) -> list[WireRun]:
    """Battery lead, one ESC feed per motor and a hybrid's generator lead, each a +/- pair."""
    lift = sorted(name for name in pos if name.startswith("vtol_motor_"))
    generator_w: float = generator_share_w(match, hotel_w) if "generator" in pos else 0.0
    _, battery_a = matched_bus(match, hotel_w, len(lift), generator_w)
    loads = [("battery", POWER_MODULE, battery_a, ""),
             (POWER_MODULE, "cruise_motor", run_current_a(match, "cruise"), ESC_NOTE),
             *((POWER_MODULE, name, run_current_a(match, "lift"), ESC_NOTE) for name in lift)]
    if generator_w > 0.0:
        loads.append(("generator", POWER_MODULE, generator_w / bus.loaded_v, "generator output (sized share)"))
    return [_run((a, b), (pos[a], pos[b]), bus.charged_v, amps, CONDUCTORS_PER_POWER_RUN,
                 connector_for(amps, bus.charged_v), "power", note) for a, b, amps, note in loads]


def _feed_runs(pos: dict[str, Vec3], avionics: AvionicsSet, payload_w: float, bus: _Bus) -> list[WireRun]:
    """A +/- pair from the power module to each bus-fed load (datalink, companion computer, payload)."""
    draw = {line.role: line.power_w for line in avionics.power_lines()}
    loads = [(part, draw[role]) for role, part in BUS_FED_ROLES.items() if role in draw and part in pos]
    if payload_w > 0.0 and "payload" in pos:
        loads.append(("payload", payload_w))
    runs: list[WireRun] = []
    for part, watts in loads:
        amps: float = watts / bus.loaded_v
        runs.append(_run((POWER_MODULE, part), (pos[POWER_MODULE], pos[part]), bus.charged_v, amps,
                         CONDUCTORS_PER_POWER_RUN, connector_for(amps, bus.charged_v), "feed",
                         DC_DC_NOTE if bus.is_hv else ""))
    return runs


def _harness_runs(pos: dict[str, Vec3], avionics: AvionicsSet, payload_w: float) -> list[WireRun]:
    """The power-module cable to the controller, a harness to each rail-fed part and a data harness to each
    bus-fed load (no current: they draw from the bus)."""
    draw = {line.role: line.power_w for line in avionics.power_lines()}
    rail = [(part, draw[role] / AVIONICS_RAIL_V) for role, part in FC_RAIL_ROLES.items()
            if role in draw and part in pos]
    fc_a: float = draw["flight_controller"] / AVIONICS_RAIL_V + sum(amps for _, amps in rail)
    fc = pos[FLIGHT_CONTROLLER]
    runs = [_run((POWER_MODULE, FLIGHT_CONTROLLER), (pos[POWER_MODULE], fc), AVIONICS_RAIL_V, fc_a,
                 CONDUCTORS_PER_HARNESS, PM_CABLE, "signal", "controller supply and battery sensing")]
    runs += [_run((FLIGHT_CONTROLLER, part), (fc, pos[part]), AVIONICS_RAIL_V, amps, CONDUCTORS_PER_HARNESS, JST_GH,
                  "signal") for part, amps in rail]
    data = [part for part in (*BUS_FED_ROLES.values(), *(("payload",) if payload_w > 0.0 else ())) if part in pos]
    runs += [_run((FLIGHT_CONTROLLER, part), (fc, pos[part]), AVIONICS_RAIL_V, None, CONDUCTORS_PER_HARNESS, JST_GH,
                  "signal", "data only (fed from the bus)") for part in data]
    return runs


def servo_stations(layout: AircraftLayout) -> dict[str, Vec3]:
    """Aileron servos at AILERON_SERVO_SPAN_FRACTION of each semi-span, one servo per tail surface at its root, each
    at the kit's servo-plate chord fraction (ahead of the hinge)."""
    wing = layout.wing
    stations: dict[str, Vec3] = {}
    for side, sign in (("right", 1.0), ("left", -1.0)):
        y: float = sign * AILERON_SERVO_SPAN_FRACTION * wing.semi_span_m
        x: float = placement.leading_edge_x_m(layout, y) + SERVO_CHORD_FRACTION * wing.chord_at(y)
        stations[f"aileron_servo_{side}"] = (x, y, wing.z_at(y))
    for tail in layout.tail_surfaces:
        p = tail.planform
        stations[f"{tail.name}_servo"] = (p.x_le_root_m + SERVO_CHORD_FRACTION * p.root_chord_m, 0.0, p.z_root_m)
    return stations


def _lead_runs(pos: dict[str, Vec3], layout: AircraftLayout) -> list[WireRun]:
    """An ESC signal lead per motor and a lead per servo, from the flight controller."""
    fc = pos[FLIGHT_CONTROLLER]
    motors = {name: pos[name] for name in sorted(pos) if name == "cruise_motor" or name.startswith("vtol_motor_")}
    runs = [_run((FLIGHT_CONTROLLER, name), (fc, at), AVIONICS_RAIL_V, None, CONDUCTORS_PER_SERVO_LEAD, SERVO_PLUG,
                 "signal", "ESC signal lead") for name, at in motors.items()]
    runs += [_run((FLIGHT_CONTROLLER, name), (fc, at), AVIONICS_RAIL_V, None, CONDUCTORS_PER_SERVO_LEAD, SERVO_PLUG,
                  "signal", SERVO_NOTE) for name, at in servo_stations(layout).items()]
    return runs


def route_wiring(components: Sequence[PlacedComponent], layout: AircraftLayout, match: PropulsionMatch,
                 avionics: AvionicsSet, payload_power_w: float = 0.0) -> tuple[WireRun, ...]:
    """Every run of the aircraft (module docstring) from the packed `components`. Raises WiringError for a current
    beyond every gauge, a bus above the wire's insulation rating or a missing end part."""
    pos: dict[str, Vec3] = {c.name: c.center_m for c in components}
    missing = [name for name in ("battery", POWER_MODULE, FLIGHT_CONTROLLER, "cruise_motor") if name not in pos]
    if missing:
        raise WiringError(f"cannot route the wiring: no placed {', '.join(missing)}")
    bus: _Bus = _bus(match)
    check_insulation(bus.charged_v)
    hotel_w: float = avionics.power_w + payload_power_w
    return (*_power_runs(pos, match, bus, hotel_w), *_feed_runs(pos, avionics, payload_power_w, bus),
            *_harness_runs(pos, avionics, payload_power_w), *_lead_runs(pos, layout))


def routed_wiring(sizing: SizingOutput, bom: SelectedBOM, layout: AircraftLayout,
                  components: Sequence[PlacedComponent]) -> tuple[WireRun, ...]:
    """The routed runs of a packed design; none for a record without named avionics or a matched set (its systems
    booking still carries the wiring)."""
    if sizing.avionics_set is None or sizing.propulsion_match is None or not placement.has_named_avionics(bom):
        return ()
    return route_wiring(components, layout, sizing.propulsion_match, sizing.avionics_set, bom.payload.power_w)


def mass_at_estimate_basis_kg(runs: Sequence[WireRun]) -> float:
    """The routed runs' mass on the sizing estimate's mass per metre (copper x 1.3): isolates the run/route difference
    from the mass-per-metre difference (ruling A2)."""
    gauges = {g.awg: g for g in AWG_TABLE}
    return sum(r.length_m * r.conductors * gauges[r.gauge_awg].mass_kg_per_m for r in runs)


def wiring_mass_items(runs: Sequence[WireRun]) -> tuple[mp.MassItem, ...]:
    """Each run's mass at its route centroid."""
    return tuple(mp.point_item(f"{WIRING_ITEM_PREFIX}{r.kind}:{r.from_part}-{r.to_part}", r.mass_kg,
                               path_centroid_m(r.path_m)) for r in runs)


# ------------------------------------------------------------------------------------ the table ---
def awg_text(awg: int) -> str:
    """`12`, or `2/0` for the aught sizes."""
    return str(awg) if awg > 0 else f"{1 - awg}/0"


def _cells(run: WireRun) -> tuple[str, ...]:
    current: str = "" if run.current_a is None else f"{run.current_a:.{CSV_DECIMALS}f}"
    return (run.from_part, run.to_part, f"{run.voltage_v:.2f}", current, awg_text(run.gauge_awg),
            f"{run.length_m:.{CSV_DECIMALS}f}", run.connector, str(run.conductors),
            f"{run.mass_kg:.{CSV_DECIMALS + 2}f}", run.kind, run.note)


def write_connections_csv(runs: Sequence[WireRun], path: Path) -> Path:
    """The connection table (CONNECTIONS_COLUMNS), one row per run; parent folders are created."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(CONNECTIONS_COLUMNS)
        writer.writerows(_cells(run) for run in runs)
    return path


def _amps_text(current_a: Optional[float]) -> str:
    return "" if current_a is None else f"{current_a:.1f}"


def electrical_section(runs: Sequence[WireRun]) -> list[str]:
    """The build sheet's "Electrical" section body: the connection table (also `electrical/connections.csv`)."""
    if not runs:
        return []
    head = ["The full table, with conductors, mass and notes, is `electrical/connections.csv`. Total wiring "
            f"{sum(r.mass_kg for r in runs) * G_PER_KG:.0f} g.", "",
            "| From | To | V | A | AWG | Length (m) | Connector |", "|---|---|---|---|---|---|---|"]
    rows = [f"| {r.from_part} | {r.to_part} | {r.voltage_v:.1f} | {_amps_text(r.current_a)} "
            f"| {awg_text(r.gauge_awg)} | {r.length_m:.2f} | {r.connector} |" for r in runs]
    return [*head, *rows]

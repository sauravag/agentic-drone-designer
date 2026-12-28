"""Wire runs for the cost estimate: the estimate run set rebuilt from the sizing output (R8) and the routed
connection table read back from `electrical/connections.csv` (spec §5.2 rule 3, §5.3).

Both give `RunRow`s, the part of a run the price depends on (gauge, length, conductors, connector). The rebuilt set
is the one sizing booked (`wiring_estimate.estimated_runs` on the same geometry, booms and rotors), so its mass
reproduces `SizingOutput.estimated_wiring_kg`; nothing here feeds sizing or selection.
"""

import csv
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Optional, Sequence, get_args

from src.schemas.components import Battery
from src.schemas.payload_catalog import booked_mass_power, payload_spec
from src.schemas.payload_mount import is_internal_mount, requirement_mount
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.cost import CostEstimateError
from src.tools.electrical.run_set import RunKind, WireRun
from src.tools.electrical.supply_rails import supply_of
from src.tools.electrical.wiring import CONNECTIONS_COLUMNS
from src.tools.electrical.wiring_estimate import estimated_runs, wiring_geometry
from src.tools.sizing.layouts import layout_spec
from src.tools.sizing.mass_model import Geometry, sizing_booms
from src.tools.sizing.mission_solver import VTOL_ROTOR_COUNT
from src.tools.sizing.pod_record import sized_pod
from src.tools.sizing.propulsion_loop import matched_hardware

QUADPLANE_TOPOLOGY: Final[str] = "quadplane_vtol"
HYBRID_PROPULSION: Final[str] = "series_hybrid"
RUN_KINDS: Final[tuple[str, ...]] = get_args(RunKind)
AUGHT_SUFFIX: Final[str] = "/0"  # "2/0": `awg_text` of a gauge at or below 0 (N/0 is awg 1 - N)
HEADER_LINE: Final[int] = 1
POSITIVE_INT: Final[re.Pattern[str]] = re.compile(r"[0-9]+")  # ASCII digits only (isdigit accepts "²")


@dataclass(frozen=True)
class RunRow:
    """One run as priced: what the wire and connector lines need."""

    from_part: str
    to_part: str
    voltage_v: float
    current_a: Optional[float]
    gauge_awg: int
    length_m: float
    connector: str
    conductors: int
    kind: RunKind


def _row(run: WireRun) -> RunRow:
    return RunRow(run.from_part, run.to_part, run.voltage_v, run.current_a, run.gauge_awg, run.length_m,
                  run.connector, run.conductors, run.kind)


def _geometry(sizing: SizingOutput) -> Geometry:
    """Sizing's geometry read back from its record, with the neutral point its CG was placed from (Task 13r; at the
    wing's AC for a record sized before it)."""
    return Geometry(sizing.wing_area_m2, sizing.aspect_ratio, sizing.wingspan_m, sizing.mean_chord_m,
                    sized_pod(sizing), sizing.horizontal_tail_area_m2,
                    sizing.vertical_tail_area_m2, sizing.tail_arm_m, sizing.tail_surfaces,
                    np_aft_of_wing_ac_mac=0.0 if sizing.balance is None else
                    sizing.balance.sized_on_np_aft_of_wing_ac_mac)


def estimate_wire_runs(sizing: SizingOutput, req: OperationalRequirements, battery: Battery) -> tuple[WireRun, ...]:
    """The runs sizing's wiring estimate booked, rebuilt from the sizing record (R8): four lift rotors for a
    quadplane, the matched cruise propeller's diameter for the booms and a pusher's motor station, the sized rotor
    diameter, the booked pack's length (`battery`, the BOM's pack: it places the node, kit-fix K-11; 0 for a record
    sized before the pack loop) and the booked payload power (datasheet for a named model, kit-fix K-3). Gauged
    leniently, as sizing's own pass does. `()` for a record without a matched set or named avionics."""
    match, avionics = sizing.propulsion_match, sizing.avionics_set
    if match is None or avionics is None:
        return ()
    rotors: int = VTOL_ROTOR_COUNT if sizing.airframe_topology == QUADPLANE_TOPOLOGY else 0
    spec = layout_spec(req.airframe_layout)
    geom = _geometry(sizing)
    propeller_d: float = matched_hardware(match, rotors).cruise_propeller_diameter_m
    booms = sizing_booms(geom, spec, sizing.rotor_diameter_m, propeller_d)
    pack_length: float = battery.length_m if sizing.battery_pack_name is not None else 0.0
    wiring = wiring_geometry(geom, booms, spec, rotors, sizing.rotor_diameter_m, propeller_d, pack_length,
                              is_internal_mount(requirement_mount(req)))
    payload_w: float = booked_mass_power(req.payload_model, req.payload_mass_kg, req.payload_power_w)[1]
    return estimated_runs(wiring, match, avionics, payload_w, sizing.propulsion_type == HYBRID_PROPULSION,
                          False, supply_of(payload_spec(req.payload_model)))


def estimate_run_rows(sizing: SizingOutput, req: OperationalRequirements, battery: Battery) -> tuple[RunRow, ...]:
    """`estimate_wire_runs` as rows."""
    return tuple(_row(run) for run in estimate_wire_runs(sizing, req, battery))


def parse_awg(text: str) -> int:
    """Inverse of `ampacity.awg_text`: `"12"` -> 12, `"2/0"` -> -1."""
    body = text.strip()
    if body.endswith(AUGHT_SUFFIX):
        count = body[: -len(AUGHT_SUFFIX)]
        if POSITIVE_INT.fullmatch(count) and int(count) >= 1:
            return 1 - int(count)
    elif POSITIVE_INT.fullmatch(body) and int(body) >= 1:
        return int(body)
    raise CostEstimateError(f"{text!r} is not a wire gauge (a number like 12, or 2/0)")


# ------------------------------------------------------------------------------------------------ the table ---
def _number(text: str, column: str, minimum: float = 0.0) -> float:
    try:
        value = float(text)
    except ValueError as error:
        raise CostEstimateError(f"{column} {text!r} is not a number") from error
    if not math.isfinite(value) or value < minimum:
        raise CostEstimateError(f"{column} {text!r} must be a finite number of at least {minimum:g}")
    return value


def _conductors(text: str) -> int:
    if not POSITIVE_INT.fullmatch(text) or int(text) < 1:
        raise CostEstimateError(f"conductors {text!r} is not a positive whole number")
    return int(text)


def _parse_row(cells: dict[str, str]) -> RunRow:
    kind = cells["kind"]
    if kind not in RUN_KINDS:
        raise CostEstimateError(f"kind {kind!r} is not one of {', '.join(RUN_KINDS)}")
    if not cells["from"] or not cells["to"] or not cells["connector"]:
        raise CostEstimateError("from, to and connector must not be blank")
    current = cells["current_a"]
    return RunRow(cells["from"], cells["to"], _number(cells["voltage_v"], "voltage_v"),
                  _number(current, "current_a") if current else None, parse_awg(cells["gauge_awg"]),
                  _number(cells["length_m"], "length_m"), cells["connector"], _conductors(cells["conductors"]),
                  kind)  # type: ignore[arg-type]  # checked against RUN_KINDS above


def _rows_of(path: Path, reader: "csv._reader") -> list[RunRow]:
    header = next(reader, None)
    if header is None or tuple(header) != CONNECTIONS_COLUMNS:
        raise CostEstimateError(f"{path.name}:{HEADER_LINE}: bad header (expected {', '.join(CONNECTIONS_COLUMNS)})")
    rows: list[RunRow] = []
    for cells in reader:
        if not any(c.strip() for c in cells):
            continue
        if len(cells) != len(header):
            raise CostEstimateError(f"{path.name}:{reader.line_num}: {len(cells)} cells but the header has "
                                    f"{len(header)}")
        try:
            rows.append(_parse_row(dict(zip(header, (c.strip() for c in cells)))))
        except CostEstimateError as error:
            raise CostEstimateError(f"{path.name}:{reader.line_num}: {error}") from error
    return rows


def read_connection_table(path: Path) -> tuple[RunRow, ...]:
    """The routed connection table (`wiring.write_connections_csv`); a bad header or row is a CostEstimateError naming
    the file and line."""
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            return tuple(_rows_of(path, csv.reader(fh, strict=True)))
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        raise CostEstimateError(f"{path.name}: connection table unreadable ({error})") from error


def metres_by_gauge(runs: Sequence[RunRow], skip_connector: str) -> dict[int, float]:
    """Wire bought per gauge: length x conductors summed over the runs, less the runs whose connector is
    `skip_connector` (the power-module cable comes with the module)."""
    metres: dict[int, float] = {}
    for run in runs:
        if run.connector != skip_connector:
            metres[run.gauge_awg] = metres.get(run.gauge_awg, 0.0) + run.length_m * run.conductors
    return metres

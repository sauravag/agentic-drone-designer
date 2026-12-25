"""COTS hardware snapping: the matched propulsion set (sizing's PropulsionMatch) taken by name, the pack built from
the matched cell and series count, the remaining parts the lightest that meet a requirement with a 15% safety
margin; assemble a SelectedBOM, and check MTOW convergence.

Catalog tables are small (<100 rows), so each lookup loads the table and filters in Python.
That keeps queries free of dynamic SQL and re-validates every row read from disk.
"""

import math
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Final, Optional, Sequence, TypeVar

from pydantic import BaseModel

from src.schemas.components import (
    AirspeedSensor,
    Battery,
    Cell,
    CompanionComputer,
    CruiseMotor,
    ComponentNeeds,
    Esc,
    FlightController,
    GpsUnit,
    IceGenerator,
    Payload,
    PowerModule,
    Propeller,
    RcReceiver,
    SelectedBOM,
    SensorType,
    TelemetryLink,
    VtolMotor,
)
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.avionics_catalog import PRICE_NOT_FOUND
from src.schemas.payload_catalog import payload_spec
from src.schemas.payload_mount import SENSOR_MOUNTS, custom_mount, is_internal_mount, mount_of
from src.schemas.requirements import ARK_JETSON_PAB, CUBE_ORANGE_PLUS
from src.tools.cost.price_list import bundle_reference_text, catalogue_price_list
from src.tools.database.catalog_prices import priced_rows
from src.tools.database.errors import ComponentNotFoundError  # re-exported: callers import it from here
from src.tools.database.errors import GensetBookingMismatchError
from src.tools.database.packs import PackBoxError, PackLimitError, build_pack, bus_window_v
from src.tools.database.seed_data import CATALOG_TABLES, SOURCED_GENSET_NAMES

SAFETY_MARGIN: float = 1.15
MTOW_TOLERANCE: float = 0.03
GENSET_BOOKING_TOL_KG: Final[float] = 1e-9  # sizing books the catalogue row's own mass

# Avionics names (masses and watts are DesignAssumptions; the price text comes from data/prices, see `_stack_price`).
# Sources: arkelectron.com, docs.px4.io, GetFPV/RobotShop/Lumenier, NVIDIA developer forum.
AVIONICS_RESEARCH_DATE: Final[str] = "2026-11-18"
COMPANION: Final[str] = "companion"
AVIONICS_REFERENCE: Final[dict[str, str]] = {
    CUBE_ORANGE_PLUS: "CubePilot Cube Orange+ (ADS-B carrier)",
    ARK_JETSON_PAB: "ARK Jetson PAB Carrier + ARKV6X + Jetson Orin NX 16 GB",
    COMPANION: "NVIDIA Jetson Orin NX + carrier + heatsink",
}
# Price-list item_keys of the ARK stack's three parts (the stack's own name is a joined display name). The Cube's key
# is its catalogue name. The companion (module + carrier + heatsink) has no complete set of price rows (the list holds
# the bare Orin NX module only), so it shows PRICE_NOT_FOUND rather than a partial sum.
ARK_STACK_PRICE_KEYS: Final[tuple[str, ...]] = (
    "ARK Jetson PAB Carrier", "ARK Electronics ARKV6X", "NVIDIA Jetson Orin NX 16 GB module")
AVIONICS_PRICE_KEYS: Final[dict[str, tuple[str, ...]]] = {
    CUBE_ORANGE_PLUS: (AVIONICS_REFERENCE[CUBE_ORANGE_PLUS],),
    ARK_JETSON_PAB: ARK_STACK_PRICE_KEYS,
    COMPANION: (),
}


def _stack_price(stack: str) -> str:
    """Display price of a flight-controller stack from the price list (the field is required: marker if unpriced or
    the list cannot be read, ruling F-1)."""
    prices = catalogue_price_list()
    text = bundle_reference_text(prices, AVIONICS_PRICE_KEYS[stack]) if prices is not None else None
    return text if text is not None else PRICE_NOT_FOUND


# ARKV6X flight controller: 5 V, 500 mA (300 mA system + 200 mA IMU heater), docs.px4.io/main/en/flight_controller/
# ark_v6x (retrieved 2026-12-01); the ARK stack's power line adds it to the Jetson's.
ARKV6X_POWER_W: Final[float] = 5.0 * 0.5

T = TypeVar("T", bound=BaseModel)

def _require_positive(value: float, name: str) -> float:
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite positive number, got {value!r}")
    return value


def load_catalog(db_path: Path, table: str) -> list:
    """Load and validate every row of a catalog table (read-only connection). A priced table's display price text is
    refreshed from the live price list (review M3: an edited price shows without a reseed)."""
    model: Optional[type[BaseModel]] = CATALOG_TABLES.get(table)
    if model is None:
        raise ValueError(f"Unknown catalog table {table!r}; expected one of {sorted(CATALOG_TABLES)}")
    if not db_path.is_file():
        raise FileNotFoundError(f"COTS catalog not found at {db_path}; run `python -m src.tools.database.seed_data`")
    # mode=ro stops sqlite from silently creating an empty database on a bad path.
    # closing(): sqlite3's own context manager only commits; it never closes the handle.
    with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows: list[sqlite3.Row] = conn.execute(f"SELECT * FROM {table}").fetchall()  # table is whitelisted
    return priced_rows(table, [model(**dict(row)) for row in rows], catalogue_price_list())


def part_by_name(db_path: Path, table: str, name: str, model: type[T]) -> T:
    """The catalog row called `name`, as `model`; ComponentNotFoundError names the table and the part, TypeError
    when the table holds another model."""
    for row in load_catalog(db_path, table):
        if row.name == name:
            if not isinstance(row, model):
                raise TypeError(f"{table} rows are {type(row).__name__}, not {model.__name__}")
            return row
    raise ComponentNotFoundError(f"No part in {table} named {name!r}")


def generator_fits(generator: IceGenerator, required_power_w: float,
                   bus_window_v: Optional[tuple[float, float]] = None) -> bool:
    """The BOM's genset rule: continuous power >= SAFETY_MARGIN x the required power and, with a bus window, a
    regulated output inside it. The propulsion matcher applies the same rule, so a matched bus always has one."""
    if generator.continuous_power_w < required_power_w * SAFETY_MARGIN:
        return False
    if bus_window_v is None:
        return True
    low, high = bus_window_v
    return generator.output_voltage_v is not None and low <= generator.output_voltage_v <= high


def genset_preference(generator: IceGenerator) -> tuple[float, bool]:
    """How every genset picker ranks the rows that fit (ruling L-19): lightest first, and at equal mass a sourced row
    before an estimate row. `min` keeps the first listed at a full tie, so a base row still beats its own variants."""
    return generator.mass_kg, generator.name not in SOURCED_GENSET_NAMES


def pick_genset(rows: Sequence[IceGenerator], required_power_w: float,
                bus_window_v: Optional[tuple[float, float]]) -> Optional[IceGenerator]:
    """THE genset pick (rulings L-17, L-19): of `rows`, the ones `generator_fits` admits, first by `genset_preference`;
    None when none fits. The BOM, sizing's matched pass and the hybrid bus ranking all call this one function."""
    fits: list[IceGenerator] = [g for g in rows if generator_fits(g, required_power_w, bus_window_v)]
    return min(fits, key=genset_preference) if fits else None


def match_ice_generator(
    db_path: Path, required_power_w: float, bus_window_v: Optional[tuple[float, float]] = None
) -> IceGenerator:
    """Lightest genset with the power margin. With a bus window (end-of-reserve loaded to fully charged pack
    voltage), only gensets whose regulated output lies inside it qualify; without one, the choice is unchanged
    (base rows first, and a voltage variant weighs the same as its base, so the tie keeps the base row)."""
    need: float = _require_positive(required_power_w, "required_power_w") * SAFETY_MARGIN
    requirement: str = f"continuous power >= {need:.0f} W (incl. margin)"
    if bus_window_v is not None:
        low, high = bus_window_v
        _require_positive(low, "bus window low")
        if not math.isfinite(high) or high < low:
            raise ValueError(f"bus window must be (low, high) with low <= high, got {bus_window_v!r}")
        requirement += f" and output voltage within {low:.1f}-{high:.1f} V"
    genset: Optional[IceGenerator] = pick_genset(load_catalog(db_path, "ice_generators"), required_power_w,
                                                 bus_window_v)
    if genset is None:
        raise ComponentNotFoundError(f"No part in ice_generators satisfies {requirement}")
    return genset


def match_battery(db_path: Path, cell_name: str, series: int, required_energy_j: float,
                  required_peak_power_w: float, assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS,
                  box_m: Optional[tuple[float, float, float]] = None) -> Battery:
    """The pack of the matched cell and series count with the fewest parallel strings for the sized energy and peak
    power (spec 6.3). No extra margin: sizing already holds the reserve, and rounding P up is the only step.
    `box_m`: the box sizing arranged the pack in (`build_pack`)."""
    cell: Cell = part_by_name(db_path, "cells", cell_name, Cell)
    try:
        return build_pack(cell, series, _require_positive(required_energy_j, "required_energy_j"),
                          _require_positive(required_peak_power_w, "required_peak_power_w"), assumptions, box_m)
    except (PackLimitError, PackBoxError) as exc:  # a design error the pipeline reports, not a raw ValidationError
        raise ComponentNotFoundError(str(exc)) from exc


def lightest_generic_payload(
    rows: Sequence[Payload],
    target_mass_kg: float,
    sensor_type: Optional[SensorType],
    max_power_w: Optional[float],
) -> Payload:
    """Pick the lightest generic payload at or above the requested mass (never under-deliver the sensor
    class the user asked for, and never under-estimate MTOW); ties go to the lower-power unit."""
    target: float = _require_positive(target_mass_kg, "target_mass_kg")
    candidates: list[Payload] = [
        p for p in rows
        if p.vendor is None  # generic sensor classes only: a named gimbal is chosen by name, never by mass
        and p.mass_kg >= target
        and (sensor_type is None or p.sensor_type == sensor_type)
        and (max_power_w is None or p.power_w <= max_power_w)
    ]
    if not candidates:
        raise ComponentNotFoundError(
            f"No part in payloads with mass >= {target:.2f} kg, sensor_type={sensor_type or 'any'}, "
            f"power <= {max_power_w or 'any'} W"
        )
    return min(candidates, key=lambda p: (p.mass_kg, p.power_w))


def _class_tiers(rows: Sequence[Payload], stated: Optional[SensorType],
                 internal_first: bool) -> list[Sequence[Payload]]:
    """The class pools a Custom payload is matched against, in order. A stated sensor type (final review I2): its own
    type's classes, then the classes of its mount, then every class. An untyped Custom (`internal_first`, Decision 2:
    an internal nadir box): the internal-mount classes, then every class. Otherwise every class. A stated type the
    catalogue does not know (the parser's free text, not validated upstream) matches no class: ComponentNotFoundError,
    which the parser reports as "no catalog match" (master merge: it raised a KeyError in `custom_mount`)."""
    if stated is not None and stated not in SENSOR_MOUNTS:
        raise ComponentNotFoundError(f"no catalogue payload class has the sensor type {stated!r}")
    if stated is not None:
        mount = custom_mount(stated)
        return [[p for p in rows if p.sensor_type == stated], [p for p in rows if mount_of(p) == mount], rows]
    if internal_first:
        return [[p for p in rows if is_internal_mount(mount_of(p))], rows]
    return [rows]


def match_payload(
    db_path: Path,
    target_mass_kg: float,
    sensor_type: Optional[SensorType] = None,
    max_power_w: Optional[float] = None,
    internal_first: bool = False,
    stated_sensor_type: Optional[SensorType] = None,
) -> Payload:
    """The generic payload class for a requested mass, from the catalogue database. `sensor_type` filters the
    classes outright; otherwise the pools of `_class_tiers` are tried in order (the lightest class at or above the
    mass in the first pool that has one), so the envelope matches the stated type or mount before falling back."""
    return payload_class(load_catalog(db_path, "payloads"), target_mass_kg, sensor_type, max_power_w, internal_first,
                         stated_sensor_type)


def payload_class(
    rows: Sequence[Payload], target_mass_kg: float, sensor_type: Optional[SensorType], max_power_w: Optional[float],
    internal_first: bool, stated_sensor_type: Optional[SensorType],
) -> Payload:
    """`match_payload` over catalogue `rows` (sizing has the rows, and no database)."""
    if sensor_type is not None:
        return lightest_generic_payload(rows, target_mass_kg, sensor_type, max_power_w)
    *preferred, everything = _class_tiers(rows, stated_sensor_type, internal_first)
    for pool in preferred:
        try:
            return lightest_generic_payload(pool, target_mass_kg, None, max_power_w)
        except ComponentNotFoundError:
            continue  # no class in this pool at the mass: the next pool
    return lightest_generic_payload(everything, target_mass_kg, None, max_power_w)


def payload_part(db_path: Path, needs: ComponentNeeds) -> Payload:
    """The payload line: a named catalogue model at its datasheet mass and power (sizing booked those, so the
    designer's edited values are not used); Custom is matched by mass against the generic sensor classes."""
    spec: Optional[Payload] = payload_spec(needs.payload_model)
    if spec is None:
        return match_payload(db_path, needs.payload_mass_kg, needs.payload_sensor_type, needs.payload_power_w,
                             internal_first=needs.payload_stated_sensor_type is None,
                             stated_sensor_type=needs.payload_stated_sensor_type)
    return spec.model_copy(update={"reference_price_usd": _catalogue_price_text(db_path, spec.name)})


def _catalogue_price_text(db_path: Path, name: str) -> Optional[str]:
    """The price text the seeded catalogue row of a named payload carries (filled from data/prices)."""
    return next((p.reference_price_usd for p in load_catalog(db_path, "payloads") if p.name == name), None)


def booked_payload_part(line: Payload, needs: ComponentNeeds) -> Optional[Payload]:
    """The payload as sized (ruling K-17): a Custom payload's class envelope at the booked (stated) mass and power,
    carrying the stated sensor type and its mount (unstated: an internal nadir box, with no sensor type: never the
    class's, Decision 2); None for a named model, whose catalogue row is what sizing booked."""
    if payload_spec(needs.payload_model) is not None:
        return None
    power: float = line.power_w if needs.payload_booked_power_w is None else needs.payload_booked_power_w
    stated = needs.payload_stated_sensor_type
    return line.model_copy(update={"mass_kg": needs.payload_mass_kg, "power_w": power,
                                   "sensor_type": stated, "mount": custom_mount(stated)})


def avionics_parts(
    needs: ComponentNeeds, assumptions: DesignAssumptions
) -> tuple[FlightController, Optional[CompanionComputer]]:
    """The flight-controller stack the needs ask for (`flight_controller_stack`)."""
    return flight_controller_stack(needs.flight_controller, needs.companion_computer, assumptions)


def flight_controller_stack(
    flight_controller: str, companion_computer: bool, assumptions: DesignAssumptions
) -> tuple[FlightController, Optional[CompanionComputer]]:
    """The chosen flight-controller stack and (Cube only) the separate Jetson, from the design assumptions. The Cube
    publishes no draw (power None: the avionics budget counts a flagged estimate); the ARK line carries the Jetson's
    plus the ARKV6X's published draw."""
    if flight_controller == ARK_JETSON_PAB:
        return FlightController(name=AVIONICS_REFERENCE[ARK_JETSON_PAB], mass_kg=assumptions.ark_pab_stack_mass_kg,
                                power_w=assumptions.jetson_power_w + ARKV6X_POWER_W,
                                reference_price_usd=_stack_price(ARK_JETSON_PAB)), None
    cube = FlightController(name=AVIONICS_REFERENCE[CUBE_ORANGE_PLUS], mass_kg=assumptions.cube_orange_plus_mass_kg,
                            reference_price_usd=_stack_price(CUBE_ORANGE_PLUS))
    if not companion_computer:
        return cube, None
    return cube, CompanionComputer(name=AVIONICS_REFERENCE[COMPANION], mass_kg=assumptions.companion_computer_mass_kg,
                                   power_w=assumptions.jetson_power_w, reference_price_usd=_stack_price(COMPANION))


MATCHED_NAME_FIELDS: Final[tuple[str, ...]] = (
    "cruise_motor_name", "cruise_propeller_name", "cruise_esc_name", "cell_name", "battery_series",
)
MATCHED_LIFT_FIELDS: Final[tuple[str, ...]] = ("vtol_motor_name", "vtol_propeller_name", "vtol_esc_name")


def _require_matched(needs: ComponentNeeds) -> None:
    """ValueError unless the needs carry the matched propulsion set (and its lift set when rotors are asked for)."""
    fields: tuple[str, ...] = MATCHED_NAME_FIELDS + (
        MATCHED_LIFT_FIELDS if needs.vtol_thrust_per_motor_n is not None else ())
    missing: list[str] = [name for name in fields if getattr(needs, name) is None]
    if missing:
        raise ValueError(f"component needs lack the matched propulsion set ({', '.join(missing)}); "
                         "size the design with propulsion matching first")


def _lift_parts(db_path: Path, needs: ComponentNeeds) -> dict[str, object]:
    if needs.vtol_thrust_per_motor_n is None:
        return {}
    return {"vtol_motor": part_by_name(db_path, "vtol_motors", str(needs.vtol_motor_name), VtolMotor),
            "vtol_propeller": part_by_name(db_path, "propellers", str(needs.vtol_propeller_name), Propeller),
            "vtol_esc": part_by_name(db_path, "escs", str(needs.vtol_esc_name), Esc),
            "vtol_motor_count": needs.vtol_motor_count}


def _battery_and_generator(db_path: Path, needs: ComponentNeeds,
                           assumptions: DesignAssumptions) -> tuple[Battery, Optional[IceGenerator]]:
    """The cell-built pack; for a hybrid, the lightest genset whose output sits in that pack's bus window."""
    cell: Cell = part_by_name(db_path, "cells", str(needs.cell_name), Cell)
    if needs.battery_chemistry is not None and cell.chemistry != needs.battery_chemistry:
        raise ValueError(f"matched cell {cell.name} is {cell.chemistry}, the design needs {needs.battery_chemistry}")
    series: int = int(needs.battery_series or 0)
    battery: Battery = match_battery(db_path, cell.name, series, needs.battery_energy_j, needs.battery_peak_power_w,
                                     assumptions, needs.battery_box_m)
    if needs.generator_power_w is None:
        return battery, None
    genset: IceGenerator = match_ice_generator(db_path, needs.generator_power_w, bus_window_v(cell, series))
    booked: Optional[float] = needs.generator_booked_kg
    if booked is not None and not math.isclose(genset.mass_kg, booked, rel_tol=0.0, abs_tol=GENSET_BOOKING_TOL_KG):
        raise GensetBookingMismatchError(
            f"sizing booked {booked:.3f} kg for the genset, but the catalogue at {db_path} gives {genset.name} at "
            f"{genset.mass_kg:.3f} kg: the run's catalogue is not the one sizing used (re-seed it)")
    return battery, genset


# ComponentNeeds name field -> (SelectedBOM field, catalogue table, part schema) of each named avionics part.
NAMED_AVIONICS: Final[tuple[tuple[str, str, str, type[BaseModel]], ...]] = (
    ("gps_name", "gps", "gps_units", GpsUnit),
    ("airspeed_sensor_name", "airspeed_sensor", "airspeed_sensors", AirspeedSensor),
    ("power_module_name", "power_module", "power_modules", PowerModule),
    ("rc_receiver_name", "rc_receiver", "rc_receivers", RcReceiver),
    ("telemetry_link_name", "telemetry_link", "telemetry_links", TelemetryLink),
)


def _named_avionics(db_path: Path, needs: ComponentNeeds) -> dict[str, object]:
    """The named avionics sizing chose, by name (absent names - older records, no airspeed sensor - stay None)."""
    parts: dict[str, object] = {field: part_by_name(db_path, table, str(getattr(needs, name)), model)
                                for name, field, table, model in NAMED_AVIONICS if getattr(needs, name) is not None}
    return {**parts, "avionics_notes": needs.avionics_notes}


def select_bom(
    db_path: Path, needs: ComponentNeeds, assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS
) -> SelectedBOM:
    """The BOM of a matched design: the propulsion set by name, the pack from the matched cell x series, the genset
    inside the bus window (hybrids), the payload, the flight-controller stack and the named avionics sizing chose.
    VTOL rotors and the genset appear only when the sizing engine asked for them."""
    _require_matched(needs)
    battery, generator = _battery_and_generator(db_path, needs, assumptions)
    flight_controller, companion = avionics_parts(needs, assumptions)
    cruise_esc: Esc = part_by_name(db_path, "escs", str(needs.cruise_esc_name), Esc)
    payload: Payload = payload_part(db_path, needs)
    return SelectedBOM(
        cruise_motor=part_by_name(db_path, "cruise_motors", str(needs.cruise_motor_name), CruiseMotor),
        cruise_propeller=part_by_name(db_path, "propellers", str(needs.cruise_propeller_name), Propeller),
        cruise_esc=cruise_esc,
        battery=battery,
        payload=payload,
        payload_booked=booked_payload_part(payload, needs),
        ice_generator=generator,
        flight_controller=flight_controller,
        companion_computer=companion,
        **_lift_parts(db_path, needs),
        **_named_avionics(db_path, needs),
    )


def check_mtow_convergence(sized_mtow_kg: float, actual_mtow_kg: float, tolerance: float = MTOW_TOLERANCE) -> bool:
    """True when the discrete-hardware MTOW is within ±tolerance of the sized MTOW."""
    sized: float = _require_positive(sized_mtow_kg, "sized_mtow_kg")
    actual: float = _require_positive(actual_mtow_kg, "actual_mtow_kg")
    return abs(actual - sized) / sized <= tolerance

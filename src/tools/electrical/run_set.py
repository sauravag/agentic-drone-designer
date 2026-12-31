"""The aircraft's wire runs, shared by sizing's wiring estimate and the routed wiring (rulings T5-1, T5-5..T5-10): the
same topology, currents, gauges, connectors and mass per metre; only the end positions differ (nominal pod stations
in sizing, packed positions in CAD), so estimate and routing differ by geometry only.

Topology (ruling T5-5), from a power-distribution node AT THE BATTERY for every design:
- A pack within the power module's rating (<= 14S with the catalogue modules): the module sits in-line at the
  battery (the node is the module); battery lead battery -> power_module; ESC, lift and generator feeds and the
  bus-fed loads (datalink, companion computer, payload) run from it at the pack voltage - a bus-fed load only inside
  its sourced input range, else through a builder-supplied regulated rail (`supply_rails`, ruling F-1); the module's
  cable runs to the flight controller's power port for its interface (supply and battery sense, ruling F-2).
- A pack above it (an HV hybrid bus): no power module on the HV bus. Battery lead battery -> power_distribution (the
  node); the HV feeds run from it; the avionics take a builder-supplied DC-DC from the node (row labelled, price not
  found) to an LV avionics bus (LV_AVIONICS_BUS_V, an estimate) through the power module, which senses only that LV
  bus; HV pack sensing is builder-supplied (ruling R2).
- Signal: flight controller -> GPS, pitot (airspeed sensor fitted), receiver (5 V rail, Pixhawk DS-009), a data
  harness to each bus-fed load, an ESC signal lead per motor and a lead per servo.

Currents (rulings T5-6, T5-11): each run is gauged on its continuous current, the largest over the sustained points
(ESC feeds: the propulsor's electrical power; battery lead: every propulsor at once plus the hotel load, less a hybrid's
generator share, as `avionics_set.matched_bus`), against the derated rating; each transient point (no longer than
the ESC burst window, `is_transient`) is checked by adiabatic copper heating instead (`ampacity.transient_ok`); the
peak over every point sets the connector's burst check and the peak voltage drop. A gauge also
meets the connector's rated wire (T5-7), the voltage-drop limits (T5-9) and, above SELV, the insulation floor
(T5-10); the lightest gauge meeting all of them is used, else WiringError (strict) or the largest gauge (an
intermediate pass, T3-7).
"""

from dataclasses import dataclass, field, replace
from typing import Final, Literal, Mapping, NamedTuple, Optional, Sequence

from src.schemas.avionics_catalog import FC_POWER_PORT
from src.schemas.avionics_set import AvionicsSet
from src.schemas.propulsion import PropulsionMatch, PropulsorRole
from src.tools.database.packs import charged_voltage_v, loaded_min_voltage_v
from src.tools.database.seed_data import catalog_rows
from src.tools.electrical.ampacity import (AMPACITY_NOTE, AWG_TABLE, CONTINUOUS_DROP_LIMIT, HV_MIN_AWG,
                                           MAX_PARALLEL_PAIRS, PASS0_RUN_CURRENT_A, PEAK_DROP_LIMIT, SELV_LIMIT_V,
                                           SIGNAL_GAUGE, Gauge, WiringError, check_insulation, connector_for, derated_ampacity_a,
                                           THINNEST_LISTED_AWG, mass_is_estimate, transient_ok)
from src.tools.electrical.avionics_set import PASS0_BUS_VOLTAGE_V, battery_points, generator_share_w, is_transient
from src.tools.electrical.supply_rails import (MASS_NOTE, RAIL_IN_NOTE, UNKNOWN, SupplyRange, is_regulator, out_note,
                                               rail_voltage, reason, regulator_mass_kg, regulator_name, supply_of)
from src.tools.propulsion.match_search import ESC_BURST_DURATION_S

Vec3 = tuple[float, float, float]
RunKind = Literal["power", "feed", "signal"]
ConnectorKind = Literal["class", "jst_gh", "servo", "pm_cable"]

AVIONICS_RAIL_V: Final[float] = 5.0  # Pixhawk DS-009 peripheral supply; servo leads taken at the same rail
# HV designs: the DC-DC's LV avionics bus, taken as a 6S-class bus (the pass-0 bus) - an estimate; the builder picks
# an output within every LV part's input rating.
LV_AVIONICS_BUS_V: Final[float] = PASS0_BUS_VOLTAGE_V
CONDUCTORS_PER_POWER_RUN: Final[int] = 2  # + and -
CONDUCTORS_PER_SERVO_LEAD: Final[int] = 3  # signal, + and - (ESC leads alike)
CONDUCTORS_PER_HARNESS: Final[int] = 4  # e.g. CAN / I2C / UART pairs with power
AILERON_SERVO_SPAN_FRACTION: Final[float] = 0.5  # aileron servos at mid semi-span
BATTERY: Final[str] = "battery"
POWER_MODULE: Final[str] = "power_module"
DISTRIBUTION: Final[str] = "power_distribution"
DC_DC: Final[str] = "dc_dc_converter"
FLIGHT_CONTROLLER: Final[str] = "flight_controller"
CRUISE_MOTOR: Final[str] = "cruise_motor"
FC_RAIL_ROLES: Final[dict[str, str]] = {"gps": "gps", "airspeed": "pitot", "receiver": "rc_receiver"}  # role -> part
BUS_FED_ROLES: Final[dict[str, str]] = {"telemetry": "telemetry", "companion_computer": "companion_computer"}
JST_GH: Final[str] = "JST-GH (Pixhawk DS-009)"
SERVO_PLUG: Final[str] = "servo plug (3-pin 2.54 mm)"
PM_CABLE: Final[str] = "power-module cable (supplied with the module)"
INLINE_NOTE: Final[str] = "power module in-line at the battery (the distribution node)"
HV_NODE_NOTE: Final[str] = ("distribution node at the battery; no power module on the HV bus - HV voltage/current "
                            "sensing builder-supplied, price not found (R2)")
# A pack within SELV but above every catalogue module's voltage (ruling R2's case, not an HV bus).
OVER_VOLTAGE_NODE_NOTE: Final[str] = ("distribution node at the battery; no COTS power module covers the "
                                      "{voltage:.1f} V pack - voltage/current sensing builder-supplied, price not "
                                      "found (R2)")
# Ruling T5-12: no catalogue module carries the battery current (T3-8): a builder-supplied sensor takes the lead.
SENSOR_NOTE: Final[str] = ("builder-supplied current sensor >= {current:.0f} A (e.g. hall-effect), price not found "
                           "(T3-8); the power module stays for voltage sensing and the avionics supply only")
CURRENT_SENSOR: Final[str] = "current_sensor"
DC_DC_NOTE: Final[str] = ("DC-DC converter pack -> LV avionics bus, builder supplies, rated >= {voltage:.0f} V in, "
                          "price not found; mounted beside the power module; its mass is not booked (no sourced "
                          "figure for an HV-input converter; small against an HV design's MTOW)")
LV_BUS_NOTE: Final[str] = "LV avionics bus {voltage:.1f} V (estimate: builder sets the DC-DC output)"
ESC_NOTE: Final[str] = "DC pair to the ESC mounted at the motor"
PM_FC_NOTE: Final[str] = "controller supply and battery voltage/current sense"
PM_FC_HV_NOTE: Final[str] = "controller supply and LV-bus sense (pack sensing builder-supplied, R2)"
PM_FC_SENSOR_NOTE: Final[str] = ("controller supply and battery voltage sense (battery current: the builder-supplied "
                                 "sensor, T5-12)")
MODULE_FEED_NOTE: Final[str] = "avionics and payload supply through the power module (within its rating, T5-12)"
BYPASS_NOTE: Final[str] = ("fed straight from the {source}, bypassing the power module: through it the supply would "
                           "exceed its {rating:g} A rating (as T5-12/T3-8)")
ESC_SIGNAL_NOTE: Final[str] = "ESC signal lead: signal only (the ESC is powered from its DC feed)"
SERVO_NOTE: Final[str] = "servo not yet named (control-hardware phase)"
DATA_NOTE: Final[str] = "data only (fed from the bus)"
ESTIMATE_NOTE: Final[str] = "mass per metre is an estimate (no datasheet row for this gauge)"
UPPER_BOUND_NOTE: Final[str] = "mass per metre is an upper bound (24 AWG figure; no 26 AWG datasheet row found)"
PASS0_NOTE: Final[str] = "pass-0 estimate (no matched set)"
PARALLEL_NOTE: Final[str] = "{pairs} parallel pairs (no single gauge carries the run)"


@dataclass(frozen=True)
class Bus:
    charged_v: float  # what connectors and insulation are rated for (the table's voltage)
    loaded_v: float  # end-of-reserve: the lowest voltage, so the highest current

    @property
    def is_hv(self) -> bool:
        return self.charged_v > SELV_LIMIT_V


@dataclass(frozen=True)
class RunInputs:
    """What the run set depends on besides geometry: the lift motors' and the control servos' names."""

    match: Optional[PropulsionMatch]
    avionics: AvionicsSet
    payload_power_w: float
    is_hybrid: bool
    lift_names: tuple[str, ...]
    servo_names: tuple[str, ...]
    payload_supply: SupplyRange = UNKNOWN  # the payload's input range (ruling F-1); unknown takes a regulated rail
    servo_outputs: Mapping[str, int] = field(default_factory=dict)  # by servo, the controller's output, where known


@dataclass(frozen=True)
class Load:
    """A run before geometry. `current_a` None: a signal lead whose draw is not modelled."""

    from_part: str
    to_part: str
    kind: RunKind
    voltage_v: float  # rating voltage (charged), shown in the table
    basis_v: float  # the voltage-drop basis (loaded)
    current_a: Optional[float]  # continuous: the largest over the sustained points
    peak_a: Optional[float]  # the largest over every point (connector burst, peak voltage drop)
    conductors: int
    connector: ConnectorKind
    note: str = ""
    transients: tuple[float, ...] = ()  # currents of the transient points (adiabatic check, T5-11)
    device_kg: float = 0.0  # a device booked with the run: a regulated rail's regulator (ruling F-1, estimate)


@dataclass(frozen=True)
class WireRun:
    """One run of the connection table: a load with its route, gauge, connector and mass."""

    from_part: str
    to_part: str
    voltage_v: float
    current_a: Optional[float]
    peak_a: Optional[float]
    gauge_awg: int
    length_m: float
    connector: str
    mass_kg: float
    conductors: int
    kind: RunKind
    drop_pct: Optional[float]  # continuous voltage drop, % of the loaded voltage
    note: str
    path_m: tuple[Vec3, ...]  # the route's corners, source first
    device_kg: float = 0.0  # of `mass_kg`, a device booked with the run (a regulated rail's regulator, ruling F-1)


# ------------------------------------------------------------------------------------------ bus ---
def bus(match: Optional[PropulsionMatch]) -> Bus:
    """The pack's charged and loaded voltage (pass 0: PASS0_BUS_VOLTAGE_V for both)."""
    if match is None:
        return Bus(PASS0_BUS_VOLTAGE_V, PASS0_BUS_VOLTAGE_V)
    cell = next((c for c in catalog_rows("cells") if c.name == match.cell_name), None)
    if cell is None:
        raise WiringError(f"matched cell {match.cell_name!r} is not in the cells catalogue")
    return Bus(charged_voltage_v(cell, match.series), loaded_min_voltage_v(cell.chemistry, match.series))


def pm_inline(pack: Bus, avionics: AvionicsSet) -> bool:
    """The power module is in-line at the battery when the pack is within its rating (ruling T5-5)."""
    return pack.charged_v <= avionics.power_module.max_voltage_v


def node_name(pack: Bus, avionics: AvionicsSet, battery_a: float = 0.0) -> str:
    """The distribution node at the battery: the in-line power module; a builder-supplied current sensor when no
    catalogue module carries the battery current (T5-12); a plain node on a pack above the module's voltage."""
    if not pm_inline(pack, avionics):
        return DISTRIBUTION
    return CURRENT_SENSOR if battery_a > avionics.power_module.max_current_a else POWER_MODULE


def _node_note(node: str, pack: Bus, battery_a: float) -> str:
    if node == POWER_MODULE:
        return INLINE_NOTE
    if node == CURRENT_SENSOR:
        return SENSOR_NOTE.format(current=battery_a)
    return HV_NODE_NOTE if pack.is_hv else OVER_VOLTAGE_NODE_NOTE.format(voltage=pack.charged_v)


def servo_names(name: str, control: str, is_symmetric: bool, each_half: bool = False) -> tuple[str, ...]:
    """One servo per surface; two for a symmetric pair of moving panels (V-tail ruddervators, twin rudders). An
    elevator's halves share one unless `each_half`: nothing in a kit joins them, so a flat pod's aircraft has two."""
    if is_symmetric and (each_half or control != "elevator"):
        return (f"{name}_servo_left", f"{name}_servo_right")
    return (f"{name}_servo",)


AILERON_SERVOS: Final[tuple[str, str]] = ("aileron_servo_right", "aileron_servo_left")


# ---------------------------------------------------------------------------------------- loads ---
class Currents(NamedTuple):
    """A run's continuous current (sustained points), its peak (every point) and its transient points' currents."""

    continuous: float
    peak: float
    transients: tuple[float, ...] = ()


def _split(currents: Sequence[tuple[float, bool]]) -> Currents:
    """Currents from (amps, is transient) pairs."""
    sustained = [a for a, transient in currents if not transient]
    peak: float = max((a for a, _ in currents), default=0.0)
    return Currents(max(sustained, default=peak), peak, tuple(a for a, transient in currents if transient))


def _role_currents(match: Optional[PropulsionMatch], role: PropulsorRole, pack: Bus) -> Currents:
    """One propulsor's ESC-feed currents."""
    if match is None:
        return Currents(PASS0_RUN_CURRENT_A, PASS0_RUN_CURRENT_A)
    return _split([(p.electrical_power_w / pack.loaded_v, is_transient(p.flight_point, p.duration_s))
                   for p in match.operating_points if p.propulsor == role])


def _battery_currents(inputs: RunInputs, pack: Bus, generator_w: float) -> Currents:
    """Battery-lead currents: `avionics_set.battery_points` (the power module's basis too, M5) on the loaded voltage;
    pass 0: one pass-0 feed per motor."""
    match, lifts = inputs.match, len(inputs.lift_names)
    if match is None:
        return Currents(PASS0_RUN_CURRENT_A * (1 + lifts), PASS0_RUN_CURRENT_A * (1 + lifts))
    hotel: float = inputs.avionics.power_w + inputs.payload_power_w
    return _split([(w / pack.loaded_v, transient) for w, transient in battery_points(match, hotel, lifts, generator_w)])


def _generator_w(inputs: RunInputs) -> float:
    """The generator share at sizing's typical-draw hotel (`generator_share_w`, M5)."""
    typical: float = inputs.avionics.energy_power_w + inputs.payload_power_w
    return generator_share_w(inputs.match, typical) if inputs.is_hybrid and inputs.match is not None else 0.0


def _power_loads(inputs: RunInputs, pack: Bus, node: str, battery: Currents) -> list[Load]:
    """Battery lead, ESC feeds and a hybrid's generator lead, each a +/- pair."""
    match = inputs.match
    generator_w: float = _generator_w(inputs)
    note: str = _node_note(node, pack, battery.continuous)
    loads = [(BATTERY, node, battery, note if match else f"{note}; {PASS0_NOTE}"),
             (node, CRUISE_MOTOR, _role_currents(match, "cruise", pack), ESC_NOTE),
             *((node, name, _role_currents(match, "lift", pack), ESC_NOTE) for name in inputs.lift_names)]
    if generator_w > 0.0:
        amps: float = generator_w / pack.loaded_v
        loads.append(("generator", node, Currents(amps, amps), "generator output (sized share)"))
    return [Load(a, b, "power", pack.charged_v, pack.loaded_v, c.continuous, c.peak, CONDUCTORS_PER_POWER_RUN,
                 "class", text, c.transients) for a, b, c, text in loads]


def _bus_fed(inputs: RunInputs, draw: Mapping[str, float]) -> list[tuple[str, float]]:
    """(part, watts) of the bus-fed loads."""
    loads = [(part, draw[role]) for role, part in BUS_FED_ROLES.items() if role in draw]
    return loads + ([("payload", inputs.payload_power_w)] if inputs.payload_power_w > 0.0 else [])


def _feed(start: str, part: str, watts: float, volts: float, basis_v: float, note: str = "") -> Load:
    return Load(start, part, "feed", volts, basis_v, watts / basis_v, watts / basis_v, CONDUCTORS_PER_POWER_RUN,
                "class", note)


def _module_split(fed: Sequence[tuple[str, float]], total_w: float, volts: float,
                  rating_a: float) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
    """(through the module, bypassing it): the bus-fed loads leave the module's supply, largest first, until the
    current it carries (`total_w` less the bypassed loads, at `volts`) is within its rating."""
    through, bypass = list(fed), []
    for part, watts in sorted(fed, key=lambda item: -item[1]):
        if (total_w - sum(w for _, w in bypass)) / volts <= rating_a:
            break
        through.remove((part, watts))
        bypass.append((part, watts))
    return through, bypass


def _supplied_feeds(source: str, fed: Sequence[tuple[str, float]], total_w: float, volts: float, basis_v: float,
                    rating_a: float, note: str = "") -> list[Load]:
    """The module's supply from `source` and its bus-fed loads; any load that would carry the module past its
    current rating is fed straight from `source` instead (review round 4, as T5-12/T3-8), noted."""
    through, bypass = _module_split(fed, total_w, volts, rating_a)
    module_w: float = total_w - sum(w for _, w in bypass)
    bypass_note: str = BYPASS_NOTE.format(source=source, rating=rating_a)
    return [_feed(source, POWER_MODULE, module_w, volts, basis_v, note or MODULE_FEED_NOTE),
            *(_feed(POWER_MODULE, part, w, volts, basis_v, note) for part, w in through),
            *(_feed(source, part, w, volts, basis_v, "; ".join(n for n in (note, bypass_note) if n))
              for part, w in bypass)]


def _feed_loads(inputs: RunInputs, pack: Bus, node: str, draw: Mapping[str, float]) -> list[Load]:
    """The bus-fed loads: taps of the in-line module (its current is the battery lead's, held to its rating by
    T5-12), or through the module from the current-sensor node (T5-12) or (above its voltage) from the DC-DC's LV
    avionics bus; a load that would carry the module past its current rating bypasses it."""
    fed = _bus_fed(inputs, draw)
    lv_w: float = inputs.avionics.power_w + inputs.payload_power_w
    rating: float = inputs.avionics.power_module.max_current_a
    if node == POWER_MODULE:
        return [_feed(POWER_MODULE, part, w, pack.charged_v, pack.loaded_v) for part, w in fed]
    if node == CURRENT_SENSOR:
        return _supplied_feeds(node, fed, lv_w, pack.charged_v, pack.loaded_v, rating)
    lv_v, lv_note = LV_AVIONICS_BUS_V, LV_BUS_NOTE.format(voltage=LV_AVIONICS_BUS_V)
    return [_feed(node, DC_DC, lv_w, pack.charged_v, pack.loaded_v, DC_DC_NOTE.format(voltage=pack.charged_v)),
            *_supplied_feeds(DC_DC, fed, lv_w, lv_v, lv_v, rating, lv_note)]


def _fc_port(avionics: AvionicsSet) -> str:
    """The controller port the power module plugs into (ruling F-2); a record saved without the controller id says
    only the module's interface."""
    module = avionics.power_module
    port: Optional[str] = (FC_POWER_PORT.get((avionics.flight_controller_id, module.interface))
                           if avionics.flight_controller_id is not None else None)
    return f"to the flight controller's {port}" if port else f"{module.interface} power monitor"


def _supplies(inputs: RunInputs) -> dict[str, SupplyRange]:
    """Each bus-fed part's input range (ruling F-1)."""
    avionics = inputs.avionics
    return {"telemetry": supply_of(avionics.telemetry), "companion_computer": supply_of(avionics.companion_computer),
            "payload": inputs.payload_supply}


def _rail(load: Load, supply: SupplyRange) -> tuple[Load, Load]:
    """(source -> regulator, regulator -> part) for a load whose range does not take its feed (ruling F-1)."""
    watts: float = (load.current_a or 0.0) * load.basis_v
    rail_v: float = rail_voltage(supply)
    regulator: str = regulator_name(load.to_part)
    why: str = RAIL_IN_NOTE.format(part=load.to_part, volts=load.voltage_v,
                                   reason=reason(supply, load.basis_v, load.voltage_v))
    feed_in = replace(load, to_part=regulator, note="; ".join(n for n in (load.note, why) if n),
                      device_kg=regulator_mass_kg(watts))
    return feed_in, _feed(regulator, load.to_part, watts, rail_v, rail_v, out_note(supply, rail_v))


def _regulate(loads: Sequence[Load], supplies: Mapping[str, SupplyRange]) -> list[Load]:
    """Every feed to a bus-fed part outside (or without) a known input range goes through a regulated rail."""
    out: list[Load] = []
    for load in loads:
        supply: Optional[SupplyRange] = supplies.get(load.to_part) if load.kind == "feed" else None
        if supply is None or supply.accepts(load.basis_v, load.voltage_v):
            out.append(load)
        else:
            out.extend(_rail(load, supply))
    return out


def _servo_note(name: str, outputs: Mapping[str, int]) -> str:
    return f"output {outputs[name]}; {SERVO_NOTE}" if name in outputs else SERVO_NOTE


def _signal_loads(inputs: RunInputs, node: str, draw: Mapping[str, float]) -> list[Load]:
    """The module's cable to the controller, its rail-fed parts, data harnesses, ESC signal leads and servo leads."""
    rail = [(part, draw[role] / AVIONICS_RAIL_V) for role, part in FC_RAIL_ROLES.items() if role in draw]
    fc_a: float = draw["flight_controller"] / AVIONICS_RAIL_V + sum(amps for _, amps in rail)
    v = AVIONICS_RAIL_V

    def lead(to: str, amps: Optional[float], kind: ConnectorKind, conductors: int, note: str = "") -> Load:
        return Load(FLIGHT_CONTROLLER, to, "signal", v, v, amps, amps, conductors, kind, note)

    pm_note: str = f"{_fc_port(inputs.avionics)}: " + {POWER_MODULE: PM_FC_NOTE,
                                                       CURRENT_SENSOR: PM_FC_SENSOR_NOTE}.get(node, PM_FC_HV_NOTE)
    return [Load(POWER_MODULE, FLIGHT_CONTROLLER, "signal", v, v, fc_a, fc_a, CONDUCTORS_PER_HARNESS, "pm_cable",
                 pm_note),
            *(lead(part, amps, "jst_gh", CONDUCTORS_PER_HARNESS) for part, amps in rail),
            *(lead(part, None, "jst_gh", CONDUCTORS_PER_HARNESS, DATA_NOTE) for part, _ in _bus_fed(inputs, draw)),
            *(lead(name, None, "servo", CONDUCTORS_PER_SERVO_LEAD, ESC_SIGNAL_NOTE)
              for name in (CRUISE_MOTOR, *inputs.lift_names)),
            *(lead(name, None, "servo", CONDUCTORS_PER_SERVO_LEAD, _servo_note(name, inputs.servo_outputs))
              for name in inputs.servo_names)]


def run_loads(inputs: RunInputs, strict: bool = True) -> tuple[Bus, tuple[Load, ...]]:
    """The pack and every load of the aircraft (module docstring). `strict`: refuse a bus above the wire's insulation
    (the settled pass, T3-7)."""
    pack = bus(inputs.match)
    if strict:
        check_insulation(pack.charged_v)
    battery = _battery_currents(inputs, pack, _generator_w(inputs))
    node = node_name(pack, inputs.avionics, battery.continuous)
    draw = {line.role: line.power_w for line in inputs.avionics.power_lines()}
    feeds = _regulate(_feed_loads(inputs, pack, node, draw), _supplies(inputs))
    return pack, (*_power_loads(inputs, pack, node, battery), *feeds, *_signal_loads(inputs, node, draw))


# ---------------------------------------------------------------------------------------- sizing ---
def _connector(load: Load) -> tuple[str, Optional[int]]:
    if load.connector == "class":
        chosen = connector_for(load.current_a or 0.0, load.peak_a or 0.0, load.voltage_v)
        return chosen.text, chosen.min_awg
    return {"jst_gh": JST_GH, "servo": SERVO_PLUG, "pm_cable": PM_CABLE}[load.connector], None


def _drop(load: Load, gauge: Gauge, length_m: float, amps: Optional[float], parallel: int = 1) -> float:
    """Voltage drop on the supply-and-return loop (`parallel` pairs share the current), as a fraction of the drop
    basis."""
    return 0.0 if amps is None else amps / parallel * gauge.ohm_per_m * 2.0 * length_m / load.basis_v


def _meets(load: Load, gauge: Gauge, length_m: float, min_awg: Optional[int], parallel: int) -> bool:
    """Continuous current within the derated rating, each transient within the insulation limit adiabatically over
    the burst window (T5-11), the rated-wire and HV floors and the voltage-drop limits."""
    wires: int = load.conductors * parallel
    rating: float = parallel * derated_ampacity_a(gauge, wires)
    floors = [a for a in (min_awg, HV_MIN_AWG if load.voltage_v > SELV_LIMIT_V else None) if a is not None]
    continuous: float = (load.current_a or 0.0) / parallel
    return (rating >= (load.current_a or 0.0)
            and all(transient_ok(gauge, wires, continuous, amps / parallel, ESC_BURST_DURATION_S)
                    for amps in load.transients)
            and all(gauge.awg <= a for a in floors)
            and _drop(load, gauge, length_m, load.current_a, parallel) <= CONTINUOUS_DROP_LIMIT
            and _drop(load, gauge, length_m, load.peak_a, parallel) <= PEAK_DROP_LIMIT)


def _gauge(load: Load, length_m: float, min_awg: Optional[int], strict: bool) -> tuple[Gauge, int]:
    """(gauge, parallel pairs): the lightest gauge meeting ampacity (continuous and peak), the connector's rated wire,
    the HV floor and the voltage-drop limits, as one pair or - when no single gauge does - the fewest parallel pairs
    of a power or feed run (MAX_PARALLEL_PAIRS); a signal lead without a modelled current takes the signal gauge."""
    if load.current_a is None:
        return SIGNAL_GAUGE, 1
    splits = range(1, (MAX_PARALLEL_PAIRS if load.kind != "signal" else 1) + 1)
    found = next(((g, n) for n in splits for g in AWG_TABLE if _meets(load, g, length_m, min_awg, n)), None)
    if found is not None:
        return found
    if not strict:
        return AWG_TABLE[-1], splits[-1]
    raise WiringError(
        f"A {load.current_a:.0f} A wire run ({load.from_part} -> {load.to_part}, {load.peak_a or 0.0:.0f} A peak, "
        f"{length_m:.2f} m at {load.basis_v:.1f} V) exceeds every gauge in the ampacity table within the "
        f"{CONTINUOUS_DROP_LIMIT:.0%}/{PEAK_DROP_LIMIT:.0%} voltage-drop limits: split the run or raise the pack "
        "voltage")


def _mass_note(gauge: Gauge) -> str:
    if not mass_is_estimate(gauge):
        return ""
    return UPPER_BOUND_NOTE if gauge.awg > THINNEST_LISTED_AWG else ESTIMATE_NOTE


def size_run(load: Load, path: Sequence[Vec3], strict: bool = True) -> WireRun:
    """The load on its route: length, gauge, connector, mass, drop."""
    length: float = sum(sum(abs(p - q) for p, q in zip(s, e)) for s, e in zip(path, path[1:]))
    connector, min_awg = _connector(load)
    gauge, parallel = _gauge(load, length, min_awg, strict)
    notes = [n for n in (load.note, PARALLEL_NOTE.format(pairs=parallel) if parallel > 1 else "",
                         AMPACITY_NOTE if load.kind != "signal" else "",
                         _mass_note(gauge), MASS_NOTE if load.device_kg > 0.0 else "") if n]
    drop: Optional[float] = (None if load.current_a is None
                             else 100.0 * _drop(load, gauge, length, load.current_a, parallel))
    conductors: int = load.conductors * parallel
    return WireRun(load.from_part, load.to_part, load.voltage_v, load.current_a, load.peak_a, gauge.awg, length,
                   connector, length * conductors * gauge.mass_kg_per_m + load.device_kg, conductors, load.kind, drop,
                   "; ".join(notes), tuple(path), load.device_kg)


def route_path(a: Sequence[float], b: Sequence[float]) -> tuple[Vec3, ...]:
    """Along x (the fuselage), then y (wing or boom), then z."""
    return ((a[0], a[1], a[2]), (b[0], a[1], a[2]), (b[0], b[1], a[2]), (b[0], b[1], b[2]))


def wire_runs(inputs: RunInputs, positions: Mapping[str, Vec3], strict: bool = True) -> tuple[WireRun, ...]:
    """Every run between `positions` (each end part's point). Raises WiringError for a missing end part."""
    _, loads = run_loads(inputs, strict)
    positions = {**positions, **{ld.to_part: positions[ld.from_part] for ld in loads
                                 if is_regulator(ld.to_part) and ld.from_part in positions}}
    missing = sorted({end for load in loads for end in (load.from_part, load.to_part)} - set(positions))
    if missing:
        raise WiringError(f"cannot route the wiring: no position for {', '.join(missing)}")
    return tuple(size_run(load, route_path(positions[load.from_part], positions[load.to_part]), strict)
                 for load in loads)

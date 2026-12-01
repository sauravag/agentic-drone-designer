"""Wire gauges, ampacity, mass per metre, voltage drop and connectors by current class (spec 7.3), shared by sizing's
wiring estimate and the routed wiring (ruling T5-1: one basis). Sources (retrieved 2026-12-01;
docs/research/2026-12-01-avionics-parts.md, "Wiring and connectors"):

- Ampacity: the PowerStream "chassis wiring" column, https://www.powerstream.com/Wire_Size.htm . PowerStream rates it
  for a single conductor in free air, not in a bundle, so every run is derated by the MIL-W-5088L bundle-derating
  table (page 48; 100 % bundle loading, by the conductors of the run: 2 wires 0.825, 3 wires 0.725, 4 wires 0.66 ...
  8 wires 0.5125;
  read from the transcription https://gist.github.com/depwl9992/470aff7caf69c9c7cd7da511ebd24052 of the spec's
  figure 4, a curve image in the original: https://everyspec.com/MIL-SPECS/MIL-SPECS-MIL-W/MIL-W-5088L_11283/ ;
  the transcription matches both worked examples in the original's 6.7, pp. 39-40: 12 wires at 100 % -> 0.43,
  35 wires at 20 % -> 0.52; the 2-8 wire values themselves are not printed in the text, so they stay an estimate).
  Mixing a hobby single-wire basis with the military derate is an estimate, labelled (AMPACITY_NOTE).
- Transients (ruling T5-11): a point no longer than the ESC burst window (match_search.ESC_BURST_DURATION_S, the
  rule phase 1 uses for ESC bursts) is checked by adiabatic copper heating over that window, not the continuous
  rating: dT = J^2 rho t / (c gamma), J = I / A, from the conductor's continuous operating temperature, against the
  silicone insulation's 200 degC rating (HELUKABEL UL 3135 datasheet: -60 to +200 degC). Constants: copper
  resistivity 1.724e-8 ohm m at 20 degC with temperature coefficient 0.00393 /K (IEC 60028), taken at the 200 degC
  limit (conservative); specific heat 385 J/(kg K) and density 8960 kg/m^3 (CRC Handbook of Chemistry and Physics,
  copper). Continuous operating temperature model (an estimate): WIRE_AMBIENT_C plus a rise that scales with the square
  of the continuous current (resistive heating against a fixed convective conductance), RATED_RISE_C at the derated
  rating - the < 60 degC rise criterion of the AMASS/Holybro continuous ratings below. The window, not the point's own
  duration (0 s for the installed-peak hover point), is the heating time: the longest a transient may last.
- Mass per metre: HELUKABEL silicone single core UL Style 3135, tinned, 600 V, 200 degC datasheet (06.09.2021),
  https://assets-cdn.helukabel.com/suppliers/Helukabel/documents/db/HELUKABEL_M47021_EN_GB.pdf : total weight
  6.3/9.2/12.3/15.5/21.0/29.7/43.2 kg/km for 24/22/20/18/16/14/12 AWG. Heavier gauges: the copper times that
  datasheet's 12 AWG total-to-copper ratio (43.2 / 32.6), an estimate. 26 AWG (the signal gauge): no sourced figure
  (none found for thin silicone or JST-GH harness wire), so the 24 AWG figure is used as an upper bound, labelled an
  estimate (`mass_is_estimate`).
- Insulation voltage: the same datasheet's UL (AWM) 600 V nominal voltage, for its 24-12 AWG rows: a run above
  SELV_LIMIT_V never uses a gauge thinner than 24 AWG (HV_MIN_AWG, ruling T5-10); a bus above 600 V is refused.
- Voltage drop: copper at 1.724e-8 ohm m (IEC 60028 standard annealed copper, 20 degC), on the supply-and-return loop;
  limits 3 % continuous and 5 % at peak of the end-of-reserve voltage (ruling T5-9), the NEC 210.19(A) informational
  note's 3 % branch / 5 % total practice (NFPA 70), adopted as an estimate for aircraft DC wiring.
- Connectors, continuous and 1-minute burst current with the wire they are rated on (a minimum gauge, ruling T5-7):
  XT60 30/60 A (12 AWG), XT90 45/90 A (10 AWG), AS150 75/150 A (8 AWG), AS300 150/300 A (6 AWG), 4 h / 1 min at under
  60 degC rise: Holybro "Connector & Wire Rating" (citing the genuine AMASS table),
  https://docs.holybro.com/power-module-and-pdb/power-module/connector-and-wire-rating ; XT30 15 A rated, 30 A
  momentary (18 AWG): AMASS data sheets as quoted by Unmanned Tech,
  https://www.unmannedtechshop.co.uk/blogs/knowledge-base/fpv-drone-battery-connector-guide-xt30-xt60-xt90-ratings .
- High voltage: these hobby connectors are not touch-protected. Above ISO 6469-3's voltage class A (60 V DC) a bus
  needs touch-protected (class B) connectors, which the catalogue does not hold: `connector_for` names the rating the
  builder must buy instead of an unsafe XT/AS part (as ruling R2 does for the power module).
"""

import logging
from typing import Final, NamedTuple, Optional

from src.tools.sizing.errors import SizingDivergenceError

logger: logging.Logger = logging.getLogger(__name__)

COPPER_DENSITY_KG_M3: Final[float] = 8_960.0
COPPER_RESISTIVITY_OHM_M: Final[float] = 1.724e-8  # 20 degC
COPPER_TEMP_COEFF_PER_K: Final[float] = 0.00393
COPPER_SPECIFIC_HEAT_J_KG_K: Final[float] = 385.0
RESISTIVITY_REFERENCE_C: Final[float] = 20.0
WIRE_INSULATION_TEMP_C: Final[float] = 200.0  # HELUKABEL UL 3135 silicone
WIRE_AMBIENT_C: Final[float] = 40.0  # estimate: a hot day inside the pod
RATED_RISE_C: Final[float] = 60.0  # rise at the derated continuous rating (the AMASS/Holybro < 60 degC criterion)
MM2_TO_M2: Final[float] = 1e-6
KG_PER_KM_TO_KG_PER_M: Final[float] = 1e-3
SIGNAL_AWG: Final[int] = 26
PASS0_RUN_CURRENT_A: Final[float] = 30.0  # pass-0 estimate (no matched set): every ESC feed gauged for 30 A


class Gauge(NamedTuple):
    awg: int  # 0 is 1/0, -1 is 2/0 and so on
    area_mm2: float
    ampacity_a: float  # free-air chassis rating (single conductor)

    @property
    def mass_kg_per_m(self) -> float:
        """Silicone single-core mass per metre (module docstring), one basis for sizing and routing."""
        return routed_mass_kg_per_m(self)

    @property
    def ohm_per_m(self) -> float:
        return COPPER_RESISTIVITY_OHM_M / (self.area_mm2 * MM2_TO_M2)


# Copper AWG cross-sections and the PowerStream chassis-wiring ampacity; ascending current.
AWG_TABLE: Final[tuple[Gauge, ...]] = (
    Gauge(26, 0.129, 2.2), Gauge(22, 0.326, 7.0), Gauge(20, 0.518, 11.0), Gauge(18, 0.823, 16.0),
    Gauge(16, 1.31, 22.0), Gauge(14, 2.08, 32.0), Gauge(12, 3.31, 41.0), Gauge(10, 5.26, 55.0),
    Gauge(8, 8.37, 73.0), Gauge(6, 13.3, 101.0), Gauge(4, 21.2, 135.0), Gauge(2, 33.6, 181.0),
    Gauge(1, 42.4, 211.0), Gauge(0, 53.5, 245.0), Gauge(-1, 67.4, 283.0), Gauge(-2, 85.0, 328.0),
    Gauge(-3, 107.0, 380.0),
)
SIGNAL_GAUGE: Final[Gauge] = next(g for g in AWG_TABLE if g.awg == SIGNAL_AWG)
GAUGE_BY_AWG: Final[dict[int, Gauge]] = {g.awg: g for g in AWG_TABLE}

# MIL-W-5088L bundle derating at 100 % bundle loading, by wires in the run (one run = one bundle; estimate).
BUNDLE_DERATE: Final[dict[int, float]] = {1: 1.0, 2: 0.825, 3: 0.725, 4: 0.66, 5: 0.61, 6: 0.5725, 7: 0.54,
                                          8: 0.5125}
# A pair no single gauge carries is split into up to this many parallel pairs (one bundle: derated by every wire).
MAX_PARALLEL_PAIRS: Final[int] = 4
AMPACITY_NOTE: Final[str] = ("ampacity: free-air chassis rating x MIL-W-5088L bundle derate (estimate); transients "
                             "checked by adiabatic copper heating to the 200 degC insulation rating from a continuous "
                             "temperature of 40 degC + 60 degC x (I / I_rated)^2 (estimate)")

# HELUKABEL UL 3135 silicone single core: total weight, kg/km (= g/m), and the 12 AWG copper weight.
SILICONE_KG_PER_KM: Final[dict[int, float]] = {24: 6.3, 22: 9.2, 20: 12.3, 18: 15.5, 16: 21.0, 14: 29.7, 12: 43.2}
SILICONE_12AWG_COPPER_KG_PER_KM: Final[float] = 32.6
HEAVY_GAUGE_MASS_FACTOR: Final[float] = SILICONE_KG_PER_KM[12] / SILICONE_12AWG_COPPER_KG_PER_KM
THINNEST_LISTED_AWG: Final[int] = max(SILICONE_KG_PER_KM)
WIRE_INSULATION_RATING_V: Final[float] = 600.0
HV_MIN_AWG: Final[int] = THINNEST_LISTED_AWG  # thinnest gauge the 600 V rating is sourced for

SELV_LIMIT_V: Final[float] = 60.0  # ISO 6469-3 voltage class A, DC
CONTINUOUS_DROP_LIMIT: Final[float] = 0.03
PEAK_DROP_LIMIT: Final[float] = 0.05
HV_CONNECTOR: Final[str] = ("HV connector — builder supplies, touch-protected, rated >= {voltage:.0f} V DC / "
                            "{current:.0f} A continuous ({peak:.0f} A peak), price not found")
OVER_CURRENT_CONNECTOR: Final[str] = ("connector — builder supplies, rated >= {current:.0f} A continuous "
                                      "({peak:.0f} A peak; above every catalogue class), price not found")


class ConnectorClass(NamedTuple):
    name: str
    continuous_a: float
    burst_a: float  # 1 minute (XT30: momentary)
    rated_wire_awg: int  # the wire the rating was measured with: the run's minimum gauge


# Ascending continuous current (module docstring for the sources).
CONNECTOR_CLASSES: Final[tuple[ConnectorClass, ...]] = (
    ConnectorClass("XT30", 15.0, 30.0, 18), ConnectorClass("XT60", 30.0, 60.0, 12),
    ConnectorClass("XT90", 45.0, 90.0, 10), ConnectorClass("AS150", 75.0, 150.0, 8),
    ConnectorClass("AS300", 150.0, 300.0, 6),
)


class Connector(NamedTuple):
    text: str
    min_awg: Optional[int]  # None: no catalogue rating to follow (builder-supplied)


class WiringError(SizingDivergenceError):
    """A run no gauge in the table carries (current, voltage drop), or a bus above the wire's insulation;
    user-facing."""


def awg_text(awg: int) -> str:
    """`12`, or `2/0` for the aught sizes."""
    return str(awg) if awg > 0 else f"{1 - awg}/0"


def derated_ampacity_a(gauge: Gauge, conductors: int) -> float:
    return gauge.ampacity_a * BUNDLE_DERATE[min(conductors, max(BUNDLE_DERATE))]


def gauge_for(current_a: float, strict: bool = True, conductors: int = 1) -> Gauge:
    """The lightest gauge whose (derated) ampacity covers `current_a`. Beyond the table: WiringError, or with `strict`
    False (an intermediate sizing pass, ruling T3-7) the largest gauge, logged."""
    found: Optional[Gauge] = next((g for g in AWG_TABLE if derated_ampacity_a(g, conductors) >= current_a), None)
    if found is not None:
        return found
    top: Gauge = AWG_TABLE[-1]
    if not strict:
        logger.info("intermediate pass: a %.0f A run exceeds the ampacity table; booked at the largest gauge",
                    current_a)
        return top
    raise WiringError(f"A {current_a:.0f} A wire run exceeds every gauge in the ampacity table (largest: "
                      f"{awg_text(top.awg)} AWG, {derated_ampacity_a(top, conductors):.0f} A derated): split the run "
                      "or raise the pack voltage")


def continuous_temp_c(gauge: Gauge, conductors: int, current_a: float) -> float:
    """Conductor temperature carrying `current_a` continuously (module docstring's model; an estimate)."""
    return WIRE_AMBIENT_C + RATED_RISE_C * (current_a / derated_ampacity_a(gauge, conductors)) ** 2


def adiabatic_rise_c(gauge: Gauge, current_a: float, seconds: float) -> float:
    """Adiabatic copper temperature rise over `seconds` (no heat lost), resistivity at the insulation limit."""
    rho: float = COPPER_RESISTIVITY_OHM_M * (1.0 + COPPER_TEMP_COEFF_PER_K
                                            * (WIRE_INSULATION_TEMP_C - RESISTIVITY_REFERENCE_C))
    density: float = current_a / (gauge.area_mm2 * MM2_TO_M2)
    return density ** 2 * rho * seconds / (COPPER_SPECIFIC_HEAT_J_KG_K * COPPER_DENSITY_KG_M3)


def transient_ok(gauge: Gauge, conductors: int, continuous_a: float, transient_a: float, seconds: float) -> bool:
    """A transient of `transient_a` for `seconds`, on a conductor already at its continuous temperature, keeps the
    copper under the insulation rating (ruling T5-11; currents per conductor)."""
    start: float = continuous_temp_c(gauge, conductors, continuous_a)
    return start + adiabatic_rise_c(gauge, transient_a, seconds) <= WIRE_INSULATION_TEMP_C


def mass_is_estimate(gauge: Gauge) -> bool:
    """True when the gauge's mass per metre is not a datasheet row (heavier than 12 AWG: copper x the 12 AWG ratio;
    thinner than 24 AWG: the 24 AWG figure as an upper bound)."""
    return gauge.awg not in SILICONE_KG_PER_KM


def routed_mass_kg_per_m(gauge: Gauge) -> float:
    """Silicone single-core mass per metre (module docstring)."""
    if gauge.awg in SILICONE_KG_PER_KM:
        return SILICONE_KG_PER_KM[gauge.awg] * KG_PER_KM_TO_KG_PER_M
    if gauge.awg > THINNEST_LISTED_AWG:
        return SILICONE_KG_PER_KM[THINNEST_LISTED_AWG] * KG_PER_KM_TO_KG_PER_M
    return gauge.area_mm2 * MM2_TO_M2 * COPPER_DENSITY_KG_M3 * HEAVY_GAUGE_MASS_FACTOR


def check_insulation(bus_voltage_v: float) -> None:
    """Refuse a bus above the silicone wire's insulation rating (readable)."""
    if bus_voltage_v > WIRE_INSULATION_RATING_V:
        raise WiringError(f"the {bus_voltage_v:.0f} V bus exceeds the {WIRE_INSULATION_RATING_V:.0f} V insulation "
                          "rating of the silicone wire: lower the pack series count or specify HV cable")


def connector_for(current_a: float, peak_a: float, bus_voltage_v: float) -> Connector:
    """The lightest connector class carrying `current_a` continuously and `peak_a` within its burst rating, on a bus
    up to SELV_LIMIT_V (its rated wire is the run's minimum gauge); above SELV the HV builder-supplied row; above
    every class the builder-supplied over-current row."""
    if bus_voltage_v > SELV_LIMIT_V:
        return Connector(HV_CONNECTOR.format(voltage=bus_voltage_v, current=current_a, peak=peak_a), None)
    found = next((c for c in CONNECTOR_CLASSES if c.continuous_a >= current_a and c.burst_a >= peak_a), None)
    if found is None:
        return Connector(OVER_CURRENT_CONNECTOR.format(current=current_a, peak=peak_a), None)
    return Connector(found.name, found.rated_wire_awg)

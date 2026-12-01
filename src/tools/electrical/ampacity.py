"""Wire gauges, their ampacity and mass per metre, and connectors by current class (spec 7.3). Sources (retrieved
2026-12-01; docs/research/2026-12-01-avionics-parts.md, "Wiring and connectors"):

- Ampacity: the conservative "chassis wiring" column (single conductor in free air) of the PowerStream wire-gauge
  table, https://www.powerstream.com/Wire_Size.htm ; copper cross-sections per AWG from the same table.
- Mass per metre: HELUKABEL silicone single core UL Style 3135, tinned, 600 V, 200 degC datasheet (06.09.2021),
  https://assets-cdn.helukabel.com/suppliers/Helukabel/documents/db/HELUKABEL_M47021_EN_GB.pdf : total weight
  6.3/9.2/12.3/15.5/21.0/29.7/43.2 kg/km for 24/22/20/18/16/14/12 AWG. Heavier gauges are not listed: their mass is
  the copper times that datasheet's 12 AWG total-to-copper ratio (43.2 / 32.6), an estimate (`mass_is_estimate`).
  Thinner than 24 AWG takes the 24 AWG figure, an upper bound (also flagged).
- Insulation voltage: the same datasheet's UL (AWM) 600 V nominal voltage (WIRE_INSULATION_RATING_V).
- Connectors, continuous current with the wire they are rated on: XT60 30 A (12 AWG), XT90 45 A (10 AWG), AS150
  75 A (8 AWG), AS300 150 A (6 AWG), 4 h at under 60 degC rise: Holybro "Connector & Wire Rating" (citing the
  genuine AMASS rating table), https://docs.holybro.com/power-module-and-pdb/power-module/connector-and-wire-rating ;
  XT30 15 A (18 AWG): AMASS data sheets as quoted by Unmanned Tech,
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
# Silicone insulation and strand packing on top of the bare copper, as the sizing estimate books it: about 1.3 x the
# copper (the HELUKABEL 12 AWG row gives 43.2 / 32.6 = 1.33). The routed wiring uses the datasheet rows instead.
INSULATION_MASS_FACTOR: Final[float] = 1.3
MM2_TO_M2: Final[float] = 1e-6
KG_PER_KM_TO_KG_PER_M: Final[float] = 1e-3
SIGNAL_AWG: Final[int] = 26


class Gauge(NamedTuple):
    awg: int  # 0 is 1/0, -1 is 2/0 and so on
    area_mm2: float
    ampacity_a: float

    @property
    def mass_kg_per_m(self) -> float:
        """The sizing estimate's mass per metre: copper x INSULATION_MASS_FACTOR (the routed wiring uses
        `routed_mass_kg_per_m`)."""
        return self.area_mm2 * MM2_TO_M2 * COPPER_DENSITY_KG_M3 * INSULATION_MASS_FACTOR

    @property
    def label(self) -> str:
        """`12 AWG`, or `2/0 AWG` for the aught sizes."""
        return f"{self.awg} AWG" if self.awg > 0 else f"{1 - self.awg}/0 AWG"


# Copper AWG cross-sections and the PowerStream chassis-wiring ampacity; ascending current.
AWG_TABLE: Final[tuple[Gauge, ...]] = (
    Gauge(26, 0.129, 2.2), Gauge(22, 0.326, 7.0), Gauge(20, 0.518, 11.0), Gauge(18, 0.823, 16.0),
    Gauge(16, 1.31, 22.0), Gauge(14, 2.08, 32.0), Gauge(12, 3.31, 41.0), Gauge(10, 5.26, 55.0),
    Gauge(8, 8.37, 73.0), Gauge(6, 13.3, 101.0), Gauge(4, 21.2, 135.0), Gauge(2, 33.6, 181.0),
    Gauge(1, 42.4, 211.0), Gauge(0, 53.5, 245.0), Gauge(-1, 67.4, 283.0), Gauge(-2, 85.0, 328.0),
    Gauge(-3, 107.0, 380.0),
)
SIGNAL_GAUGE: Final[Gauge] = next(g for g in AWG_TABLE if g.awg == SIGNAL_AWG)

# HELUKABEL UL 3135 silicone single core: total weight, kg/km (= g/m), and the 12 AWG copper weight.
SILICONE_KG_PER_KM: Final[dict[int, float]] = {24: 6.3, 22: 9.2, 20: 12.3, 18: 15.5, 16: 21.0, 14: 29.7, 12: 43.2}
SILICONE_12AWG_COPPER_KG_PER_KM: Final[float] = 32.6
HEAVY_GAUGE_MASS_FACTOR: Final[float] = SILICONE_KG_PER_KM[12] / SILICONE_12AWG_COPPER_KG_PER_KM
THINNEST_LISTED_AWG: Final[int] = max(SILICONE_KG_PER_KM)
WIRE_INSULATION_RATING_V: Final[float] = 600.0

SELV_LIMIT_V: Final[float] = 60.0  # ISO 6469-3 voltage class A, DC
HV_CONNECTOR: Final[str] = ("HV connector — builder supplies, touch-protected, rated >= {voltage:.0f} V DC / "
                            "{current:.0f} A, price not found")
OVER_CURRENT_CONNECTOR: Final[str] = ("connector — builder supplies, rated >= {current:.0f} A continuous "
                                      "(above every catalogue class), price not found")


class ConnectorClass(NamedTuple):
    name: str
    continuous_a: float
    rated_wire_awg: int  # the wire the rating was measured with


# Ascending continuous current (module docstring for the sources).
CONNECTOR_CLASSES: Final[tuple[ConnectorClass, ...]] = (
    ConnectorClass("XT30", 15.0, 18), ConnectorClass("XT60", 30.0, 12), ConnectorClass("XT90", 45.0, 10),
    ConnectorClass("AS150", 75.0, 8), ConnectorClass("AS300", 150.0, 6),
)


class WiringError(SizingDivergenceError):
    """A run whose current no gauge in the table carries, or a bus above the wire's insulation; user-facing."""


def gauge_for(current_a: float, strict: bool = True) -> Gauge:
    """The lightest gauge whose ampacity covers `current_a`. Beyond the table: WiringError, or with `strict` False
    (an intermediate sizing pass, ruling T3-7) the largest gauge, logged; the settled pass is checked strictly."""
    found: Optional[Gauge] = next((g for g in AWG_TABLE if g.ampacity_a >= current_a), None)
    if found is None:
        top: Gauge = AWG_TABLE[-1]
        if not strict:
            logger.info("intermediate pass: a %.0f A run exceeds the ampacity table; booked at the largest gauge",
                        current_a)
            return top
        raise WiringError(f"A {current_a:.0f} A wire run exceeds every gauge in the ampacity table (largest: "
                          f"{top.area_mm2:g} mm², {top.ampacity_a:g} A): split the run or raise the pack voltage")
    return found


def mass_is_estimate(gauge: Gauge) -> bool:
    """True when the gauge's routed mass per metre is not a datasheet row (heavier than 12 AWG: copper x the 12 AWG
    ratio; thinner than 24 AWG: the 24 AWG figure as an upper bound)."""
    return gauge.awg not in SILICONE_KG_PER_KM


def routed_mass_kg_per_m(gauge: Gauge) -> float:
    """Silicone single-core mass per metre for the routed wiring (module docstring)."""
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


def connector_for(current_a: float, bus_voltage_v: float) -> str:
    """The lightest connector class carrying `current_a` continuously on a bus up to SELV_LIMIT_V; above it the HV
    builder-supplied row; above every class the builder-supplied over-current row."""
    if bus_voltage_v > SELV_LIMIT_V:
        return HV_CONNECTOR.format(voltage=bus_voltage_v, current=current_a)
    found: Optional[ConnectorClass] = next((c for c in CONNECTOR_CLASSES if c.continuous_a >= current_a), None)
    return found.name if found is not None else OVER_CURRENT_CONNECTOR.format(current=current_a)

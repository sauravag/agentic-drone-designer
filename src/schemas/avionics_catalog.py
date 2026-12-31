"""The avionics catalogue: researched GPS, airspeed, power-module, RC-receiver and datalink products (spec 7.1).

Named products as tuples (like `payload_catalog`), validated into the schemas in `components`. Every figure comes
from a source listed with its retrieval date in docs/research/2026-12-01-avionics-parts.md; a figure no source gave is
None (never invented). Prices are not authored here: `seed_data.build_catalog` fills `reference_price_usd` from
`data/prices` and falls back to `PRICE_NOT_FOUND` (or `QUOTE_ONLY` for `QUOTE_ONLY_VENDORS`). There is no compass
or barometer table: both sit inside the Cube Orange+ and the ARK PAB flight controllers.
Catalogue names are append-only.
"""

from dataclasses import dataclass
from typing import Final, Optional

from src.schemas.components import AirspeedSensor, GpsUnit, PowerInterface, PowerModule, RcReceiver, TelemetryLink
from src.schemas.requirements import ARK_JETSON_PAB, CUBE_ORANGE_PLUS
from src.tools.database.cell_voltages import LOADED_MIN_V_CELL

__all__ = ["AIRSPEED_SENSORS", "ARK_POWER1_I2C_BUS", "AVIONICS_RESEARCH_DATE", "FC_POWER_INTERFACES", "FC_POWER_PORT",
           "GPS_UNITS", "POWER_MODULES", "PRICE_NOT_FOUND", "QUOTE_ONLY_VENDORS", "RC_RECEIVERS", "TELEMETRY_LINKS"]

AVIONICS_RESEARCH_DATE: Final[str] = "2026-12-01"
PRICE_NOT_FOUND: Final[str] = "price not found"
QUOTE_ONLY_VENDORS: Final[frozenset[str]] = frozenset({"Doodle Labs"})  # publish no price: a quote is needed
MM_TO_M: Final[float] = 0.001
G_TO_KG: Final[float] = 0.001
# ArduPilot Plane-4.7.2 enum values (libraries/AP_GPS, AP_Airspeed, AP_BattMonitor, RC_Channel, AP_SerialManager).
GPS_TYPE_DRONECAN: Final[int] = 9
ARSPD_TYPE_MS4525: Final[int] = 1
ARSPD_TYPE_DRONECAN: Final[int] = 8
BATT_MONITOR_ANALOG_VI: Final[int] = 4
BATT_MONITOR_DRONECAN: Final[int] = 8
BATT_MONITOR_INA2XX: Final[int] = 21
RC_PROTOCOLS_BIT_CRSF: Final[int] = 9  # ELRS receivers talk CRSF to the autopilot
SERIAL_PROTOCOL_MAVLINK2: Final[int] = 2
LI_ION_MAX_CELL_V: Final[float] = 4.2


def _mm(length: float, width: float, height: float) -> dict[str, float]:
    return {"length_m": length * MM_TO_M, "width_m": width * MM_TO_M, "height_m": height * MM_TO_M}


# Power is not documented for either unit.
# Here3: https://docs.cubepilot.org/user-guides/here-3/here-3-manual (48.8 g, 68 x 68 x 16 mm, DroneCAN 1 Mbit/s);
#   the original Here3 has no USD price found.
# Here4: https://docs.cubepilot.org/user-guides/here-4/here-4-manual and https://docs.px4.io/main/en/dronecan/cubepilot_here4
#   (60 g with cable, "16 x 68 mm": a round puck, so only length 68 mm and height 16 mm are taken, width None);
#   price https://www.robotshop.com/products/here-4-multiband-rtk-gnss (no MSRP).
GPS_UNITS: Final[tuple[GpsUnit, ...]] = (
    GpsUnit(name="CubePilot Here3", vendor="CubePilot", mass_kg=48.8 * G_TO_KG, **_mm(68, 68, 16),
            ardupilot_gps_type=GPS_TYPE_DRONECAN, has_compass=True,
            can_protocol="DroneCAN 1 Mbit/s"),
    GpsUnit(name="CubePilot Here4", vendor="CubePilot", mass_kg=60.0 * G_TO_KG, length_m=68 * MM_TO_M,
            height_m=16 * MM_TO_M,
            ardupilot_gps_type=GPS_TYPE_DRONECAN, has_compass=True, can_protocol="DroneCAN"),
)

# Airspeed sensors (fitted by default). `mass_includes` says what each mass covers; sources per row (all retrieved
# 2026-12-01, full URLs in the research note). ARSPD_TYPE 1 = MS4525, 8 = DroneCAN (ArduPilot Plane-4.7.2).
AIRSPEED_SENSORS: Final[tuple[AirspeedSensor, ...]] = (
    # https://rotorvillage.ca/matek-digital-airspeed-sensor-aspd-4525: 3.5 g board, 4-6 V; the kit adds a pitot tube.
    AirspeedSensor(name="Matek ASPD-4525 digital airspeed sensor", mass_covers="sensor",
                   vendor="Matek", mass_kg=3.5 * G_TO_KG,
                   mass_includes="sensor board only (the kit's pitot tube and tubing are not in the mass)",
                   ardupilot_arspd_type=ARSPD_TYPE_MS4525, bus="i2c"),
    # https://store.3dr.com/mro-i2c-airspeed-sensor-jst-gh-ms4525do/: sensor 3.8 g + pitot 3.12 g, 1-3 mA at 5 V
    # (taken at 3 mA), 23 x 16 x 9.8 mm; the pitot set (2 ft PVC tubing) is a $26 add-on whose tubing mass is not listed.
    AirspeedSensor(name="mRo I2C airspeed sensor MS4525DO with pitot (3DR store)", mass_covers="sensor+pitot",
                   vendor="mRo", mass_kg=6.92 * G_TO_KG,
                   mass_includes="sensor 3.8 g + pitot tube 3.12 g (tubing mass not listed)", power_w=0.003 * 5.0,
                   **_mm(23, 16, 9.8),
                   ardupilot_arspd_type=ARSPD_TYPE_MS4525, bus="i2c"),
    # https://www.readymaderc.com/products/details/86845-...: 3.5 g board, 20 x 21 x 13 mm, 4.5-5.5 V, pitot sold separately.
    AirspeedSensor(name="RMRC MS4525DO airspeed sensor board", mass_covers="sensor",
                   vendor="RMRC", mass_kg=3.5 * G_TO_KG,
                   mass_includes="sensor board only (pitot tube and tubing sold separately)", **_mm(20, 21, 13),
                   ardupilot_arspd_type=ARSPD_TYPE_MS4525,
                   bus="i2c"),
    # https://docs.holybro.com/peripherals/dlvr-airspeed-dronecan/overview: 38.3 g incl. pitot and tubing,
    # ~100 mA at 4.75-5.25 V (taken at 5 V), pitot 91.5 mm long. Price: NewBeeDrone listing (sold out).
    AirspeedSensor(name="Holybro DLVR-L10D DroneCAN airspeed sensor", mass_covers="complete",
                   vendor="Holybro", mass_kg=38.3 * G_TO_KG,
                   mass_includes="module, pitot tube and tubing (vendor total)", power_w=0.1 * 5.0,
                   **_mm(35.5, 29, 16.5), pitot_length_m=91.5 * MM_TO_M,
                   ardupilot_arspd_type=ARSPD_TYPE_DRONECAN, bus="dronecan"),
    # https://ardupilot.org/plane/docs/common-matek-uavcan-dlvr.html: 4 g, 22 x 22 x 12.5 mm, ~60 mA at 4-6 V (5 V).
    AirspeedSensor(name="Matek DroneCAN DLVR-10 airspeed sensor", mass_covers="sensor",
                   vendor="Matek", mass_kg=4.0 * G_TO_KG,
                   mass_includes="sensor board only (pitot not stated by the ArduPilot page)", power_w=0.06 * 5.0,
                   **_mm(22, 22, 12.5),
                   ardupilot_arspd_type=ARSPD_TYPE_DRONECAN, bus="dronecan"),
    # https://docs.3dr.com/accessories/airspeeds/airspeed-dlvr: total 12.2 g (sensor 3 g, pitot 3.2 g, tubing),
    # pitot 94 x 4 mm, 4.5-5.5 V, no current or price.
    AirspeedSensor(name="3DR CAN Airspeed DLVR", mass_covers="complete",
                   vendor="3DR", mass_kg=12.2 * G_TO_KG,
                   mass_includes="sensor, pitot tube and tubing (vendor total)", **_mm(18, 19.3, 13.5),
                   ardupilot_arspd_type=ARSPD_TYPE_DRONECAN, bus="dronecan",
                   pitot_length_m=94 * MM_TO_M, pitot_diameter_m=4 * MM_TO_M),
    # https://www.hobbydrone.cz/airspeed-sensor-cuav-skye-2-nano/: 15 g, 32 x 33.4 x 18.5 mm, 4.75-5.3 V, DroneCAN.
    AirspeedSensor(name="CUAV SKYE 2 NANO DroneCAN airspeed sensor", mass_covers="unstated",
                   vendor="CUAV", mass_kg=15.0 * G_TO_KG,
                   mass_includes="vendor listing weight (what it covers is not stated)", **_mm(32, 33.4, 18.5),
                   ardupilot_arspd_type=ARSPD_TYPE_DRONECAN, bus="dronecan"),
)

# max_voltage_v is the highest rated input (cells x 4.2 V); max_current_a is the module's continuous rating.
# ARK PAB: https://docs.px4.io/main/en/power_module/ark_pab_power_module (17.9 g, 33 V regulator max, 60 A, 47.5 x 34.3 x 11.5 mm).
# PM06 V2-14S: https://cdn.shopify.com/s/files/1/0604/5905/7341/files/PM06V2-14S_Power_Module__Manual.pdf (2S-14S,
#   60 A rated, 120 A for under 60 s, 24 g, 35 x 35 x 5 mm, divider 18.182, 36.364 A/V; the supplied XT60 / 12 AWG lead
#   is only 30 A continuous).
# CSKY: https://ardupilot.org/plane/docs/common-csky-gan-pmu.html (200 A continuous, 140 g with cables; it gives
#   4S-14S, but the maker's page https://csky.space/gan_pmu_200, read 2026-12-29, gives 10S-14S, which is taken).
# Minimum input voltage (ruling K-21), the maker's own figure (sources re-read 2026-12-29, rebaseline fixes 2 (n)):
# volts where the maker states volts; where it states only a cell count nS, the tool's reading of that label, n x
# RATED_MIN_CELL_V (the lowest end-of-reserve loaded cell voltage over the chemistries the tool books,
# `cell_voltages.LOADED_MIN_V_CELL`: semi-solid 2.95 V), so no pack of n or more cells is held back by the reading;
# the maker's cell count itself is also required (`label_cells`: a pack of fewer cells is turned away whatever its
# chemistry's voltage, e.g. a 9S LiPo pack at 31.5 V from the CSKY). CSKY's own pages give 10S-14S for the
# GaN PMU where ArduPilot's page for the same product (its "Where to Buy" links csky.space/gan_pmu_200) gives 4S-14S:
# the maker's figure is booked, and the row is named by the maker's range (it was "(4S-14S)" until 2026-12-29).
RATED_MIN_CELL_V: Final[float] = min(LOADED_MIN_V_CELL.values())
RATED_MIN_CELL_V_BASIS: Final[str] = ("an nS input rating admits a pack of n or more cells of any chemistry the tool "
                                      "books: n x the lowest end-of-reserve loaded cell voltage among them "
                                      "(cell_voltages.LOADED_MIN_V_CELL); the tool's reading of the label, not a "
                                      "maker's volts")
POWER_MODULES: Final[tuple[PowerModule, ...]] = (
    PowerModule(name="ARK PAB power module", vendor="ARK Electronics", mass_kg=17.9 * G_TO_KG, **_mm(47.5, 34.3, 11.5),
                max_voltage_v=33.0, min_voltage_v=5.8, max_current_a=60.0,
                batt_monitor=BATT_MONITOR_INA2XX, interface="i2c"),
    PowerModule(name="Holybro PM06 V2-14S power module", vendor="Holybro", mass_kg=24.0 * G_TO_KG, **_mm(35, 35, 5),
                max_voltage_v=14 * LI_ION_MAX_CELL_V, min_voltage_v=2 * RATED_MIN_CELL_V, max_current_a=60.0,
                batt_monitor=BATT_MONITOR_ANALOG_VI, volt_mult=18.182, amp_per_volt=36.364, interface="analog"),
    # the maker's range, 10S-14S (https://csky.space/gan_pmu_200, read 2026-12-29); ArduPilot's page gives 4S-14S
    PowerModule(name="CSKY GaN DroneCAN PMU (10S-14S)", vendor="CSKY", mass_kg=140.0 * G_TO_KG,
                **_mm(57.5, 57.5, 17.1), max_voltage_v=14 * LI_ION_MAX_CELL_V,
                min_voltage_v=10 * RATED_MIN_CELL_V, max_current_a=200.0, batt_monitor=BATT_MONITOR_DRONECAN,
                interface="dronecan"),
)
@dataclass(frozen=True)
class MinimumBasis:
    """Where a module's minimum input voltage comes from: the source (`text`), and the maker's cell-count rating
    (`cells`, its nS) when the maker states cells, not volts (then `min_voltage_v` is the tool's reading of it)."""
    text: str
    cells: Optional[int] = None


# Where each module's minimum input voltage comes from (each read 2026-12-29).
POWER_MODULE_MIN_VOLTAGE_BASIS: Final[dict[str, MinimumBasis]] = {
    "ARK PAB power module": MinimumBasis("the maker's volts: \"5.8V Minimum Input Voltage at 6A Out\" "
                                         "(https://docs.px4.io/main/en/power_module/ark_pab_power_module, read "
                                         "2026-12-29)"),
    "Holybro PM06 V2-14S power module": MinimumBasis(
        "the maker states only \"Input voltage: 2S-14S\" (Holybro PM06 V2-14S manual, https://cdn.shopify.com/s/files/"
        "1/0604/5905/7341/files/PM06V2-14S_Power_Module__Manual.pdf, read 2026-12-29): 2 x the lowest loaded cell "
        "floor, the tool's reading of the label", cells=2),
    "CSKY GaN DroneCAN PMU (10S-14S)": MinimumBasis(
        "the maker states only \"10S - 14S LiPo\" and not to use it below 10S (https://csky.space/gan_pmu_200 and "
        "https://wiki.csky.space/wiki/hardware/gan-pmu, read 2026-12-29; ArduPilot's page says 4S-14S): 10 x the "
        "lowest loaded cell floor, the tool's reading of the label", cells=10),
}


def label_cells(module: PowerModule) -> Optional[int]:
    """The maker's cell-count rating (nS) of a catalogue module whose minimum comes from such a label; None when the
    maker states volts, or for a module without a recorded basis."""
    basis: Optional[MinimumBasis] = POWER_MODULE_MIN_VOLTAGE_BASIS.get(module.name)
    return None if basis is None else basis.cells

# The power-monitor interfaces each flight controller reads (final review I2, ruling F-2; pages read 2026-12-02):
# - Cube Orange+ (standard / ADS-B carrier): POWER1 and POWER2 pins 3-4 are "CURRENT" and "VOLTAGE" (up to +3.3 V,
#   analog), and "CAN1&2" carry DroneCAN; https://ardupilot.org/copter/docs/common-thecubeorange-overview.html. Its
#   I2C2 port takes no power module connector (the ARK PAB module's 6-pin CLIK-Mate matches only the ARK carrier).
# - ARK Jetson PAB carrier (ARKV6X): POWER1-3 are 6-pin Molex CLIK-Mate with I2C1/I2C2/I2C3 SCL/SDA, no analog pins
#   (https://docs.arkelectron.com/products/flight-controller/jetson-pabs/ark-jetson-pab-carrier/hardware/pinout.md),
#   and CAN1/CAN2 (.../ark-jetson-pab-carrier/hardware.md). The ARK PAB module (TI INA226, I2C) "matches ARK PAB
#   Carrier power pinout" (https://docs.px4.io/main/en/power_module/ark_pab_power_module).
FC_POWER_INTERFACES: Final[dict[str, tuple[PowerInterface, ...]]] = {
    CUBE_ORANGE_PLUS: ("analog", "dronecan"),
    ARK_JETSON_PAB: ("i2c", "dronecan"),
}
# The flight-controller port each interface plugs into (the connection table's power-module row).
FC_POWER_PORT: Final[dict[tuple[str, PowerInterface], str]] = {
    (CUBE_ORANGE_PLUS, "analog"): "POWER1 (analog voltage/current sense)",
    (CUBE_ORANGE_PLUS, "dronecan"): "CAN1 (DroneCAN; supply from the module's own output)",
    (ARK_JETSON_PAB, "i2c"): "POWER1 (I2C1, 6-pin Molex CLIK-Mate)",
    (ARK_JETSON_PAB, "dronecan"): "CAN1 (DroneCAN; supply from the module's own output)",
}
# BATT_I2C_BUS for the ARK carrier's POWER1: ArduPilot's ARKV6X hwdef (Plane-4.7.2, libraries/AP_HAL_ChibiOS/hwdef/
# ARKV6X/hwdef.dat) sets "define HAL_BATTMON_INA2XX_BUS 1" with "HAL_BATT_MONITOR_DEFAULT 21" (I2C_ORDER I2C4 I2C1 ...,
# so bus 1 is I2C1). BATT_I2C_BUS is the INA2XX backend's "I2C_BUS" (AP_BattMonitor_INA2xx.cpp), shown only when
# BATT_MONITOR is 21, so the default-configuration name list lacked it; it was added there with this source.
ARK_POWER1_I2C_BUS: Final[int] = 1

# TBS: https://www.team-blacksheep.com/products/prod:crossfire_nano_rx (0.5 g, 11 x 18 x 11 mm, 868/915 MHz, 40 km
#   "full range", $24.95, listed out of stock).
# ES900RX: the 0.6 g (excluding antenna) is in the title of https://www.banggood.com/Happymodel-ExpressLRS-ELRS-ES900TX-915MHz-Ultra-Long-Range-Transmitter-Module-and-ES900RX-0_6g-Receiver-for-Radiomaster-TX16S-Jumper-T12-T16-T18-Transmitter-p-1814915.html;
#   no price, range or size could be read from a page, so those are None / price not found.
RC_RECEIVERS: Final[tuple[RcReceiver, ...]] = (
    RcReceiver(name="TBS Crossfire Nano RX", vendor="Team BlackSheep", mass_kg=0.5 * G_TO_KG, **_mm(11, 18, 11),
               protocol="CRSF 868/915 MHz",
               rc_protocols_bit=RC_PROTOCOLS_BIT_CRSF, rated_range_km=40.0),
    RcReceiver(name="Happymodel ES900RX ExpressLRS", vendor="Happymodel", mass_kg=0.6 * G_TO_KG,
               protocol="CRSF (ExpressLRS 868/915 MHz)",
               rc_protocols_bit=RC_PROTOCOLS_BIT_CRSF),
)

# power_w is ONE basis for every link: the maximum draw the sources publish (stated per row in `power_basis`).
# typical_power_w (ruling T3-9) is the typical/average draw where a source gives one, else None: Doodle "average"
# figures (Mini + Boost S: radio 5 W + Boost 16 W averages; the OEM publishes only "5 W receive", so its rows stay
# None); DTC typical bands at their top (BluSDR-90-UL/-90-R 30-55 W -> 55 W; BluSDR-30 18 W RMS at 100 % occupancy;
# BluSDR-6 4 W typical; BluSDR-200 120 W typical). Mission energy uses it; electrical sizing uses power_w.
# Mass is the radio module; the ground unit is another radio of the same model (its mass is not documented).
# Nano2 https://doodlelabs.com/product/nano-mesh-rider-radio; OEM https://doodlelabs.com/product/oem/;
# BluSDR-30 https://inertiallabs.com/wp-content/uploads/2025/12/BluSDR-30-2W-BluSDR-Radio-Module.pdf (clamshell core);
# BluSDR-90-UL https://www.dtccodan.com/products/blusdr-90-ul and datasheet
#   https://www.dtccodan.com/wp-content/uploads/2026/11/BluSDR-90-UL-10W-BluSDR-Ultra-Light-Radio-Module.pdf ("typically up
#   to 90 km line of sight", footnote "Depending on environment"; 120 W peak inrush, 30-55 W typical, 10-32 V).
#   The datasheet says "Cooling: External heatsink or fan required", so the row uses the as-installed COOLED figures:
#   the heatsink assembly, 300 g and 132 x 60 x 40 mm (the datasheet's cooling option, kit SA4973 "Active heatsink
#   assembly"; a fan alternative is not specified). The bare module is 210 g and 130 x 60 x 15 mm. The datasheet does not
#   say whether the 300 g includes the module (the 132 mm length suggests it does); if it is the heatsink alone the
#   installed mass would be 510 g. The family page header's "Over 150 km LOS" for the 90-UL / 90-R is wrong against the
#   datasheets, which win.
# BluSDR-200 https://www.dtccodan.com/products/blusdr-200 (about 5 kg, 254 x 210 x 71 mm, up to 200 km, 120 W typical,
#   200 W peak, 12-32 V). Both product pages were read on 2026-12-01.
# Input-voltage ranges (ruling F-1; datasheet text read 2026-12-02 with macOS PDFKit, product page for the -200):
#   BluSDR-6 "6V to 18V reverse polarity protected"; BluSDR-30 "DC input 8-17V overvoltage protected up to 30V" (the
#   8-17 V operating range is used); BluSDR-90-UL and -90-R "DC input 10-32V"; BluSDR-200 "12 to 32V (28V nominal)".
#   The Doodle Labs Nano2, OEM and Mini pages and the Boost page state no input voltage, so those rows stay None.
_DTC_BAND: Final[str] = "band not stated on the DTC family page"
_PAIR_RANGE_NOTE: Final[str] = ("Doodle Labs publishes no radio+Boost range; 100 km is the Boost spec-table figure, "
                                "conditions (antenna, LOS, ground end) unstated")
_MAX_DRAW: Final[str] = "maximum published draw: "
TELEMETRY_LINKS: Final[tuple[TelemetryLink, ...]] = (
    TelemetryLink(name="Doodle Labs Nano2 Mesh Rider", typical_power_w=5.0,
                  vendor="Doodle Labs", mass_kg=41.0 * G_TO_KG, power_w=8.0,
                  power_basis=_MAX_DRAW + "8 W peak (5 W average)", **_mm(46.9, 35, 20.7), rated_range_km=50.0,
                  band="multiband 900 MHz + 2.4 GHz, M1-M6, L+S",
                  ground_unit_name="Doodle Labs Nano2 Mesh Rider", serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
    TelemetryLink(name="Doodle Labs OEM Mesh Rider", vendor="Doodle Labs", mass_kg=102.0 * G_TO_KG, power_w=14.0,
                  power_basis=_MAX_DRAW + "14 W peak (5 W receive)", **_mm(57, 86, 13), rated_range_km=50.0,
                  band="multiband 900 MHz + 2.4 GHz, M1-M6, L+S, quad band, NATO-C",
                  ground_unit_name="Doodle Labs OEM Mesh Rider", serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
    TelemetryLink(name="Doodle Labs Mini Mesh Rider", typical_power_w=5.0,
                  vendor="Doodle Labs", mass_kg=34.0 * G_TO_KG, power_w=8.0,
                  power_basis=_MAX_DRAW + "8 W peak (5 W average)", **_mm(46, 51, 6.5),
                  rated_range_km=50.0, band="multiband M1-M6 (1625-2500 MHz) and others, by variant",
                  ground_unit_name="Doodle Labs Mini Mesh Rider", serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
    # ASSUMED radio + Boost pairs. https://doodlelabs.com/product/boost/ lists Boost S-Band (1625-2500 MHz, 360 g, 4 W
    # RF, "100 km" operating range, 16 W average / 32 W peak) and Boost C-Band (4400-6400 MHz, 150 g, same range and
    # power). Doodle Labs publishes no radio+Boost range: 100 km is the Boost spec-table figure, with the antenna, LOS
    # and ground end unstated, and the page names no compatible radio, so the pairs are matched by band only and flagged
    # `range_inferred`. The ground unit is assumed to need a Boost too (mass and power are sums of the two units).
    TelemetryLink(name="Doodle Labs Mini Mesh Rider + Boost S-Band (assumed pair)", typical_power_w=21.0,
                  vendor="Doodle Labs",
                  mass_kg=(34.0 + 360.0) * G_TO_KG, power_w=8.0 + 32.0,
                  power_basis=_MAX_DRAW + "sum of the two maximum published draws (radio 8 W peak + Boost 32 W peak)",
                  rated_range_km=100.0, band="1625-2500 MHz (M1-M6 hex bands)",
                  range_inferred=True, range_note=_PAIR_RANGE_NOTE,
                  ground_unit_name="Doodle Labs Mini Mesh Rider + Boost S-Band (assumed ground pair)",
                  ground_mass_kg=(34.0 + 360.0) * G_TO_KG, serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
    TelemetryLink(name="Doodle Labs OEM Mesh Rider + Boost C-Band (assumed pair)", vendor="Doodle Labs",
                  mass_kg=(102.0 + 150.0) * G_TO_KG, power_w=14.0 + 32.0,
                  power_basis=_MAX_DRAW + "sum of the two maximum published draws (radio 14 W peak + Boost 32 W peak)",
                  rated_range_km=100.0, band="4400-6400 MHz (NATO-C, Federal, ISM)",
                  range_inferred=True, range_note=_PAIR_RANGE_NOTE,
                  ground_unit_name="Doodle Labs OEM Mesh Rider + Boost C-Band (assumed ground pair)",
                  ground_mass_kg=(102.0 + 150.0) * G_TO_KG, serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
    # BluSDR-6 datasheet https://www.dtccodan.com/wp-content/uploads/2026/11/BluSDR-6-BluSDR-Radio-Module.pdf (text read with
    # PDFKit): BOXED variant 62 g, 56 x 54 x 11 mm (the 2.4 GHz boxed unit is 60 g, 50 x 54 x 11 mm; the core PCB is 26 g,
    # 56 x 48 x 7.7 mm: the boxed unit is used as the aircraft part). 4 W typical (2x200 mW), 3 W typical (2x100 mW);
    # no peak is published. DC 6-18 V. "Short range applications up to 6 km", conditions not stated. Interfaces are two
    # USB ports (RNDIS Ethernet over USB) and GPIO, no serial port: "SBUS and MAVLink" is carried over USB/RNDIS.
    TelemetryLink(name="DTC BluSDR-6", supply_min_v=6.0, supply_max_v=18.0, typical_power_w=4.0,
                  vendor="DTC Codan", mass_kg=62.0 * G_TO_KG, power_w=4.0,
                  power_basis="typical (no peak published): 4 W (2x200 mW), 3 W (2x100 mW)", **_mm(56, 54, 11),
                  rated_range_km=6.0,
                  band="1.20-1.70, 1.67-2.35, 2.10-2.50 or 4.20-5.20 GHz (by variant)",
                  ground_unit_name="DTC BluSDR-6", serial_protocol=SERIAL_PROTOCOL_MAVLINK2, has_serial_port=False),
    TelemetryLink(name="DTC BluSDR-30", supply_min_v=8.0, supply_max_v=17.0, typical_power_w=18.0,
                  vendor="DTC Codan", mass_kg=110.0 * G_TO_KG, power_w=18.0,
                  power_basis=_MAX_DRAW + "18 W RMS at 100% data occupancy (12 W at 25%; 10 A inrush excluded)",
                  **_mm(95, 60, 15), rated_range_km=30.0,
                  band="1.20-1.70, 1.78-2.29, 1.98-2.70, 4.40-5.00 or 5.50-6.00 GHz (by variant)",
                  ground_unit_name="DTC BluSDR-30", serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
    TelemetryLink(name="DTC BluSDR-90-UL", supply_min_v=10.0, supply_max_v=32.0, typical_power_w=55.0,
                  vendor="DTC Codan", mass_kg=300.0 * G_TO_KG, power_w=120.0,
                  power_basis=_MAX_DRAW + "120 W peak inrush (30-55 W typical at 5 MHz, 25-90% occupancy)",
                  **_mm(132, 60, 40), rated_range_km=90.0, band=_DTC_BAND,
                  ground_unit_name="DTC BluSDR-90-UL", serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
    # https://www.dtccodan.com/products/blusdr-90-r and its datasheet (read): 1.45 kg, 200 x 160 x 36 mm incl. connectors,
    # "typically up to 90 km line of sight" with the footnote "Depending on environment", 120 W peak inrush
    # (30-55 W typical), 10-32 V. Dominated by the lighter 90-UL (same 90 km).
    TelemetryLink(name="DTC BluSDR-90-R", supply_min_v=10.0, supply_max_v=32.0, typical_power_w=55.0,
                  vendor="DTC Codan", mass_kg=1.45, power_w=120.0,
                  power_basis=_MAX_DRAW + "120 W peak inrush (30-55 W typical at 5 MHz, 25-90% occupancy)",
                  **_mm(200, 160, 36), rated_range_km=90.0,
                  band="1.20-1.70, 1.98-2.70 or 4.20-5.20 GHz (by variant)", ground_unit_name="DTC BluSDR-90-R",
                  serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
    TelemetryLink(name="DTC BluSDR-200", supply_min_v=12.0, supply_max_v=32.0, typical_power_w=120.0,
                  vendor="DTC Codan", mass_kg=5.0, power_w=200.0,
                  power_basis=_MAX_DRAW + "200 W peak (120 W typical)", **_mm(254, 210, 71), rated_range_km=200.0,
                  band=_DTC_BAND,
                  ground_unit_name="DTC BluSDR-200", serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
)

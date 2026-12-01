"""The avionics catalogue: researched GPS, airspeed, power-module, RC-receiver and datalink products (spec 7.1).

Named products as tuples (like `payload_catalog`), validated into the schemas in `components`. Every figure comes
from a source listed with its retrieval date in docs/research/2026-12-01-avionics-parts.md; a figure no source gave is
None (never invented) and a price no source gave is `PRICE_NOT_FOUND`. There is no compass or barometer table: both
sit inside the Cube Orange+ and the ARK PAB flight controllers.
Catalogue names are append-only.
"""

from typing import Final

from src.schemas.components import AirspeedSensor, GpsUnit, PowerModule, RcReceiver, TelemetryLink
from src.schemas.payload_catalog import QUOTE_ONLY

__all__ = ["AIRSPEED_SENSORS", "AVIONICS_RESEARCH_DATE", "GPS_UNITS", "POWER_MODULES", "PRICE_NOT_FOUND",
           "RC_RECEIVERS", "TELEMETRY_LINKS"]

AVIONICS_RESEARCH_DATE: Final[str] = "2026-12-01"
PRICE_NOT_FOUND: Final[str] = "price not found"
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


def _dated(text: str) -> str:
    """A price text '≈ $109.00 (Holybro)' with its retrieval date: '≈ $109.00 (Holybro, 2026-12-01)'."""
    return f"{text[:-1]}, {AVIONICS_RESEARCH_DATE})"


def _mm(length: float, width: float, height: float) -> dict[str, float]:
    return {"length_m": length * MM_TO_M, "width_m": width * MM_TO_M, "height_m": height * MM_TO_M}


# Power is not documented for either unit.
# Here3: CubePilot docs (48.8 g, 68 x 68 x 16 mm, DroneCAN 1 Mbit/s); the original Here3 has no USD price found.
# Here4: CubePilot docs / PX4 docs (60 g with cable, 68 x 16 mm); price from a retailer (no MSRP).
GPS_UNITS: Final[tuple[GpsUnit, ...]] = (
    GpsUnit(name="CubePilot Here3", vendor="CubePilot", mass_kg=48.8 * G_TO_KG, **_mm(68, 68, 16),
            reference_price_usd=PRICE_NOT_FOUND, ardupilot_gps_type=GPS_TYPE_DRONECAN, has_compass=True,
            can_protocol="DroneCAN 1 Mbit/s"),
    GpsUnit(name="CubePilot Here4", vendor="CubePilot", mass_kg=60.0 * G_TO_KG, **_mm(68, 68, 16),
            reference_price_usd=_dated("≈ $267.59 (RobotShop)"), ardupilot_gps_type=GPS_TYPE_DRONECAN,
            has_compass=True, can_protocol="DroneCAN"),
)

# Masses are as each vendor lists them; notes per row. Pitot length / diameter only where listed. No heated pitot
# product was found. Supply power only where a vendor page gives a current (Matek DroneCAN DLVR-10: ~60 mA at 4-6 V,
# taken at 5 V). ARSPD_TYPE 1 = MS4525, 8 = DroneCAN (ArduPilot docs).
AIRSPEED_SENSORS: Final[tuple[AirspeedSensor, ...]] = (
    # Matek ASPD-4525: 3.5 g sensor board (retailer listings), the kit includes pitot and tubing (not in the mass).
    AirspeedSensor(name="Matek ASPD-4525 digital airspeed sensor", vendor="Matek", mass_kg=3.5 * G_TO_KG,
                   reference_price_usd=_dated("≈ $46.99 (US retailer)"), ardupilot_arspd_type=ARSPD_TYPE_MS4525,
                   bus="i2c"),
    # Holybro MS4525DO: Holybro gives no mass; 3.5 g is a third-party board-only listing (no pitot).
    AirspeedSensor(name="Holybro MS4525DO digital airspeed sensor", vendor="Holybro", mass_kg=3.5 * G_TO_KG,
                   reference_price_usd=_dated("≈ £67.65 inc. VAT (UK retailer)"),
                   ardupilot_arspd_type=ARSPD_TYPE_MS4525, bus="i2c"),
    # Holybro DLVR-L10D: 38.3 g includes the pitot tube and tubing.
    AirspeedSensor(name="Holybro DLVR-L10D DroneCAN airspeed sensor", vendor="Holybro", mass_kg=38.3 * G_TO_KG,
                   **_mm(35.5, 29, 16.5), reference_price_usd=_dated("≈ $109.00 (Holybro)"),
                   ardupilot_arspd_type=ARSPD_TYPE_DRONECAN, bus="dronecan"),
    # Matek DroneCAN DLVR-10: 4 g, 22 x 22 x 12.5 mm, ~60 mA at 4-6 V (ArduPilot docs); pitot not stated.
    AirspeedSensor(name="Matek DroneCAN DLVR-10 airspeed sensor", vendor="Matek", mass_kg=4.0 * G_TO_KG,
                   power_w=0.06 * 5.0, **_mm(22, 22, 12.5), reference_price_usd=PRICE_NOT_FOUND,
                   ardupilot_arspd_type=ARSPD_TYPE_DRONECAN, bus="dronecan"),
    # 3DR CAN DLVR: 12.2 g total (sensor 3 g, pitot 3.2 g, tubing), pitot 94 x 4 mm, 4.5-5.5 V; no current or price.
    AirspeedSensor(name="3DR CAN Airspeed DLVR", vendor="3DR", mass_kg=12.2 * G_TO_KG, **_mm(18, 19.3, 13.5),
                   reference_price_usd=PRICE_NOT_FOUND, ardupilot_arspd_type=ARSPD_TYPE_DRONECAN, bus="dronecan",
                   pitot_length_m=94 * MM_TO_M, pitot_diameter_m=4 * MM_TO_M),
    # CUAV SKYE 2 (DroneCAN): 25 g per a GetFPV listing (another listing says 24.38 g); sensor chip not read.
    AirspeedSensor(name="CUAV SKYE 2 DroneCAN airspeed sensor", vendor="CUAV", mass_kg=25.0 * G_TO_KG,
                   reference_price_usd=_dated("≈ $199.00 (GetFPV)"), ardupilot_arspd_type=ARSPD_TYPE_DRONECAN,
                   bus="dronecan"),
)

# max_voltage_v is the highest rated input (cells x 4.2 V); max_current_a is the continuous rating as shipped.
# PM06: the 120 A PCB rating is limited by the supplied XT60 / 12 AWG lead to 30 A continuous (Holybro manual).
POWER_MODULES: Final[tuple[PowerModule, ...]] = (
    PowerModule(name="ARK PAB power module", vendor="ARK Electronics", mass_kg=17.9 * G_TO_KG, **_mm(47.5, 34.3, 11.5),
                reference_price_usd=PRICE_NOT_FOUND, max_voltage_v=33.0, max_current_a=60.0,
                batt_monitor=BATT_MONITOR_INA2XX),
    PowerModule(name="Holybro PM06 V2 power module (2S-10S)", vendor="Holybro", mass_kg=24.0 * G_TO_KG,
                **_mm(35, 35, 5), reference_price_usd=PRICE_NOT_FOUND, max_voltage_v=10 * LI_ION_MAX_CELL_V,
                max_current_a=30.0, batt_monitor=BATT_MONITOR_ANALOG_VI, volt_mult=18.182, amp_per_volt=36.364),
    PowerModule(name="CSKY GaN DroneCAN PMU (4S-14S)", vendor="CSKY", mass_kg=140.0 * G_TO_KG,
                **_mm(57.5, 57.5, 17.1), reference_price_usd=PRICE_NOT_FOUND, max_voltage_v=14 * LI_ION_MAX_CELL_V,
                max_current_a=200.0, batt_monitor=BATT_MONITOR_DRONECAN),
)

# TBS: 868/915 MHz, "40 km full range" (TBS page; listed out of stock). ES900RX: mass excludes the antenna, no vendor
# range figure found, no dimensions or supply voltage found. ELRS 2.4 GHz receivers are left out (no range, no size).
RC_RECEIVERS: Final[tuple[RcReceiver, ...]] = (
    RcReceiver(name="TBS Crossfire Nano RX", vendor="Team BlackSheep", mass_kg=0.5 * G_TO_KG, **_mm(11, 18, 11),
               reference_price_usd=_dated("≈ $24.95 (TBS, listed out of stock)"), protocol="CRSF 868/915 MHz",
               rc_protocols_bit=RC_PROTOCOLS_BIT_CRSF, rated_range_km=40.0),
    RcReceiver(name="Happymodel ES900RX ExpressLRS", vendor="Happymodel", mass_kg=0.6 * G_TO_KG,
               reference_price_usd=_dated("≈ $15.99 (GetFPV)"), protocol="CRSF (ExpressLRS 868/915 MHz)",
               rc_protocols_bit=RC_PROTOCOLS_BIT_CRSF),
)

# power_w basis (not uniform, the sources differ): Nano2 8 W peak (5 W average); OEM 14 W peak (5 W receive);
# BluSDR-30 7 W typical; BluSDR-90-UL 120 W peak inrush (typical not stated); BluSDR-200 120 W typical (200 W peak).
# Mass is the radio module (BluSDR-30: clamshell core; BluSDR-200: the 5 kg IP66 box); the ground unit is another
# radio of the same model, its own mass not documented separately. Bands the DTC pages do not state are marked so.
_DTC_BAND: Final[str] = "band not stated on the DTC family page"
TELEMETRY_LINKS: Final[tuple[TelemetryLink, ...]] = (
    TelemetryLink(name="Doodle Labs Nano2 Mesh Rider", vendor="Doodle Labs", mass_kg=41.0 * G_TO_KG, power_w=8.0,
                  **_mm(46.9, 35, 20.7), reference_price_usd=QUOTE_ONLY, rated_range_km=50.0,
                  band="multiband 900 MHz + 2.4 GHz, M1-M6, L+S", ground_unit_name="Doodle Labs Nano2 Mesh Rider",
                  serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
    TelemetryLink(name="Doodle Labs OEM Mesh Rider", vendor="Doodle Labs", mass_kg=102.0 * G_TO_KG, power_w=14.0,
                  **_mm(57, 86, 13), reference_price_usd=QUOTE_ONLY, rated_range_km=50.0,
                  band="multiband 900 MHz + 2.4 GHz, M1-M6, L+S, quad band, NATO-C",
                  ground_unit_name="Doodle Labs OEM Mesh Rider", serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
    TelemetryLink(name="DTC BluSDR-30", vendor="DTC Codan", mass_kg=110.0 * G_TO_KG, power_w=7.0,
                  **_mm(95, 60, 15), reference_price_usd=PRICE_NOT_FOUND, rated_range_km=30.0, band=_DTC_BAND,
                  ground_unit_name="DTC BluSDR-30", serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
    TelemetryLink(name="DTC BluSDR-90-UL", vendor="DTC Codan", mass_kg=210.0 * G_TO_KG, power_w=120.0,
                  **_mm(130, 60, 15), reference_price_usd=PRICE_NOT_FOUND, rated_range_km=150.0, band=_DTC_BAND,
                  ground_unit_name="DTC BluSDR-90-UL", serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
    TelemetryLink(name="DTC BluSDR-200", vendor="DTC Codan", mass_kg=5.0, power_w=120.0, **_mm(254, 210, 71),
                  reference_price_usd=PRICE_NOT_FOUND, rated_range_km=200.0, band=_DTC_BAND,
                  ground_unit_name="DTC BluSDR-200", serial_protocol=SERIAL_PROTOCOL_MAVLINK2),
)

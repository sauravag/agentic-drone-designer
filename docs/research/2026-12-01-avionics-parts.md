# Avionics catalogue research (phase 2, task 1)

Retrieved 2026-12-01. Rows live in `src/schemas/avionics_catalog.py`. No compass or barometer table (both are inside the
Cube Orange+ and the ARK PAB). "None" in the catalogue = no source gave the figure (never invented). Many vendor pages
returned 403/429 to the fetch tool during research, which is why several masses, powers and prices are missing.

## ArduPilot enum values (Plane-4.7.2 source, raw.githubusercontent.com/ArduPilot/ardupilot/Plane-4.7.2/...)
- `GPS1_TYPE` (libraries/AP_GPS/AP_GPS.cpp): 9 = DroneCAN.
- `ARSPD_TYPE` (libraries/AP_Airspeed/AP_Airspeed_Params.cpp): 1 = I2C-MS4525D0, 4 = I2C-MS5525, 8 = DroneCAN,
  7/9-12 = I2C-DLVR-5/10/20/30/60in.
- `BATT_MONITOR` (libraries/AP_BattMonitor/AP_BattMonitor_Params.cpp): 4 = analog voltage and current, 8 = DroneCAN
  BatteryInfo, 21 = INA2XX. Holybro setup page: PM02/PM06/PM07 divider 18.182, 36.364 A/V; PM08 72 A/V
  (docs.holybro.com/power-module-and-pdb/power-module/power-module-setup).
- `RC_PROTOCOLS` bit (libraries/RC_Channel/RC_Channels_VarInfo.h): 9 = CRSF (ELRS and Crossfire receivers).
- `SERIALn_PROTOCOL` (libraries/AP_SerialManager): 2 = MAVLink2.
- All parameter names exist in `tests/data/arduplane_4.7.2_param_names.txt`.

## GPS (`gps_units`)
| Product | Mass | Power | Size | Price | Source |
|---|---|---|---|---|---|
| CubePilot Here3 | 48.8 g | not found | 68x68x16 mm | price not found (original; the Here3+ is $311.99 at Lumenier) | docs.cubepilot.org/user-guides/here-3/here-3-manual |
| CubePilot Here4 | 60 g with cable | not found | 68 x 16 mm | about $267.59 (RobotShop, 2026-12-01; no MSRP) | docs.cubepilot.org/user-guides/here-4/here-4-manual; docs.px4.io/main/en/dronecan/cubepilot_here4; robotshop.com/products/here-4-multiband-rtk-gnss |

Both have an onboard compass (ICM20948 / RM3100), DroneCAN, 5 V supply. No supply current is published.

## Airspeed (`airspeed_sensors`; FITTED by default on every design, user decision 2026-12-01)
ARSPD_TYPE 1 = I2C-MS4525D0, 8 = DroneCAN (libraries/AP_Airspeed, Plane-4.7.2). Retrieval 2026-12-01.
| Product | Bus / type | Mass | Power | Pitot | Price | Source |
|---|---|---|---|---|---|---|
| Matek ASPD-4525 | I2C / 1 | 3.5 g sensor board (kit adds pitot + tubing, not in mass) | not found (4-6 V supply per a listing) | not listed | about $46.99 (a US retailer, via search summary) | getfpv.com/matek-digital-airspeed-sensor-aspd-4525.html (403 to the fetch tool; figures from search summary) |
| Holybro MS4525DO | I2C / 1 | 3.5 g board only (third-party listing; Holybro gives no mass) | not found | not listed | about GBP 67.65 inc. VAT (UK retailer) | docs.holybro.com/peripherals/ms4525do-and-ms5525dso-i2c-airspeed-sensor (ARSPD_TYPE 1); readymaderc.com 86845 |
| Holybro DLVR-L10D | DroneCAN / 8 | 38.3 g incl. pitot and tubing; 29x35.5x16.5 mm | not found | in the mass | $109.00 (holybro.com) | holybro.com/products/high-precision-dronecan-airspeed-sensor-dlvr (search summary) |
| Matek DroneCAN DLVR-10 | DroneCAN / 8 (I2C mode: 9) | 4 g, 22x22x12.5 mm (pitot not stated) | about 60 mA at 4-6 V = 0.3 W at 5 V | not stated | price not found | ardupilot.org/plane/docs/common-matek-uavcan-dlvr.html |
| 3DR CAN Airspeed DLVR | DroneCAN / 8 | 12.2 g total (sensor 3 g, pitot 3.2 g, tubing); 18x19.3x13.5 mm | not found (4.5-5.5 V) | 94 x 4 mm, included | price not found | docs.3dr.com/accessories/airspeeds/airspeed-dlvr |
| CUAV SKYE 2 | DroneCAN / 8 | 25 g (another listing: 24.38 g) | not found | not listed | about $199.00 (GetFPV listing, via search summary) | getfpv.com/cuav-skye-2-airspeed-sensor.html (403; figures from search summary) |

Also seen, not catalogued: CUAV MS4525 set (28 g set / 3 g sensor on one listing, 17 g tube+sensor on another, $115 sold
out), mRo/3DR I2C MS4525DO (3.8 g sensor + 3.12 g pitot, $118.80), SIYI MS4525 (3 g excl. pitot, 4.5-5.5 V).
Gaps: no heated-pitot product was found for any bus (only a forum DIY nichrome suggestion), so no catalogue part
suits icing for a Group 3 aircraft; no pitot length is listed for most units; MS5525DSO (type 4) unread.

## Power modules (`power_modules`)
| Product | Mass | Max V | Max I | Monitor | Size | Price | Source |
|---|---|---|---|---|---|---|---|
| ARK PAB | 17.9 g | 33 V (regulator max) | 60 A continuous at 20 C | 21 (INA226) | 47.5x34.3x11.5 mm | price not found | docs.px4.io/main/en/power_module/ark_pab_power_module; ardupilot.org/plane/docs/common-ark-power-modules.html |
| Holybro PM06 V2 (2S-10S) | 24 g | 42 V (10S x 4.2) | 30 A as shipped (XT60/12 AWG lead; PCB 120 A) | 4, volt_mult 18.182, 36.364 A/V | 35x35x5 mm | price not found | docs.px4.io/v1.15/en/power_module/holybro_pm06_pixhawk4mini_power_module.html; Holybro PM06V2 manual |
| CSKY GaN DroneCAN PMU (4S-14S) | 140 g incl. cables | 58.8 V (14S x 4.2) | 200 A continuous (300 A burst 1 s) | 8 | 57.5x57.5x17.1 mm | price not found | ardupilot.org/plane/docs/common-csky-gan-pmu.html |

Not catalogued (no usable figure): ARK 12S PAB (15.5 g, 66 V regulator, but no battery-side current rating),
Holybro PM08-CAN (7-60.9 V, 200 A per a retailer summary, mass not read), CUAV HV PM (10-60 V, 60 A, PX4 docs only).

## RC receivers (`rc_receivers`)
| Product | Mass | Range | Price | Source |
|---|---|---|---|---|
| TBS Crossfire Nano RX | 0.5 g, 11x18x11 mm | 40 km ("full range") | $24.95, listed out of stock (2026-12-01) | team-blacksheep.com/products/prod:crossfire_nano_rx |
| Happymodel ES900RX (ELRS 868/915) | 0.6 g excl. antenna | no vendor range found | $15.99 (GetFPV, 2026-12-01) | getfpv.com Happymodel ES900RX listing |

RadioMaster RP1 (ELRS 2.4 GHz, 2.2 g incl. antenna, $18.99) was left out: no range or size found. No supply power found.

## Datalinks (`telemetry_links`)
| Product | Mass | power_w basis | Rated range | Size | Price | Source |
|---|---|---|---|---|---|---|
| Doodle Labs Nano2 Mesh Rider | 41 g (another Doodle page says 48.3 g) | 8 W peak (5 W average) | 50+ km | 46.9x35x20.7 mm | quote only (contact sales) | doodlelabs.com/product/nano-mesh-rider-radio |
| Doodle Labs OEM Mesh Rider | 102 g | 14 W peak (5 W receive) | 50+ km typical | 57x86x13 mm | quote only | doodlelabs.com/product/oem/ |
| DTC BluSDR-30 | 110 g (clamshell core; the DTC page says 85 g) | 7 W typical | up to 30 km | 95x60x15 mm | price not found | dtccodan.com/products/the-blusdr-family; Inertial Labs BluSDR-30 datasheet |
| DTC BluSDR-90-UL | 210 g | 120 W peak inrush (typical not stated) | over 150 km line of sight | 130x60x15 mm | price not found | dtccodan.com family page; everythingrf.com 957-2333-blusdr-90-ul |
| DTC BluSDR-200 | 5 kg (IP66 box) | 120 W typical (200 W peak) | up to 200 km | 254x210x71 mm | price not found | dtccodan.com family page; everythingrf.com 957-2333-blusdr-200 (supply 12-32 V) |

Doodle Mini OEM (34 g, 46x51x6.5 mm, 50+ km per a search summary) and Helix (no mass found) were left out: no power
figure. The ground unit is another radio of the same model; its mass is not documented separately (`ground_mass_kg` None).
Band is not stated on the DTC family page for -30/-90-UL/-200 (the catalogue says so). The `serial_protocol` of 2 (MAVLink2)
assumes the radio carries MAVLink over its serial/IP port; this was not verified per product.

## Gaps and honest limits
1. **190 km link:** only the BluSDR-200 (200 km rated, 5 kg, 120 W) reaches 1.25 x 150 km = 187.5 km. The next link,
   BluSDR-90-UL, is rated 150 km (covers up to a 120 km radius). Task 2 must refuse a design whose radius needs more
   than every link allows (200 km / 1.25 = 160 km radius).
2. **HV power modules:** the highest COTS module found is 14S (58.8 V, CSKY). The catalogue can build buses up to
   613 V (146S Li-ion, from the motor voltage ratings); no COTS power module covers the 24S/48S/96S HV classes. The
   selector must refuse or flag buses above 58.8 V; no figure was invented for a custom module.
3. Power draw of GPS, airspeed, power modules and receivers is not documented in any source read (None). Task 2/3
   must treat `power_w` None as "inside the avionics allowance" or add a named allowance.
4. Link `power_w` mixes peak, typical and average figures (basis per row above).
5. The UK price (airspeed MS4525DO) is in GBP and says so in the text.

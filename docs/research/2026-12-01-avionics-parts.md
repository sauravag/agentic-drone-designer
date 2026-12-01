# Avionics catalogue research (phase 2, task 1)

All pages retrieved 2026-12-01. Rows live in `src/schemas/avionics_catalog.py`. No compass or barometer table (both are
inside the Cube Orange+ and the ARK PAB). "None" / "price not found" in the catalogue = no readable page gave the
figure (never invented). Fix round 1 removed every figure that rested on a search summary of an unreadable page,
except the DTC rows flagged below. Prices are retailer snapshots (no MSRP) and say which retailer in the row text.

## ArduPilot enum values (Plane-4.7.2 source, retrieved 2026-12-01)
- `GPS1_TYPE`, 9 = DroneCAN: https://raw.githubusercontent.com/ArduPilot/ardupilot/Plane-4.7.2/libraries/AP_GPS/AP_GPS.cpp
- `ARSPD_TYPE`, 1 = I2C-MS4525D0, 3 = I2C-MS5525, 4 = I2C-MS5525 (0x76), 5 = I2C-MS5525 (0x77), 8 = DroneCAN,
  9 = I2C-DLVR-10in: https://raw.githubusercontent.com/ArduPilot/ardupilot/Plane-4.7.2/libraries/AP_Airspeed/AP_Airspeed_Params.cpp
- `BATT_MONITOR`, 4 = analog voltage and current, 8 = DroneCAN-BatteryInfo, 21 = INA2XX:
  https://raw.githubusercontent.com/ArduPilot/ardupilot/Plane-4.7.2/libraries/AP_BattMonitor/AP_BattMonitor_Params.cpp
- `RC_PROTOCOLS` bit 9 = CRSF: https://raw.githubusercontent.com/ArduPilot/ardupilot/Plane-4.7.2/libraries/RC_Channel/RC_Channels_VarInfo.h
- `SERIALn_PROTOCOL` 2 = MAVLink2: https://raw.githubusercontent.com/ArduPilot/ardupilot/Plane-4.7.2/libraries/AP_SerialManager/AP_SerialManager.cpp
- Analog divider 18.182 and 36.364 A/V (PM06): the Holybro PM06 V2-14S manual below.
- All parameter names exist in `tests/data/arduplane_4.7.2_param_names.txt`; the tests pin the value per named row.

## GPS (`gps_units`)
| Product | Mass | Power | Size | Price | Source |
|---|---|---|---|---|---|
| CubePilot Here3 | 48.8 g | not found | 68x68x16 mm | price not found (the Here3+ is a different product) | https://docs.cubepilot.org/user-guides/here-3/here-3-manual |
| CubePilot Here4 | 60 g with cable | not found | "16 x 68 mm" (a round puck): length 68 mm and height 16 mm only, width None | $267.59 (RobotShop) | https://docs.cubepilot.org/user-guides/here-4/here-4-manual ; https://docs.px4.io/main/en/dronecan/cubepilot_here4 ; https://www.robotshop.com/products/here-4-multiband-rtk-gnss |

Both have an onboard compass and 5 V supply; no supply current is published on those pages.

## Airspeed (`airspeed_sensors`; fitted by default on every design)
`mass_includes` on each row says what the mass covers. ARSPD_TYPE: 1 = MS4525, 8 = DroneCAN. Supply power taken as current x 5 V.
| Product | Bus / type | Mass and what it covers | Power | Pitot | Price | Source |
|---|---|---|---|---|---|---|
| Matek ASPD-4525 | I2C / 1 | 3.5 g, board only (kit adds a pitot tube, not in the mass) | not found (4-6 V) | included in the kit, size not listed | CAD 67.99 (RotorVillage) | https://rotorvillage.ca/matek-digital-airspeed-sensor-aspd-4525 |
| mRo I2C MS4525DO + pitot | I2C / 1 | 6.92 g = sensor 3.8 g + pitot 3.12 g (tubing mass not listed); 23x16x9.8 mm | 1-3 mA at 5 V: 0.015 W | add-on set, 2 ft PVC tubing, size not listed | $149.99 sensor + $26 pitot set (3DR store) | https://store.3dr.com/mro-i2c-airspeed-sensor-jst-gh-ms4525do/ |
| RMRC MS4525DO board | I2C / 1 | 3.5 g, board only (pitot and tubing sold separately); 20x21x13 mm | not found (4.5-5.5 V) | not included | $54.99 (ReadymadeRC) | https://www.readymaderc.com/products/details/86845-rmrc-digital-airspeed-sensor-for-pixhawk-ardupilot-inav-sensor-board-only |
| Holybro DLVR-L10D | DroneCAN / 8 | 38.3 g incl. pitot and tubing; 29x35.5x16.5 mm | about 100 mA at 4.75-5.25 V: 0.5 W | pitot 91.5 mm long (other dimension not clear) | $103.00, sold out (NewBeeDrone) | https://docs.holybro.com/peripherals/dlvr-airspeed-dronecan/overview ; https://newbeedrone.com/a/p/products/holybro-high-precision-dronecan-airspeed-sensor-dlvr |
| Matek DroneCAN DLVR-10 | DroneCAN / 8 (I2C mode 9) | 4 g, board only (pitot not stated); 22x22x12.5 mm | about 60 mA at 4-6 V: 0.3 W | not stated | price not found | https://ardupilot.org/plane/docs/common-matek-uavcan-dlvr.html |
| 3DR CAN Airspeed DLVR | DroneCAN / 8 | 12.2 g total with pitot and tubing (sensor 3 g, pitot 3.2 g); 18x19.3x13.5 mm | not found (4.5-5.5 V) | 94 x 4 mm, included | price not found | https://docs.3dr.com/accessories/airspeeds/airspeed-dlvr |
| CUAV SKYE 2 NANO | DroneCAN / 8 | 15 g (vendor listing; inclusions not stated); 32x33.4x18.5 mm | not found (4.75-5.3 V) | not listed | EUR 156.10 inc. VAT (HobbyDrone) | https://www.hobbydrone.cz/airspeed-sensor-cuav-skye-2-nano/ |

Removed in fix round 1 for lack of a readable page: the Holybro MS4525DO row (no Holybro mass or price page), the CUAV SKYE 2
($199, GetFPV page refused fetching), Matek ASPD-4525 US price. Gaps: no heated-pitot product found for any bus (only a forum
DIY suggestion), so no catalogue part is rated for icing on a Group 3 aircraft; MS5525DSO (type 4) unread.

## Power modules (`power_modules`)
| Product | Mass | Max V | Max I | Monitor | Size | Price | Source |
|---|---|---|---|---|---|---|---|
| ARK PAB | 17.9 g | 33 V (regulator max) | 60 A continuous at 20 C | 21 (INA226) | 47.5x34.3x11.5 mm | price not found | https://docs.px4.io/main/en/power_module/ark_pab_power_module ; https://ardupilot.org/plane/docs/common-ark-power-modules.html |
| Holybro PM06 V2-14S | 24 g | 58.8 V (2S-14S x 4.2) | 60 A rated (120 A under 60 s); the supplied XT60 / 12 AWG lead is only 30 A continuous | 4, volt_mult 18.182, 36.364 A/V | 35x35x5 mm | price not found | https://cdn.shopify.com/s/files/1/0604/5905/7341/files/PM06V2-14S_Power_Module__Manual.pdf (text read from the PDF) |
| CSKY GaN DroneCAN PMU (4S-14S) | 140 g with cables | 58.8 V (14S x 4.2) | 200 A continuous (300 A burst 1 s) | 8 | 57.5x57.5x17.1 mm | price not found | https://ardupilot.org/plane/docs/common-csky-gan-pmu.html |

Not catalogued: ARK 12S PAB (15.5 g, 66 V regulator, no battery-side current rating on https://docs.px4.io/main/en/power_module/ark_12s_pab_power_module),
Holybro PM08-CAN and CUAV HV PM (no readable page).

## RC receivers (`rc_receivers`)
| Product | Mass | Range | Price | Source |
|---|---|---|---|---|
| TBS Crossfire Nano RX | 0.5 g, 11x18x11 mm | 40 km ("full range", 868/915 MHz) | $24.95, listed out of stock (TBS) | https://www.team-blacksheep.com/products/prod:crossfire_nano_rx |
| Happymodel ES900RX (ELRS 868/915) | 0.6 g excluding antenna (from the product title) | none found | price not found | https://www.banggood.com/Happymodel-ExpressLRS-ELRS-ES900TX-915MHz-Ultra-Long-Range-Transmitter-Module-and-ES900RX-0_6g-Receiver-for-Radiomaster-TX16S-Jumper-T12-T16-T18-Transmitter-p-1814915.html |

The GetFPV ES900RX page ($15.99) and RadioMaster RP1 pages refused fetching, so no price or range from them. No supply power read for either receiver.

## Datalinks (`telemetry_links`)
One `power_w` basis for every link: the maximum draw the sources publish, stated per row in `power_basis`.
| Product | Mass | power_w (basis) | Rated range | Size | Price | Source |
|---|---|---|---|---|---|---|
| Doodle Labs Nano2 Mesh Rider | 41 g | 8 W (peak; 5 W average) | 50+ km typical | 46.9x35x20.7 mm | quote only (contact sales) | https://doodlelabs.com/product/nano-mesh-rider-radio |
| Doodle Labs OEM Mesh Rider | 102 g | 14 W (peak; 5 W receive) | 50+ km typical | 57x86x13 mm | quote only | https://doodlelabs.com/product/oem/ |
| DTC BluSDR-30 (clamshell core) | 110 g | 18 W (RMS at 100% data occupancy; 12 W at 25%; 10 A inrush excluded) | up to 30 km | 95x60x15 mm | price not found | https://inertiallabs.com/wp-content/uploads/2025/12/BluSDR-30-2W-BluSDR-Radio-Module.pdf (text read from the PDF); https://www.dtccodan.com/products/the-blusdr-family |
| DTC BluSDR-90-UL | 210 g module (heatsink assembly 300 g, 132x60x40 mm) | 120 W (peak inrush; 30-55 W typical at 5 MHz, 25-90% occupancy) | over 90 km line of sight | 130x60x15 mm | price not found | https://www.dtccodan.com/products/blusdr-90-ul |
| DTC BluSDR-200 | 5 kg (IP66 box) | 200 W (peak; 120 W typical) | up to 200 km | 254x210x71 mm | price not found | https://www.dtccodan.com/products/blusdr-200 (mass, size, range, power, 12-32 V supply) |

Corrected in fix round 2: the DTC family page table misaligned the BluSDR-90-UL range (150 km belongs to the 90-R); the 90-UL product page says over 90 km, so the row uses 90 km. The BluSDR-90-UL and BluSDR-200 product pages were read in full on 2026-12-01 (the everythingrf and defenseadvancement search-result text is no longer used). Doodle Mini OEM and Helix were left out (no power figure on a readable page). The ground
unit is another radio of the same model; its mass is not documented (`ground_mass_kg` None). The `serial_protocol` of 2
(MAVLink2) is supported by the BluSDR-30 datasheet ("SBUS and MAVLink protocols"); for the others it is assumed.

## Mid-range links (100-200 km class; added after the 72-80 km gap was reported)
Pages and PDFs read 2026-12-01. Range conditions are recorded as the page states them.
| Product | Mass | power_w (basis) | Rated range and its stated conditions | Size | Price | Source |
|---|---|---|---|---|---|---|
| Doodle Labs Mini Mesh Rider | 34 g | 8 W (peak; 5 W average); max Tx 1.6 W | 50+ km typical; antenna gain and other conditions not stated | 46x51x6.5 mm | quote only (contact sales) | https://doodlelabs.com/product/mini-oem-smart-radio |
| Doodle Labs Mini Mesh Rider + Boost S-Band | 394 g = 34 + 360 | 40 W = radio 8 W peak + Boost 32 W peak (Tx at 4 W; 16 W average at 50% Tx/Rx) | 100 km "operating range" of the Boost (4 W RF); the page states no antenna, altitude or terrain assumption and no LOS wording | not combined (Boost S-Band 85.6x74.6x23.1 mm) | quote only | https://doodlelabs.com/product/boost/ ; https://doodlelabs.com/product/mini-oem-smart-radio |
| Doodle Labs OEM Mesh Rider + Boost C-Band | 252 g = 102 + 150 | 46 W = radio 14 W peak + Boost 32 W peak | same 100 km Boost figure, conditions not stated | not combined (Boost C-Band 58.5x53.4x21.2 mm) | quote only | https://doodlelabs.com/product/boost/ ; https://doodlelabs.com/product/oem/ |
| DTC BluSDR-90-R | 1.45 kg | 120 W (peak inrush; 30-55 W typical at 5 MHz, 25-90% occupancy; 10 W RF) | "typically up to 90 km in line of sight", "depending on environment" (the datasheet footnote); antenna not stated | 200x160x36 mm incl. connectors | price not found | https://www.dtccodan.com/products/blusdr-90-r ; https://www.dtccodan.com/wp-content/uploads/2026/11/BluSDR-90-R-10W-BluSDR-Robust-Radio.pdf |
Notes:
- The family-page "150 km" was a misaligned table cell. The BluSDR-90-R page and datasheet (read) say 90 km, so it does not
  bridge the gap and is dominated by the 210 g BluSDR-90-UL (same 90 km); it is catalogued because it was asked for.
- The Boost pairs are the only sourced links of 1 kg or less that reach 100 km (covers 1.25 x 80 km exactly). The page names no
  radio and no range conditions; the pairing is by frequency band only (Mini: M1-M6 hex bands; OEM: lists NATO-C). Confirm the
  pairing with Doodle Labs before a bill of materials is final. The ground unit is a radio of the same model; the ground
  antenna is not stated.
- Excluded because no read page gave a range in km: Silvus StreamCaster SC4200EP / SL4200 (datasheets read: 425 g / 295 g,
  5-48 W / 4.8-17 W, up to 10 W RF, no range figure; https://silvustechnologies.com/wp-content/uploads/2026/03/StreamCaster-4200-SC4200EP-Enhanced-Plus-Datasheet.pdf ,
  https://silvustechnologies.com/wp-content/uploads/2021/04/StreamCaster-Lite-4200-SL4200-Datasheet-1.pdf), Microhard pMDDL2450 and
  pDDL1800 (brochure and pages read: 7 g, 1 W RF, no power or range in km; https://arkelectron.com/wp-content/uploads/2021/02/pMDDL2450.Brochure.Rev_.1.2.0.pdf ,
  https://microhardcorp.com/pDDL1800.php), Doodle Labs Helix (no spec page readable: no mass, power or range). Range was not
  derived from link budgets (that would be an invented figure).

## Gaps and honest limits
1. **190 km link / mid-range:** between 90 km and 200 km, only the Doodle Boost pairs (100 km, 252-394 g) are sourced, so radii up to 80 km are served by a light link; radii from 80 km to 160 km still need the 5 kg BluSDR-200. Only the BluSDR-200 reaches 1.25 x 150 km = 187.5 km. BluSDR-90-UL (90 km) covers radii up to 72 km; the Nano2 and OEM (50 km) up to 40 km; BluSDR-30 up to 24 km. Task 2 must refuse a radius beyond 160 km (200 km / 1.25).
2. **HV power modules:** the highest COTS module found is 14S (58.8 V). The catalogue can build buses up to 613 V
   (146S Li-ion, from the motor voltage ratings); no module covers the 24S/48S/96S classes. No figure was invented.
3. Supply power is None for GPS, receivers and power modules, and for four airspeed sensors; Task 2/3 need a rule for it.
4. No heated pitot product found; MS5525 data not read.
5. Several retailer and vendor pages refused fetching (403/429); figures that rested only on search summaries were dropped.

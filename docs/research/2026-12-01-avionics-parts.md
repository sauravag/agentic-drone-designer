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
| Doodle Labs Nano2 Mesh Rider | 41 g | 8 W (peak; 5 W average) | 50+ km typical ("HD video streaming"; no antenna or other conditions) | 46.9x35x20.7 mm | quote only (contact sales) | https://doodlelabs.com/product/nano-mesh-rider-radio |
| Doodle Labs OEM Mesh Rider | 102 g | 14 W (peak; 5 W receive) | 50+ km typical (the Doodle pages say "HD video streaming"; no antenna or other conditions) | 57x86x13 mm | quote only | https://doodlelabs.com/product/oem/ |
| DTC BluSDR-30 (clamshell core) | 110 g | 18 W (RMS at 100% data occupancy; 12 W at 25%; 10 A inrush excluded) | up to 30 km | 95x60x15 mm | price not found | https://inertiallabs.com/wp-content/uploads/2025/12/BluSDR-30-2W-BluSDR-Radio-Module.pdf (text read from the PDF); https://www.dtccodan.com/products/the-blusdr-family |
| DTC BluSDR-90-UL | 300 g = the datasheet's heatsink assembly (the as-installed cooled unit; the datasheet says "Cooling: External heatsink or fan required"). The bare module is 210 g. The datasheet does not say whether the 300 g includes the module (132 mm length suggests it does); if it is the heatsink alone the installed mass is 510 g. A fan alternative is not specified | 120 W (peak inrush; 30-55 W typical at 5 MHz, 25-90% occupancy) | datasheet: "typically up to 90 km line of sight", footnote "Depending on environment" | 132x60x40 mm (heatsink assembly; bare module 130x60x15 mm) | price not found | https://www.dtccodan.com/products/blusdr-90-ul ; https://www.dtccodan.com/wp-content/uploads/2026/11/BluSDR-90-UL-10W-BluSDR-Ultra-Light-Radio-Module.pdf |
| DTC BluSDR-200 | 5 kg (IP66 box) | 200 W (peak; 120 W typical) | up to 200 km | 254x210x71 mm | price not found | https://www.dtccodan.com/products/blusdr-200 (mass, size, range, power, 12-32 V supply) |

Range wording: the DTC family page header says "Over 150 km LOS" for the BluSDR-90-UL and -90-R, but the product pages and the datasheets (text read with macOS PDFKit) say "typically up to 90 km line of sight" with the footnote "Depending on environment"; the datasheets win, so those rows use 90 km. The 90-UL and BluSDR-200 product pages were read in full on 2026-12-01. Doodle Helix has no readable spec page and is left out; the Doodle Mini is catalogued (8 W peak read on its page). The ground
unit is another radio of the same model; its mass is not documented (`ground_mass_kg` None). The `serial_protocol` of 2
(MAVLink2) is supported by the BluSDR-30 datasheet ("SBUS and MAVLink protocols"); for the others it is assumed.

## Cooling rule for datalink masses
Rows carry the as-installed (cooled) mass where a datasheet requires cooling and gives a cooled mass. Only the BluSDR-90-UL
does ("External heatsink or fan required"; assembly 300 g, 132x60x40 mm). The BluSDR-90-R (IP68 rugged housing, 1.45 kg,
-20 to +55 C, no cooling requirement) and BluSDR-200 (IP66 box, 5 kg, -20 to +50 C, no cooling requirement) are enclosed
units whose listed mass is the whole unit. The BluSDR-30 clamshell core and BluSDR-6 datasheets only say their top
temperature rating ("+55 C" / "+50 C") needs "additional cooling", with no cooled mass given, so their masses are unchanged
(the BluSDR-6 row is the boxed variant).

## Mid-range links (added after the 72-80 km gap was reported)
Pages and PDFs read 2026-12-01 (PDF text extracted with macOS PDFKit). Range conditions as the page states them.
| Product | Mass | power_w (basis) | Rated range and stated conditions | Size | Price | Source |
|---|---|---|---|---|---|---|
| Doodle Labs Mini Mesh Rider | 34 g | 8 W (peak; 5 W average); max Tx 1.6 W | 50+ km typical ("HD video streaming" on the Doodle pages); antenna and other conditions not stated | 46x51x6.5 mm | quote only (contact sales) | https://doodlelabs.com/product/mini-oem-smart-radio |
| Doodle Labs Mini Mesh Rider + Boost S-Band (assumed pair) | 394 g = 34 + 360 | 40 W, "sum of the two maximum published draws" (radio 8 W peak + Boost 32 W peak; the peaks may not coincide and no combined figure is published) | 100 km, INFERRED (range_inferred=True): the Boost spec-table "operating range"; no radio+Boost range is published; antenna, LOS and ground end unstated | not combined (Boost S-Band 85.6x74.6x23.1 mm) | quote only | https://doodlelabs.com/product/boost/ ; https://doodlelabs.com/product/mini-oem-smart-radio |
| Doodle Labs OEM Mesh Rider + Boost C-Band (assumed pair) | 252 g = 102 + 150 | 46 W, same sum rule (radio 14 W peak + Boost 32 W peak) | 100 km, INFERRED, same conditions unstated | not combined (Boost C-Band 58.5x53.4x21.2 mm) | quote only | https://doodlelabs.com/product/boost/ ; https://doodlelabs.com/product/oem/ |
| DTC BluSDR-90-R | 1.45 kg | 120 W (peak inrush; 30-55 W typical; 10 W RF) | "typically up to 90 km line of sight", "Depending on environment"; antenna not stated | 200x160x36 mm incl. connectors | price not found | https://www.dtccodan.com/products/blusdr-90-r ; https://www.dtccodan.com/wp-content/uploads/2026/11/BluSDR-90-R-10W-BluSDR-Robust-Radio.pdf |
| DTC BluSDR-6 (boxed) | 62 g boxed, 56x54x11 mm (2.4 GHz boxed 60 g, 50x54x11 mm; core PCB 26 g, 56x48x7.7 mm). The boxed unit is used as the aircraft part (the protected variant) | 4 W (2x200 mW), 3 W (2x100 mW): typical, no peak published; DC 6-18 V | "short range applications up to 6 km"; conditions not stated | see mass | price not found | https://www.dtccodan.com/wp-content/uploads/2026/11/BluSDR-6-BluSDR-Radio-Module.pdf |
Notes:
- Boost pairs (user decision: selectable, flagged). The Boost page names no compatible radio, and the Mini and OEM pages
  mention Boost only as a navigation link; the pairing is by band only (Mini: M1-M6; OEM: the multiband option lists NATO-C,
  while its single-band option is 5.8 GHz; compatibility with the Boost MMCX input and Tx-gain range is not stated anywhere).
  The 100 km is the Boost spec-table figure; the pairs carry `range_inferred=True` and a `range_note`. The ground unit is
  ASSUMED to need a Boost too (ground unit = radio + Boost, ground mass = the sum); the pages are silent on the ground end.
  The 80 km Group 2 demo (needs 100 km) is covered only by these inferred rows; it is not covered by any published result.
- BluSDR-90-R is dominated by the BluSDR-90-UL (same 90 km, lighter), kept because it was asked for.
- BluSDR-6: the IO list has two USB ports (RNDIS Ethernet over USB) and GPIO, no serial port; "SBUS and MAVLink" support is
  therefore carried over USB/RNDIS, and `serial_protocol` 2 means MAVLink2 on that link (as for the other radios).
- Excluded because no read page gave a range in km: Silvus StreamCaster SC4200EP / SL4200 (datasheets read: 425 g / 295 g,
  5-48 W / 4.8-17 W, up to 10 W RF, no range figure; https://silvustechnologies.com/wp-content/uploads/2026/03/StreamCaster-4200-SC4200EP-Enhanced-Plus-Datasheet.pdf ,
  https://silvustechnologies.com/wp-content/uploads/2021/04/StreamCaster-Lite-4200-SL4200-Datasheet-1.pdf), Microhard pMDDL2450 and
  pDDL1800 (brochure and pages read: 7 g, 1 W RF, no power or range in km; https://arkelectron.com/wp-content/uploads/2021/02/pMDDL2450.Brochure.Rev_.1.2.0.pdf ,
  https://microhardcorp.com/pDDL1800.php), Doodle Labs Helix (no spec page readable). Range was not derived from link budgets.

## Gaps and honest limits
1. **190 km link / mid-range:** between 90 km and 200 km, only the assumed Doodle Boost pairs (100 km, inferred, 252-394 g) reach 100 km with a light link, so radii up to 80 km are served by a light link only on that inference; radii from 80 km to 160 km still need the 5 kg BluSDR-200. Only the BluSDR-200 reaches 1.25 x 150 km = 187.5 km. BluSDR-90-UL (90 km) covers radii up to 72 km; the Nano2 and OEM (50 km) up to 40 km; BluSDR-30 up to 24 km. Task 2 must refuse a radius beyond 160 km (200 km / 1.25).
2. **HV power modules:** the highest COTS module found is 14S (58.8 V). The catalogue can build buses up to 613 V
   (146S Li-ion, from the motor voltage ratings); no module covers the 24S/48S/96S classes. No figure was invented.
3. Supply power is None for GPS, receivers and power modules, and for four airspeed sensors; Task 2/3 need a rule for it.
4. No heated pitot product found; MS5525 data not read.
5. Several retailer and vendor pages refused fetching (403/429); figures that rested only on search summaries were dropped.

## Wiring and connectors (phase 2, task 5; retrieved 2026-12-01)
Used by `src/tools/electrical/ampacity.py` (routed wiring, `electrical/connections.csv`).

| Figure | Value | Source |
|---|---|---|
| Ampacity per AWG | PowerStream "chassis wiring" column (single conductor in free air), 26 AWG 2.2 A ... 4/0 380 A (table unchanged from the sizing estimate) | https://www.powerstream.com/Wire_Size.htm |
| Silicone wire mass per metre | 24/22/20/18/16/14/12 AWG: 6.3/9.2/12.3/15.5/21.0/29.7/43.2 g/m total (12 AWG copper 32.6 g/m); UL (AWM) 600 V, 200 degC | HELUKABEL single core UL Style 3135 datasheet (06.09.2021, text read from the PDF): https://assets-cdn.helukabel.com/suppliers/Helukabel/documents/db/HELUKABEL_M47021_EN_GB.pdf |
| XT60 / XT90 / AS150 / AS300 continuous (burst 1 min) | 30 A (60) on 12 AWG / 45 A (90) on 10 AWG / 75 A (150) on 8 AWG / 150 A (300) on 6 AWG; 4 h, temperature rise < 60 degC | Holybro "Connector & Wire Rating", citing the genuine AMASS table: https://docs.holybro.com/power-module-and-pdb/power-module/connector-and-wire-rating |
| XT30 continuous (momentary) | 15 A (30 A) on 18 AWG | AMASS data sheets as quoted by Unmanned Tech: https://www.unmannedtechshop.co.uk/blogs/knowledge-base/fpv-drone-battery-connector-guide-xt30-xt60-xt90-ratings |
| HV threshold | 60 V DC (voltage class A); above it touch-protected connectors | ISO 6469-3 voltage classes (standard, not fetched) |
| Peripheral rail / harness connector | 5 V, JST-GH | Pixhawk Connector Standard DS-009 (https://github.com/pixhawk/Pixhawk-Standards) |

Estimates and limits (labelled in the code and in the table's `note` column):
1. Gauges heavier than 12 AWG have no row in the HELUKABEL sheet: copper x 43.2/32.6 (the 12 AWG total-to-copper ratio).
2. 26 AWG (the signal gauge) has no row: the 24 AWG figure (6.3 g/m per conductor) is used as an upper bound. No sourced
   g/m for thin hobby silicone or JST-GH harness wire was found (Turnigy/HobbyKing and Digi-Key listings give diameters,
   not mass). This upper bound is most of the gap between routed and estimated wiring on Group 1 designs.
3. AMASS listings give XT30/XT60/XT90 a 500 V DC rating (secondary listings only, e.g. TME/LCSC; the AMASS catalogue PDF
   was not readable). The rule does not rely on it: above 60 V the table names a builder-supplied, touch-protected
   connector with the bus voltage and current ("price not found") instead of an XT/AS part.
4. No sourced servo current: servo leads carry no current in the table (servos stay in the systems allowance).

### Fix round 1 additions (Task 5 review; retrieved 2026-12-01/02)
| Figure | Value | Source |
|---|---|---|
| Bundle derate | multiplier on the single-wire rating at 100 % bundle loading: 2 wires 0.825, 3 0.725, 4 0.66, 5 0.61, 6 0.5725, 7 0.54, 8 0.5125 | MIL-W-5088L p. 48, as transcribed in https://gist.github.com/depwl9992/470aff7caf69c9c7cd7da511ebd24052 (not checked against the original). Applied to the PowerStream free-air chassis column (mixed bases: an estimate, labelled in each power/feed row's note) |
| Short-time wire rating | none sourced | the peak (installed-peak hover point) is checked against the same derated continuous rating (conservative, ruling T5-6); a pair no gauge carries is split into up to 4 parallel pairs |
| Connector burst | XT60 60 A, XT90 90 A, AS150 150 A, AS300 300 A (1 min); XT30 30 A momentary | Holybro / AMASS and Unmanned Tech rows above |
| Voltage drop limits | 3 % continuous, 5 % peak, of the end-of-reserve voltage | NEC (NFPA 70) 210.19(A) informational note practice (3 % branch / 5 % total), adopted as an estimate for aircraft DC wiring |
| Copper resistivity | 1.724e-8 ohm m at 20 degC | IEC 60028 (international annealed copper standard) |
| HV insulation floor | 24 AWG (the thinnest HELUKABEL UL 3135 row with the 600 V rating) | datasheet above; the 26 AWG row is not listed |

26 AWG mass per metre: still no sourced figure (HELUKABEL's SiF 0.14 mm2 sheet gives copper weight only); the 24 AWG row
(6.3 g/m per conductor) is used as an upper bound and every 26 AWG row carries "mass per metre is an estimate".

### Fix round 2 (ruling T5-11; retrieved 2026-12-02)
- Bundle derate: the original MIL-W-5088L (10 May 1991) was read from
  https://everyspec.com/MIL-SPECS/MIL-SPECS-MIL-W/MIL-W-5088L_11283/ (download.php?spec=MIL-W-5088L.011283.PDF).
  Its figure 4 ("bundle derating curves") is an image whose values are not in the text. The worked examples in 6.7
  (pp. 39-40) are in the text: 12 wires at 100 % loading give 0.43, and 35 wires at 20 % give 0.52. The gist
  transcription gives 0.43 and 0.5225, so both match. The 2-8 wire values at 100 % used in the code are read from the
  transcription only and stay labelled an estimate. 3.8.8.2 also sets the basis used here: ambient plus the current's
  rise must not exceed the conductor's temperature rating.
- Transient heating (adiabatic), with these constants:
  - copper resistivity 1.724e-8 ohm m at 20 degC and 0.00393 /K: IEC 60028 annealed copper standard;
  - copper specific heat 385 J/(kg K) and density 8960 kg/m^3: CRC Handbook of Chemistry and Physics (standard values,
    not re-fetched);
  - insulation limit 200 degC: the HELUKABEL UL 3135 datasheet above (-60 to +200 degC).
  The heating time is the ESC burst window (10 s, `match_search.ESC_BURST_DURATION_S`, labelled an estimate there).
  The starting temperature model is an estimate: 40 degC ambient plus a 60 degC rise at the derated rating, scaled with
  current squared. The 60 degC is the AMASS/Holybro continuous-rating criterion.
- 26 AWG mass per metre: searched again (UL 3135 silicone hook-up wire: Daburn 2616, Alpha Wire, IEWC UL 3132). No
  readable datasheet gives a weight, and the Daburn HTML datasheet page returned 410. The 24 AWG row stays as a
  labelled upper bound. 28 AWG is not used.

## Final-review fixes (rulings F-1 and F-2; retrieved 2026-12-02)

### Input-voltage ranges of the bus-fed loads (F-1)
Datasheet text extracted with macOS PDFKit; product page for the BluSDR-200.
| Product | Input range | Source |
|---|---|---|
| DTC BluSDR-6 | "6V to 18V reverse polarity protected" | https://www.dtccodan.com/wp-content/uploads/2026/11/BluSDR-6-BluSDR-Radio-Module.pdf |
| DTC BluSDR-30 | "DC input 8-17V overvoltage protected up to 30V" (8-17 V used) | https://inertiallabs.com/wp-content/uploads/2025/12/BluSDR-30-2W-BluSDR-Radio-Module.pdf |
| DTC BluSDR-90-UL | "DC input 10-32V" | https://www.dtccodan.com/wp-content/uploads/2026/11/BluSDR-90-UL-10W-BluSDR-Ultra-Light-Radio-Module.pdf |
| DTC BluSDR-90-R | "DC input 10-32V" | https://www.dtccodan.com/wp-content/uploads/2026/11/BluSDR-90-R-10W-BluSDR-Robust-Radio.pdf |
| DTC BluSDR-200 | "12 to 32V (28V nominal)" | https://www.dtccodan.com/products/blusdr-200 |
| Doodle Labs Nano2 / OEM / Mini, Boost S/C | not stated on the product pages read (None) | the pages listed under Datalinks; https://doodlelabs.com/product/boost/ |
A search hit (manuals.plus copy of a Mini OEM datasheet) says 5 V +/- 5 %, but it is a third-party copy of one variant and
was not taken. Payloads and the companion computer: no input range read (None). A part without a range takes a
builder-supplied regulated rail (`src/tools/electrical/supply_rails.py`); the regulator mass is an estimate.

### Flight-controller power-monitor ports (F-2)
- Cube Orange+ (standard / ADS-B carrier): POWER1 and POWER2 pins 3-4 "CURRENT" and "VOLTAGE" (up to +3.3 V, analog);
  "CAN1&2" (DroneCAN): https://ardupilot.org/copter/docs/common-thecubeorange-overview.html
- ARK Jetson PAB carrier: POWER1/2/3 6-pin Molex CLIK-Mate with I2C1/I2C2/I2C3 SCL/SDA (no analog pins):
  https://docs.arkelectron.com/products/flight-controller/jetson-pabs/ark-jetson-pab-carrier/hardware/pinout.md ;
  CAN1, CAN2: https://docs.arkelectron.com/products/flight-controller/jetson-pabs/ark-jetson-pab-carrier/hardware.md
- ARK PAB power module: TI INA226 over I2C, output "Matches ARK PAB Carrier Power Pinout":
  https://docs.px4.io/main/en/power_module/ark_pab_power_module
- `BATT_I2C_BUS` 1 for the ARK carrier's POWER1: ArduPilot Plane-4.7.2 `libraries/AP_HAL_ChibiOS/hwdef/ARKV6X/hwdef.dat`
  ("define HAL_BATTMON_INA2XX_BUS 1", "HAL_BATT_MONITOR_DEFAULT 21", I2C_ORDER I2C4 I2C1 I2C2 I2C3). The parameter is
  the INA2XX backend's `I2C_BUS` (`libraries/AP_BattMonitor/AP_BattMonitor_INA2xx.cpp`), shown only with BATT_MONITOR 21,
  so it was added to tests/data/arduplane_4.7.2_param_names.txt (a default-configuration dump that lacked it).
- 24 AWG: PowerStream chassis wiring 3.5 A, 0.205 mm2 (https://www.powerstream.com/Wire_Size.htm), added to the gauge
  table (final review M4).

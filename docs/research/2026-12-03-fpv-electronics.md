# FPV electronics and ground kit: flight controllers, GPS, ELRS receivers, cameras, VTXs, antennas, goggles (Task 7)

Retrieved 2026-12-04, from maker pages only. Every flight controller also has its ardupilot.org board page. The
makers are SpeedyBee (speedybee.com), Holybro (holybro.com and docs.holybro.com), HGLRC (hglrc.com), RadioMaster
(radiomasterrc.com), RunCam (runcam.com), CaddxFPV (caddxfpv.com), Skyzone (skyzonefpv.com) and BETAFPV
(betafpv.com). Every row is in `src/schemas/fpv_catalog/electronics.py`. Each source's `note` holds the maker's text
as a literal string, typed apart from the figures it backs (review I2). Spec tables and lists joined into one line
are labelled "transcribed from …". The per-row sections below give every field with the text behind it (M2).

## Rules applied

- **Flight controllers** (spec §6, §7.3). Only F405 or H743 boards that have an ardupilot.org board page and a
  firmware sub-folder named on that page. `ardupilot_board` is that sub-folder label, the firmware target name,
  quoted from the ArduPilot page, which is cited for `ardupilot_board` and `has_analog_osd` (test
  `test_every_fc_cites_its_ardupilot_board_page`). Mass, cell range, mount and MCU come from the maker. Where the two
  differ, the conservative figure is used: the Kakute H7 V2 is 3S–8S (Holybro) rather than ArduPilot's "2S - 8S", and
  the SpeedyBee F405 V4 is 10.5 g (SpeedyBee) rather than ArduPilot's 9.6 g.
- **Mounts.** The catalogue has two flight controllers at each stack mount, 30.5×30.5 and 20×20, so every Task 6 ESC
  mount has a flight controller (test `test_every_esc_mount_has_a_flight_controller`).
- **GPS** (spec decision: M10 class with compass). The schema refuses a GPS without a compass. Only a page that
  names a u-blox M10 receiver counts (ruling FR-18), so the role has 2 options and is a declared gap (see Gaps).
- **Receivers** (spec decision: ELRS used as CRSF input). All are RadioMaster 2.4 GHz ExpressLRS receivers. RP1 and RP3
  print "Bus interface: CRSF". The RP2 page uses the same "FW Target: RadioMaster RP1/2 2400 RX" as the RP1.
- **Video** (spec decision: analog only). The cameras are analog CVBS cameras and the VTXs are 5.8 GHz analog
  transmitters.
- **VTX power levels.** `power_levels_mw` holds the maker's numbered levels. Pit mode (0.5 mW or "PIT") is left out
  because it is not a flying level. The SpeedyBee TX ULTRA's last level is printed as "Max mW", with no number, so it
  is left out too (see that row).
- **DC draw.** A draw is set only where the maker prints a current at a stated voltage. It is V × I, and where the maker
  gives several pairs, the largest. Phoenix 2: "200mA@5V; 85mA@12V" gives max(1.00, 1.02) = 1.02 W. Phoenix 2 SE:
  "200mA@5V; 80mA@12V" gives max(1.00, 0.96) = 1.00 W. TX ULTRA: "12V @ 90~560mA" gives 12 × 0.560 = 6.72 W, at the top
  of the printed range, which is the highest power level (plan call: flight time uses the top published level).
  Holybro's GPS line "Less than 200mA @ 5V" is a bound, not a published draw, so GPS `power_w` stays None. Every other
  `power_w` and `max_level_power_w` stays None: no flight controller, receiver, the Ratel Pro, the HGLRC VTXs or the
  Atlatl publishes one.
- **Antennas.** All four VTXs use MMCX, so the three antennas are MMCX (test `test_every_vtx_connector_has_an_antenna`).
  The connector is stored as "MMCX". The maker's variant text stays in the note: "MMCX-J" (straight jack), "MMCX" and
  "MMCX-L" (L-angle) all mate with an MMCX socket.
- **Camera size class.** Every camera is the 19 mm "micro" body. `size_class` = "19x19 mm", from the printed front
  dimensions.
- **Goggles** are a ground-kit item (spec §7.6). Each is an analog 5.8 GHz 48-channel receiver goggle.
- **Prices.** Exact rows are in `data/prices/avionics.csv`, with `item_key` = catalogue name, taken from the maker's
  own store. Each note records the USD evidence (FR-17): Shopify stores carry `Shopify.currency =
  {"active":"USD","rate":"1.0"}`, and most also carry `"currencyCode":"USD"` structured data or `og:price:currency`
  USD. SpeedyBee (BigCommerce) shows `US$` and `"priceCurrency" content="USD"`. Its FC-only prices are options on the
  stack page, so they were read from the store's own option endpoint (`/remote/v1/product-attributes/<product_id>`),
  which returns the option's SKU and `"currency":"USD"`. Sale prices are the price shown on the read date. Rows that
  were out of stock or sold out that day say so in their note.

## Flight controllers

### SpeedyBee F405 V4 30x30 Flight Controller
- Maker page https://www.speedybee.com/speedybee-f405-v4-bls-55a-30x30-fc-esc-stack/ (spec table, transcribed):
  `mcu` "MCU | STM32F405"; `cells_min`/`cells_max` "Power Input | 3S - 6S Lipo(…)"; `mount_pattern` "Mounting | 30.5 x
  30.5mm( 4mm hole diameter)"; `mass_kg` "Weight | 10.5g".
- ArduPilot https://ardupilot.org/copter/docs/common-speedybeef4-v3.html: `ardupilot_board` "Firmware for this board
  can be found here in sub-folders labeled “speedybeef4v3” or “speedybeef4v4”." gives `speedybeef4v4`.
  `has_analog_osd` "The SpeedyBee F405 v3 has an on-board OSD using OSD_TYPE = 1 (MAX7456 driver)." The page covers V3
  and V4 and lists "9.6g". The maker's 10.5 g is used.

### SpeedyBee F405 Mini 20x20 Flight Controller
- Maker page https://www.speedybee.com/speedybee-f405-mini-bls-35a-20x20-stack/ (FC spec table, transcribed): `mcu`
  "MCU | STM32F405"; cells "Power Input | 3-6S LiPo. …"; `mount_pattern` "Mounting | 20 x 20mm 3.5mm hole diameter …";
  `mass_kg` "Weight | 9.6g".
- ArduPilot https://ardupilot.org/copter/docs/common-speedybeef405-mini.html: `ardupilot_board` "sub-folders labeled
  “SpeedyBeeF405Mini”"; `has_analog_osd` "supports using its internal OSD using OSD_TYPE 1 (MAX7456 driver)".

### Holybro Kakute H7 V2
- Maker docs https://docs.holybro.com/fpv-flight-controller/kakute-h7-v2/overview (spec list, transcribed): `mcu`
  "MCU - STM32H743 …"; cells "Battery input voltage: 3S-8S"; `mount_pattern` "Mounting - 30.5 x 30.5mm/Φ4mm hole with
  Φ3mm Grommets"; `mass_kg` "Weight - 8g".
- ArduPilot https://ardupilot.org/copter/docs/common-holybro-kakuteh7-v2.html: `ardupilot_board` "sub-folders labeled
  “KakuteH7v2”"; `has_analog_osd` "The KakuteH7 supports OSD using OSD_TYPE 1 (MAX7456 driver)." The page also says
  "2S - 8S Lipo input voltage". Holybro's narrower 3S–8S is used.

### Holybro Kakute H7 Mini v1.5
- Maker docs https://docs.holybro.com/fpv-flight-controller/kakute-h7-mini/overview (spec list, transcribed): `mcu`
  "MCU - STM32H743 …"; cells "Battery input voltage: 2S-6S"; `mount_pattern` "Mounting - 20 x 20mm, Φ3.6mm hole …";
  `mass_kg` "Weight – 5.5g".
- IMU name (review M4): the store's option text says "v1.5 (ICM-42688)", while the docs print "ICM-42699-P (v1.5)".
  Both are Holybro's own text, kept as printed. The IMU is not a catalogue figure.
- ArduPilot https://ardupilot.org/copter/docs/common-holybro-kakuteh7mini.html: `ardupilot_board` "“KakuteH7Mini” (v1.1
  & v1.5) and “KakuteH7Mini-Nand” (v1.3)". The v1.5 is the version on sale, so the board is `KakuteH7Mini`.
  `has_analog_osd` "supports OSD using OSD_TYPE 1 (MAX7456 driver)".

## GPS units

### Holybro Micro M10 GPS (w/o case)
https://holybro.com/products/micro-m10-gps (spec table, transcribed): `gnss` "GNSS Receiver | Ublox M10"; `has_compass`
"Compass | IST8310 or IST8308"; `mass_kg` "Weight | - 14g (w/o Case) - 16g (With Case)". The 14 g is the uncased
module, which is the option priced. Power "Less than 200mA @ 5V" is a bound, not used.

### Holybro M10 GPS
https://holybro.com/products/m10-gps (spec table, transcribed): `gnss` "Ublox M10"; `has_compass` "IST8310 or
IST8308"; `mass_kg` "Weight | 32g" (a "φ50 x14.4 mm" puck with buzzer and safety switch, heavy for a small quad).

### HGLRC M100 PRO GPS (not catalogued, ruling FR-18)
https://www.hglrc.com/products/hglrc-m100-pro-gps prints "QMC5883L compass" and "Chip: B101 (10th generation
chip)" with "Protocol: UBX", but never names u-blox M10. Counting it as M10 class would be an inference, so it was
dropped along with its price row.

## Receivers

### RadioMaster RP1 V2 ExpressLRS 2.4GHz Nano Receiver
https://radiomasterrc.com/products/rp1-expresslrs-2-4ghz-nano-receiver (spec list, transcribed): `protocol` "Item: RP1
Nano ExpressLRS 2.4ghz Receiver" and "Bus interface: CRSF"; `band` "Frequency Range: 2.404 - 2.479 Ghz"; `mass_kg`
"Weight: 2.2g (Including antenna)".

### RadioMaster RP2 V2 ExpressLRS 2.4GHz Nano Receiver
https://radiomasterrc.com/products/rp2-expresslrs-2-4ghz-nano-receiver: `protocol` "Item: RP2 Nano ExpressLRS 2.4ghz
Receiver"; `band` "2.404 - 2.479 Ghz"; `mass_kg` "Weight: 0.55g (On Board antenna)".

### RadioMaster RP3 V2 ExpressLRS 2.4GHz Diversity Receiver
https://radiomasterrc.com/products/rp3-expresslrs-2-4ghz-nano-receiver: `protocol` "Item: RP3 Diversity Receiver" with
"ExpressLRS v3.0 pre-installed" and "Bus interface: CRSF"; `band` "2.404 - 2.479 Ghz"; `mass_kg` "Weight: 4.6g
(Including two antenna)".

## Cameras

### RunCam Phoenix 2
https://runcam.com/products/runcam-phoenix-2 (spec table, transcribed): `mass_kg` "Weight | 9g"; `size_class`
"Dimensions | 19mm*19mm*19mm" (re-read on the maker page 2026-12-04; retailer copies of the table print 19×19×20
  mm, review M2; the maker's text is kept, and size_class uses only the 19×19 front); `power_w` "Current | 200mA@5V; 85mA@12V" gives 1.02 W.

### RunCam Phoenix 2 Special Edition
https://runcam.com/products/runcam-phoenix-2-special-edition: `mass_kg` "Weight | 8.6g"; `size_class` "Dimensions |
19×19×22mm"; `power_w` "Current | 200mA@5V; 80mA@12V" gives 1.00 W.

### CaddxFPV Ratel Pro Analog Camera
https://www.caddxfpv.com/products/caddxfpv-ratel-pro-analog-camera: `mass_kg` "Weight | 9.5g"; `size_class`
"Dimensions | 19mm*19mm*27mm". No current is published, so `power_w` is None.

## VTXs

### SpeedyBee TX ULTRA
https://www.speedybee.com/speedybee-tx-ultra/ (spec table, transcribed): `power_levels_mw` "Output Power | PIT / 25mW
/ 200mW / 800mW / Max mW" gives (25, 200, 800). `max_level_power_w` "Working Current | 12V @ 90~560mA" gives 6.72 W
(the "Max" level, whose mW is not printed). `antenna_connector` "Antenna Connector | MMCX"; `mount_pattern` "PCB Size
| 29mm*28mm*6mm @ 20*20mm M2 holes"; `mass_kg` "Weight | 7g (without antenna)".

### HGLRC Zeus 5.8G 2.5W VTX
https://www.hglrc.com/products/hglrc-zeus-vtx-2-5w-high-power-5-8g-image-transmission-adjustable-power-aerial-photography-travel-fpv:
`power_levels_mw` "Output power: PIT/25/200/800/1600mW/2500mW"; `antenna_connector` "Antenna interface: MMCX";
`mount_pattern` "Installation hole position: 30.5*30.5*M3"; `mass_kg` "Weight: 19.6g". No current is published.

### HGLRC 5.8G VTX PRO 1.6W
https://www.hglrc.com/products/5-8g-vtx-pro-1-6w-for-fpv-racing-drone: `power_levels_mw` "Output
power：PIT/25/400/800/1.6W" gives (25, 400, 800, 1600). `antenna_connector` "Antenna interface：MMCX"; `mount_pattern`
"Installing Hole：20X20.M2"; `mass_kg` "Weight：13g". No current is published.

### Holybro Atlatl HV V2
https://holybro.com/products/atlatl-hv-v2 (also its linked manual): `power_levels_mw` "Output Power: 0.5 mW (pit
mode), 25 mW, 200 mW, 500 mW, 800 mW" gives (25, 200, 500, 800). `antenna_connector` "Antenna Connector: MMCX";
`mount_pattern` "Mounting Holes: Standard 30.5mm square to center of holes"; `mass_kg` "Weight: 9.3g". Neither the page
nor the manual gives a current.

## Antennas

### HGLRC 80mm 5.8G MMCX Linear 2dBi Antenna
https://www.hglrc.com/products/80mm-5-8g-mmcx-j-linear-2dbi-fpv-omni-directional-antenna-for-rc-drone: `connector`
"Connector : MMCX-J"; `mass_kg` "Weight : 1.4g".

### HGLRC 5.8G ANGLE MMCX Linear 2dBi Antenna
https://www.hglrc.com/products/hglrc-5-8g-angle-mmcx-linear-2dbi-omni-directional-antenna-for-rc-drone: `connector`
"Connector : MMCX"; `mass_kg` "Weight : 2.1g".

### RunCam 5.8 GHz Antenna (MMCX-L)
https://runcam.com/products/runcam-5-8-ghz-antenna. The spec table is published as the page's og:description, with
two columns (MMCX-L, IPEX): "Connector MMCX-L IPEX … net weight 3g 1.5g". The MMCX-L column gives `connector` MMCX and
`mass_kg` 3 g. The store lists it under "Digital System", but it is a 5.5–6.0 GHz LHCP antenna, so it works with the
analog 5.8 GHz VTXs.

## Goggles

### Skyzone Cobra X V4 5.8G (48CH)
https://www.skyzonefpv.com/products/skyzone-cobra-x-v4-fpv-lcd-screen-analog-goggles-with-steadyview-receiver-dvr-head-tracker:
`receiver` "Receiver: 5.8Ghz 48CH SteadyView Receiver"; `mass_kg` "Weight: 332g". The 5.8G(48CH) version is
catalogued. A 5G(56CH) option is also sold.

### Skyzone SKY04X PRO
https://www.skyzonefpv.com/products/sky04x-pro: `receiver` "Receiver: 5.8Ghz 48CH V3.3 Steadyview Receiver";
`mass_kg` "Weight: 267g". **Mass basis (review M1):** the kit ships with "1x Steadyview V3.3 Receiver Module" and
"2x 5.8GHz 2dB antennas", but the maker's 267 g is the bare goggle. Oscar Liang's review
(https://oscarliang.com/skyzone-sky04x-pro/) prints "Weight: 267g (without module and antenna), 340g with module and
antennas". The shipped kit is therefore 340 g. That figure is not from the maker, so the catalogue keeps the maker's
267 g (bare goggle) and cites the review as a second source recording the 73 g shortfall. Goggles are ground kit and
do not affect flight mass. The SKY04L page also gives 267 g without saying whether the module is included. It is an OLED goggle with an analog receiver module, and it can also take a digital VRX.

### Skyzone SKY04L
https://www.skyzonefpv.com/products/sky04l: `receiver` "Receiver: 5.8Ghz 48CH V3.3 Steadyview Receiver"; `mass_kg`
"Weight: 267g".

### BETAFPV VR04 FPV Goggles
https://betafpv.com/products/vr04-fpv-goggles: `mass_kg` "Weight: 425g±10g" (425 g taken); `receiver` "Supported
Channel: 48CH" and "The VR04 FPV Goggles support 5.8G and 48 channels."

## Gaps

`ELECTRONICS_GAPS` declares one role:

- `gps`: 2 options (Holybro Micro M10, Holybro M10). Ruling FR-18: the HGLRC M100 PRO is not counted (see its entry).
  Searched and not usable: the Matek M10Q-5883 page (mateksys.com) redirects automated readers to google.com, and
  the Foxeer M10Q-120, M10Q-180 and M10Q-250 pages (foxeer.com) redirect them to the home page. The HGLRC M100-5883
  page prints its spec only as images. The HGLRC M100_MINI has no compass. The GEPRC (HTTP 520) and Flywoo
  (Cloudflare challenge) stores refused the reads.

Other parts searched and left out (no role short):

- **VTX.** The RushFPV Tank III Ultimate and Max Solo pages print their specs only as images, and TBS Unify Pro32 HV
  (team-blacksheep.com) loads its specs by script. None of them could be transcribed.
- **Cameras.** The CaddxFPV Ratel 2 and Ant pages print their specs as images.
- **Antennas.** The RushFPV Cherry 2 page has no mass. The Lumenier AXII 2 page (getfpv.com) refused the read
  (Cloudflare). The HGLRC "5.8GHz Omnidirectional" page has no mass.
- **DC draws.** Not published for any flight controller, receiver, the Ratel Pro, or three of the four VTXs (see Rules).

## Unpriced parts

None. Every row has an exact USD row in `data/prices/avionics.csv`.

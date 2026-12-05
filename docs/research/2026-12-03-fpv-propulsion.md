# FPV propulsion: motors, propellers, maker thrust tables, 4-in-1 ESCs and packs (Task 6)

Retrieved 2026-12-04 from maker pages only: EMAX (shop.emaxmodel.com), Hobbywing (hobbywing.com product pages and
the technical-parameter PDFs and manuals they link), HQProp (hqprop.com) and CNHL (chinahobbyline.com, CNHL's own
store). Every row is in `src/schemas/fpv_catalog/{motors,propellers,thrust_tables,escs,packs}.py`. Each source's
`note` holds the maker's text as a literal string, typed separately from the figures it backs (review I2). Where the
text is a table or spec list joined into one line, the note says "transcribed from <page/table>". The per-row
sections below list every field with the text that backs it (M2), labelled "Transcribed" for those notes.
`PROPULSION_GAPS` lives in `src/schemas/fpv_catalog/motors.py` (ruling FR-5).

## Rules applied

- **Admission (motor).** A motor needs a published KV, internal resistance, no-load (idle) current, maximum current,
  mass and rated cells. A motor missing any of these is left out and listed below. Nothing is estimated.
- **Admission (propeller).** A propeller needs a published diameter, pitch, blade count and mass. The generic BEMT
  blade is used (spec §10.3), so chord and twist are not needed. HQProp prints pitch without a unit. It is taken in
  inches, as in the product designation ("7X3.5X3" = 7 in × 3.5 in, 3 blades).
- **Size class** (FR-1). A propeller's class is its diameter rounded half-up, so class c holds [c − 0.5, c + 0.5) in.
  A 2.8-inch propeller is class 3.
- **Motor prop sizes.** `prop_sizes_in` holds the classes of every whole inch in the maker's recommended propeller
  range, plus the class of each stated end. So "3–4 in" gives (3, 4), "6–7 in" gives (6, 7), and "5–5.5 in" gives
  (5, 6) because 5.5 in is class 6. Where the maker names propellers instead (Hobbywing), the classes of those
  propellers are used. The class-6 entries of the EMAX E3 2207 1700KV and 2400KV rest on that 5.5-inch end. The
  class-6 count is still met (6 motors) without them.
- **Motor maximum current.** This is the maker's peak or maximum current as published: EMAX "Peak current ... at 6S",
  Hobbywing "Maximum Current 56.7A/6s". Both are short-duration ratings; "/6s" means six seconds.
- **No-load current.** Taken at the voltage the maker states: EMAX "Idle current at 10 V", Hobbywing "2A/24V". The
  voltage stays in the quote.
- **Shaft diameter.** This is the shaft the propeller mounts on, which the hub must fit. Every catalogued motor has an
  M5 propeller shaft: EMAX "Propeller shaft M5", Hobbywing "D5+M5" or "Φ5mm+M5".
- **Hub fit** (ruling FR-15). `FpvPropeller.hub_shaft_mm` is the shaft a hub fits: HQProp "Shaft :5mm" is 5 mm (M5).
  The T-mount hubs "Shaft :2/1.5/2mm" (two 2 mm screw holes either side of a 1.5 mm shaft hole) and "Shaft :1.5mm" are
  1.5 mm. `fpv_components.hub_fits_shaft(prop, motor)` is the pairing rule Task 10 applies. Propeller coverage counts
  only propellers whose hub fits a catalogued motor at that size.
- **Motor mass.** As published. EMAX 2207 and 2807 weights exclude the silicone leads ("Published motor weight
  excludes the silicone leads"). EMAX 1407 and 1507 weights include wire. Hobbywing gives "Motor Weight", and the
  2207.5SL is "With wire".
- **Packs per size.** A pack is an option at a size when its series cell count is one the motor makers rate for a
  motor that suits that size, i.e. the union of `cells_min..cells_max` over the motors whose `prop_sizes_in` holds the
  size. That union is 3–6S at every size, so every pack (4S and 6S) counts at every size.
- **ESC range.** One 4-in-1 ESC serves four motors (spec §10.1). Its rating is per channel ("65Ax4"). The test checks
  that every catalogued motor's maximum current is within some ESC's per-channel continuous rating. The largest is the
  EMAX E3 2807 1500KV at 63 A, which is served by the 65 A and 80 A ESCs.
- **Conflicting maker figures.** Where a product page and its manual disagree, the conservative figure is taken and
  both are quoted. The G2 65A page gives "60Ax4" continuous and the manual gives "65A", so 60 A is used. The 80A Lite
  page gives 39 g and the manual gives 41.3 g, so 41.3 g is used.
- **Thrust tables** (PF-11, FR-27). Every row carries the maker's test voltage and current, so the Task 9 gate can
  check power (V × I) as well as thrust. Every row also carries the maker's measured speed (`rpm`), transcribed from
  the same printed line ("Speed RPM" / "Speed(RPM)" column) and checked against it by a test. The calibration fits
  rpm too. EMAX labels its last row "Max" instead of a throttle percentage. Only EMAX's 40 / 60 /
  80 % rows are taken, so no throttle is read into "Max".
- **Propeller family.** All catalogued propellers are HQProp poly-carbonate propellers: one family,
  `HQProp poly-carbonate`, which is HQProp's own material line. The family has four maker tables: 4-inch on the EMAX E3
  1507 page (HQ 4 × 4.3 × 3, two KVs) and 7-inch in the Hobbywing XRotor 2807 PDFs (HQ7x3.5x3 and HQ7x4x3, three KVs
  each). The 4-inch 4X4.3X3V1S and the 7-inch 7X3.5X3V1S and 7X4X3 have their own tables. The other 3-, 5- and 6-inch
  members are gated through the family (ruling FR-14: the family is gated on all its tables).
- **Which HQProp variant a table means.** The makers name the propeller by geometry ("HQ7x3.5x3"). HQProp sells two
  7 × 3.5 × 3 pages: 7X3.5X3V1S (7.76 g) and 7X3.5X3 Light Grey (8.8 g). The table rows name the V1S, the one
  catalogued. Diameter, pitch and blade count, which are all the BEMT model uses, are the same for both.
- **Prices.** Exact rows in `data/prices/{motors,propellers,packs}.csv` have `item_key` set to the catalogue name and
  come from the maker's own store. Each row's note records its USD evidence:
  - EMAX and CNHL: the page HTML read on 2026-12-04 carried `Shopify.currency = {"active":"USD","rate":"1.0"}`, and
    EMAX also `og:price:currency" content="USD"` with the `og:price:amount`.
  - HQProp: the page prints "USD" beside the price.
  A same-day EMAX re-read returned HTTP 403. The reviewer's fetchers were served a geo-converted price (about 1.54×,
  with no currency code), so the EMAX figures rest on those store-currency flags. HQProp sells 2 CW + 2 CCW per pack,
  so it is priced as `set` with `unit_qty` 4 (props per set), the file's pack convention. Parts without a found
  price get no row and show `PRICE_NOT_FOUND`. They are listed under "Unpriced parts".
- **MAX_CELL_V** (ruling PF-2: `FPV_MAX_CELL_V` does not exist and the existing `MAX_CELL_V = 4.2` is reused). The basis
  note now on `MAX_CELL_V` cites the CNHL pack pages: "Please stop charging immediately when the cell voltage has been
  charged to 4.2V (Normal cell voltage is between 3.7V~4.2V)".

## Coverage

Options per role per prop size, counted by the test helper `options(role, size)`:

| Size (in) | Motors | Propellers | Packs | 4-in-1 ESCs (size-independent) |
|---|---|---|---|---|
| 3 | 5 (E3 1407 ×3, E3 1507 ×2) | 1 (gap: only 3X3X4 fits M5; 4 catalogued) | 8 | 4 |
| 4 | 5 (E3 1407 ×3, E3 1507 ×2) | 4 | 8 | 4 |
| 5 | 5 (E3 2207 ×3, XRotor 2207.5SL ×2) | 4 | 8 | 4 |
| 6 | 8 (E3 2807 ×3, ECO II 2807 ×3, E3 2207 1700/2400KV via 5.5 in) | 4 | 8 | 4 |
| 7 | 9 (E3 2807 ×3, ECO II 2807 ×3, XRotor 2807 ×3) | 4 | 8 | 4 |

ESC per-channel continuous ratings: 45 A, 60 A, 65 A, 80 A.

## Gaps

Declared in `PROPULSION_GAPS`:
- **propeller, 3-inch** (ruling FR-15): only HQProp 3X3X4 has a 5 mm hub that fits the M5 shafts of the catalogued
  3-inch motors. The other three catalogued 3-inch props are T-mount (1.5 mm). The searches are listed in the gap
  reason in code: hqprop.com's 3-inch category and gfprops.com. No T-mount 3-inch motor was catalogued.

- **calibrated propeller, 3-inch / 4-inch / 5-inch / 6-inch / 7-inch** (ruling FR-25). A propeller is offered only
  once it is calibrated on maker tables from at least two motors and its held-out rows pass the 15 % gate. Two
  propellers pass, both 7-inch: HQProp 7X3.5X3V1S and 7X4X3.
  - The 4-inch 4X4.3X3V1S has tables from two EMAX E3 1507 KVs but fails the gate (see "Thrust-table gate result").
  - No other catalogued propeller has a maker table. The 2026-12-04 searches are listed in each gap reason in code:
    - calibrated propeller, 3-inch
    - calibrated propeller, 4-inch
    - calibrated propeller, 5-inch
    - calibrated propeller, 6-inch
    - calibrated propeller, 7-inch

Narrower gaps that are not declared:
- Propeller thrust tables exist only at 4 and 7 inch. No maker table in machine-readable text was found for a 3-, 5-
  or 6-inch HQProp propeller with a catalogued motor. Searched: EMAX E3 2004 page tables (HQ5*3, HQ5*2, HQ3.5*2.5 and
  others; the E3 2004 is not admitted, see below), the EMAX E3 2207 / 2807 / 1407 pages (maximum-throttle row only), the
  T-Motor FPV propeller pages (7.5-inch and up only), Gemfan's gfprops.com (specifications and data in images),
  hqprop.com (no test data), and iFlight, Axisflying, RCinPower and BrotherHobby (test data in images, or the site
  blocks automated reads).
- Only one propeller maker (HQProp) and one pack maker (CNHL) are catalogued. See Parts searched and left out.

## Unpriced parts

These show `PRICE_NOT_FOUND`. Hobbywing's product pages carry no price, and the Hobbywing Direct store could not be
read:
- Hobbywing XRotor 2207.5SL 1980KV
- Hobbywing XRotor 2207.5SL 1780KV
- Hobbywing XRotor 2807 1300KV
- Hobbywing XRotor 2807 1500KV
- Hobbywing XRotor 2807 1700KV
- Hobbywing XRotor FPV G2 45A 4in1 ESC
- Hobbywing XRotor FPV G2 65A 4in1 ESC
- Hobbywing XRotor 65A 4in1 6S Lite AT RTF
- Hobbywing XRotor 80A 4in1 8S Lite AT RTF

## Parts searched and left out

| Part | Page | Why left out |
|---|---|---|
| EMAX E3 2004 2000/2400/3000KV | https://shop.emaxmodel.com/products/emax-e3-2004-2000kv-2400kv-3000kv-brushless-motor | Weight published only as a range for all KVs ("18.4–18.6g with wire, KV variant dependent"), with no per-KV mass. Its HQ / Gemfan tables therefore cannot be used either. |
| iFlight XING2 2207 1855/2755KV | https://shop.iflight.com/xing2-2207-4s-6s-fpv-motor-unibell-pro1464 | No idle / no-load current published (has "Interphase Resistance: 50mΩ / 41.5mΩ", "Peak Current", "Weight"). |
| T-Motor 2207 KV2050 (FPV unbranded) | https://uav-en.tmotor.com/2026/fpv-motor_0806/1439.html | Gives idle current and resistance but no peak current and no weight. |
| T-Motor 2807 KV1250, 2814 KV900, 3110 KV1580 | https://uav-en.tmotor.com/2026/fpv-motor_0126/1333.html (1336, 1337) | The recommended and test propeller is C7.5x4.6x3, 191 mm, which is class 8, outside 3–7. |
| T-Motor F60 PRO V | https://store.tmotor.com/goods.php?id=1217 (404); the shop redirect to t-hobby.com is blocked | Maker page unreadable. Retailer listings disagree on idle current. |
| Axisflying Bando 2207.5 1860/1960KV | https://axisflying.com/products/brushless-motor-22075 | Admissible figures (58.08 mΩ, 1.15 A idle, 39.83 A peak, 35.50 g), but it publishes "Shaft Diameter: 4mm" without the propeller-thread size. Left out to keep `shaft_diameter_mm` one meaning. Five 5-inch motors are already catalogued. |
| BrotherHobby Avenger motors | https://www.brotherhobbystore.com | The site serves a bot challenge to automated reads. |
| Gemfan propellers | https://www.gfprops.com/products/gemfan-51466-mck-v2-racing-props.html | Specifications (mass) are in images only. |
| HQProp T3X1.6X3 | https://www.hqprop.com/hqprop-t3x16x3-grey-2cw2ccw-poly-carbonate-p0446.html | The page contradicts itself: it says "Pitch : 1.6" and also "Includes ... HQ Durable Prop T3X1.5X3". |
| HQProp 3X3X3 for Avata 2 | https://www.hqprop.com/hqprop-3x3x3-for-avata-2-grey-2cw2ccw-poly-carbonate-p0421.html | Weight printed without a unit ("Weight :1.65"), and the hub is an Avata-specific shaft. |
| CNHL MiniStar 650mAh 4S 70C | https://chinahobbyline.com/products/cnhl-ministar-series-650mah-14-8v-4s-70c-lipo-battery-with-xt30-plug | The page contradicts itself ("4S1P" against "Package include: 2 pack of MiniStar 650mAh 11.1V 4S"), and the price is for two packs. |
| Hobbywing XRotor 2812 900/1100KV | https://hobbywing.com/en/products/xrotor2812 | The recommended propellers are HQ8x4.5x3 and HQ9x5x3, class 8–9, outside 3–7. |

## Concerns

- **Family gate breadth** (ruling FR-14). With one HQProp family, the 3-, 5- and 6-inch members are offered on the
  strength of the 4- and 7-inch tables. If Task 9 fails the family, step 1 has no propellers. That is reported as a
  blocker at that point.
- **Motor mass basis** (carried to Task 10, M1). EMAX 2207 and 2807 masses exclude leads.
- **Packs per size** count every 4S and 6S pack at every size, because the motor ranges span 3–6S everywhere.

## Motors

### EMAX E3 1407 2800KV

- `kv` = 2800; `cells_min` = 4; `cells_max` = 4; `prop_sizes_in` = (3, 4); `mass_kg` = 15.4 g; `i0_a` = 0.8; `rm_ohm` = 190 mΩ; `max_current_a` = 16.5; `max_power_w` = 264
  - Source: https://shop.emaxmodel.com/products/emax-e3-1407 (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page table '05 / Electrical Specifications', columns KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | Maximum power || 2800KV | 4S | 3–4 in | 15.4 g | 0.8 A | 190 mΩ | 16.5 A at 4S | 264 W at 4S"
- `stator` = 1407; `shaft_diameter_mm` = 5; `mount_pattern` = 12 × 12 mm, four M2 holes
  - Source: https://shop.emaxmodel.com/products/emax-e3-1407 (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX E3 1407 | Propeller shaft | M5 clockwise thread | Mounting pattern | 12 × 12 mm, four M2 holes"

### EMAX E3 1407 3300KV

- `kv` = 3300; `cells_min` = 3; `cells_max` = 4; `prop_sizes_in` = (3, 4); `mass_kg` = 15.4 g; `i0_a` = 0.9; `rm_ohm` = 143 mΩ; `max_current_a` = 22.5; `max_power_w` = 360
  - Source: https://shop.emaxmodel.com/products/emax-e3-1407 (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page table '05 / Electrical Specifications', columns KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | Maximum power || 3300KV | 3–4S | 3–4 in | 15.4 g | 0.9 A | 143 mΩ | 22.5 A at 4S | 360 W at 4S"
- `stator` = 1407; `shaft_diameter_mm` = 5; `mount_pattern` = 12 × 12 mm, four M2 holes
  - Source: https://shop.emaxmodel.com/products/emax-e3-1407 (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX E3 1407 | Propeller shaft | M5 clockwise thread | Mounting pattern | 12 × 12 mm, four M2 holes"

### EMAX E3 1407 4100KV

- `kv` = 4100; `cells_min` = 3; `cells_max` = 4; `prop_sizes_in` = (3, 4); `mass_kg` = 15.4 g; `i0_a` = 1.3; `rm_ohm` = 98 mΩ; `max_current_a` = 25.8; `max_power_w` = 413
  - Source: https://shop.emaxmodel.com/products/emax-e3-1407 (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page table '05 / Electrical Specifications', columns KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | Maximum power || 4100KV | 3–4S | 3–4 in | 15.4 g | 1.3 A | 98 mΩ | 25.8 A at 4S | 413 W at 4S"
- `stator` = 1407; `shaft_diameter_mm` = 5; `mount_pattern` = 12 × 12 mm, four M2 holes
  - Source: https://shop.emaxmodel.com/products/emax-e3-1407 (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX E3 1407 | Propeller shaft | M5 clockwise thread | Mounting pattern | 12 × 12 mm, four M2 holes"

### EMAX E3 1507 2700KV

- `kv` = 2700; `cells_min` = 4; `cells_max` = 6; `prop_sizes_in` = (3, 4); `mass_kg` = 16.3 g; `i0_a` = 0.8; `rm_ohm` = 178 mΩ; `max_current_a` = 23.2; `max_power_w` = 557
  - Source: https://shop.emaxmodel.com/products/emax-e3-1507-brushless-motor (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX E3 1507 page '04 / Electrical Specifications' card: 2700KV Battery cells4–6S Recommended prop3–4″ Idle current0.8A @ 10V Resistance178mΩ Peak current (spec)23.2A @ 6S Max power (spec)557W @ 6S || '03 / Platform Details' Weight | 16.3g with wire"
- `stator` = 1507; `shaft_diameter_mm` = 5; `mount_pattern` = 12 × 12mm, four M2 holes
  - Source: https://shop.emaxmodel.com/products/emax-e3-1507-brushless-motor (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX E3 1507 | Propeller shaft | M5 clockwise thread | Mounting pattern | 12 × 12mm, four M2 holes"

### EMAX E3 1507 3600KV

- `kv` = 3600; `cells_min` = 3; `cells_max` = 4; `prop_sizes_in` = (3, 4); `mass_kg` = 16.3 g; `i0_a` = 1.1; `rm_ohm` = 126 mΩ; `max_current_a` = 24.4; `max_power_w` = 390
  - Source: https://shop.emaxmodel.com/products/emax-e3-1507-brushless-motor (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX E3 1507 page '04 / Electrical Specifications' card: 3600KV Battery cells3–4S Recommended prop3–4″ Idle current1.1A @ 10V Resistance126mΩ Peak current (spec)24.4A @ 4S Max power (spec)390W @ 4S || '03 / Platform Details' Weight | 16.3g with wire"
- `stator` = 1507; `shaft_diameter_mm` = 5; `mount_pattern` = 12 × 12mm, four M2 holes
  - Source: https://shop.emaxmodel.com/products/emax-e3-1507-brushless-motor (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX E3 1507 | Propeller shaft | M5 clockwise thread | Mounting pattern | 12 × 12mm, four M2 holes"

### EMAX E3 2207 1700KV

- `kv` = 1700; `cells_min` = 3; `cells_max` = 6; `prop_sizes_in` = (5, 6); `mass_kg` = 31.9 g; `i0_a` = 1.2; `rm_ohm` = 74 mΩ; `max_current_a` = 42; `max_power_w` = 1050
  - Source: https://shop.emaxmodel.com/products/eamx-ecoiii-series-2207-3-6s-1700kv-1900kv-2400kv-brushless-motor-drone-motor-accessories (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page table '05 / Electrical Specifications', columns KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | Maximum power || 1700KV | 3–6S | 5–5.5 in | 31.9 g | 1.2 A | 74 mΩ | 42 A at 6S | 1,050 W at 6S"
- `stator` = 2207; `shaft_diameter_mm` = 5; `mount_pattern` = 16 × 16 mm, four M3 holes
  - Source: https://shop.emaxmodel.com/products/eamx-ecoiii-series-2207-3-6s-1700kv-1900kv-2400kv-brushless-motor-drone-motor-accessories (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX E3 2207 | Propeller shaft | M5, clockwise thread | Mounting pattern | 16 × 16 mm, four M3 holes"

### EMAX E3 2207 1900KV

- `kv` = 1900; `cells_min` = 3; `cells_max` = 6; `prop_sizes_in` = (5); `mass_kg` = 31.6 g; `i0_a` = 1.5; `rm_ohm` = 64 mΩ; `max_current_a` = 50; `max_power_w` = 1260
  - Source: https://shop.emaxmodel.com/products/eamx-ecoiii-series-2207-3-6s-1700kv-1900kv-2400kv-brushless-motor-drone-motor-accessories (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page table '05 / Electrical Specifications', columns KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | Maximum power || 1900KV | 3–6S | 5 in | 31.6 g | 1.5 A | 64 mΩ | 50 A at 6S | 1,260 W at 6S"
- `stator` = 2207; `shaft_diameter_mm` = 5; `mount_pattern` = 16 × 16 mm, four M3 holes
  - Source: https://shop.emaxmodel.com/products/eamx-ecoiii-series-2207-3-6s-1700kv-1900kv-2400kv-brushless-motor-drone-motor-accessories (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX E3 2207 | Propeller shaft | M5, clockwise thread | Mounting pattern | 16 × 16 mm, four M3 holes"

### EMAX E3 2207 2400KV

- `kv` = 2400; `cells_min` = 3; `cells_max` = 4; `prop_sizes_in` = (5, 6); `mass_kg` = 31.5 g; `i0_a` = 2.1; `rm_ohm` = 48 mΩ; `max_current_a` = 45; `max_power_w` = 750
  - Source: https://shop.emaxmodel.com/products/eamx-ecoiii-series-2207-3-6s-1700kv-1900kv-2400kv-brushless-motor-drone-motor-accessories (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page table '05 / Electrical Specifications', columns KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | Maximum power || 2400KV | 3–4S | 5–5.5 in | 31.5 g | 2.1 A | 48 mΩ | 45 A at 4S | 750 W at 4S"
- `stator` = 2207; `shaft_diameter_mm` = 5; `mount_pattern` = 16 × 16 mm, four M3 holes
  - Source: https://shop.emaxmodel.com/products/eamx-ecoiii-series-2207-3-6s-1700kv-1900kv-2400kv-brushless-motor-drone-motor-accessories (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX E3 2207 | Propeller shaft | M5, clockwise thread | Mounting pattern | 16 × 16 mm, four M3 holes"

### Hobbywing XRotor 2207.5SL 1980KV

- `kv` = 1980; `cells_min` = 6; `cells_max` = 6; `prop_sizes_in` = (5); `mass_kg` = 38 g; `i0_a` = 3.2; `rm_ohm` = 65 mΩ; `max_current_a` = 49; `max_power_w` = 1166; `shaft_diameter_mm` = 5; `mount_pattern` = Φ16mm-4×M3
  - Source: https://hobbywing.com/en/products/xrotor-22075 (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hobbywing.com specification table (rows: values in the column for this KV): Model XRotor 2207.5SL | 1980KV | LiPo Cells（LiPo） 6S | No-Load Current 3.2A/24V | Maximum current (Non-hermetic Ambient Temperature ≤ 25℃） 49A/3s | Max Power 1166W/3s | Motor Weight 38g (With wire) | Internal Resistance 65mΩ | Shaft Diameter Φ5mm+M5 | Screw Diameter / Thread Φ16mm-4×M3 | Propeller 6S LiPo:HQ-5037,HQ J37"
- `stator` = Φ22.5*7.6mm
  - Source: https://hobbywing.com/en/uploads/file/20260312/952e0cf65ecd7818313f5ba375a5b2e3.pdf (retrieved 2026-12-04)
  - Transcribed: "transcribed from the XRotor-2207.5SL-1980KV technical-parameters PDF: 定子尺寸 Φ22.5*7.6mm Stator Size"

### Hobbywing XRotor 2207.5SL 1780KV

- `kv` = 1780; `cells_min` = 6; `cells_max` = 6; `prop_sizes_in` = (5); `mass_kg` = 38 g; `i0_a` = 2.7; `rm_ohm` = 76 mΩ; `max_current_a` = 41; `max_power_w` = 988; `shaft_diameter_mm` = 5; `mount_pattern` = Φ16mm-4×M3
  - Source: https://hobbywing.com/en/products/xrotor-22075 (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hobbywing.com specification table (rows: values in the column for this KV): Model XRotor 2207.5SL | 1780KV | LiPo Cells（LiPo） 6S | No-Load Current 2.7A/24V | Maximum current (Non-hermetic Ambient Temperature ≤ 25℃） 41A/3s | Max Power 988W/3s | Motor Weight 38g (With wire) | Internal Resistance 76mΩ | Shaft Diameter Φ5mm+M5 | Screw Diameter / Thread Φ16mm-4×M3 | Propeller 6S LiPo:GF-51477,GF-F4S"
- `stator` = Φ22.5*7.6mm
  - Source: https://hobbywing.com/en/uploads/file/20251117/feb50ba5342e53ce2431c20799f047d8.pdf (retrieved 2026-12-04)
  - Transcribed: "transcribed from the XRotor-2207.5SL-1780KV technical-parameters PDF: 定子尺寸 Φ22.5*7.6mm Stator Size"

### EMAX E3 2807 1300KV

- `kv` = 1300; `cells_min` = 3; `cells_max` = 6; `prop_sizes_in` = (6, 7); `mass_kg` = 49.6 g; `i0_a` = 1.4; `rm_ohm` = 60 mΩ; `max_current_a` = 55; `max_power_w` = 1390
  - Source: https://shop.emaxmodel.com/products/eamx-ecoiii-series-2807-3-6s-1300kv-1500kv-1700kv-brushless-motor-drone-motor-accessories (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page table '05 / Electrical Specifications', columns KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | Maximum power || 1300KV | 3–6S | 6–7 in | 49.6 g | 1.4 A | 60 mΩ | 55 A at 6S | 1,390 W at 6S"
- `stator` = 2807; `shaft_diameter_mm` = 5; `mount_pattern` = 19 × 19 mm, four M3 holes
  - Source: https://shop.emaxmodel.com/products/eamx-ecoiii-series-2807-3-6s-1300kv-1500kv-1700kv-brushless-motor-drone-motor-accessories (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX E3 2807 | Propeller shaft | M5, clockwise thread | Mounting pattern | 19 × 19 mm, four M3 holes"

### EMAX E3 2807 1500KV

- `kv` = 1500; `cells_min` = 3; `cells_max` = 6; `prop_sizes_in` = (6, 7); `mass_kg` = 49.6 g; `i0_a` = 1.8; `rm_ohm` = 50 mΩ; `max_current_a` = 63; `max_power_w` = 1590
  - Source: https://shop.emaxmodel.com/products/eamx-ecoiii-series-2807-3-6s-1300kv-1500kv-1700kv-brushless-motor-drone-motor-accessories (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page table '05 / Electrical Specifications', columns KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | Maximum power || 1500KV | 3–6S | 6–7 in | 49.6 g | 1.8 A | 50 mΩ | 63 A at 6S | 1,590 W at 6S"
- `stator` = 2807; `shaft_diameter_mm` = 5; `mount_pattern` = 19 × 19 mm, four M3 holes
  - Source: https://shop.emaxmodel.com/products/eamx-ecoiii-series-2807-3-6s-1300kv-1500kv-1700kv-brushless-motor-drone-motor-accessories (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX E3 2807 | Propeller shaft | M5, clockwise thread | Mounting pattern | 19 × 19 mm, four M3 holes"

### EMAX E3 2807 1700KV

- `kv` = 1700; `cells_min` = 3; `cells_max` = 4; `prop_sizes_in` = (6, 7); `mass_kg` = 49.6 g; `i0_a` = 2.1; `rm_ohm` = 40 mΩ; `max_current_a` = 54; `max_power_w` = 907
  - Source: https://shop.emaxmodel.com/products/eamx-ecoiii-series-2807-3-6s-1300kv-1500kv-1700kv-brushless-motor-drone-motor-accessories (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page table '05 / Electrical Specifications', columns KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | Maximum power || 1700KV | 3–4S | 6–7 in | 49.6 g | 2.1 A | 40 mΩ | 54 A at 4S | 907 W at 4S"
- `stator` = 2807; `shaft_diameter_mm` = 5; `mount_pattern` = 19 × 19 mm, four M3 holes
  - Source: https://shop.emaxmodel.com/products/eamx-ecoiii-series-2807-3-6s-1300kv-1500kv-1700kv-brushless-motor-drone-motor-accessories (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX E3 2807 | Propeller shaft | M5, clockwise thread | Mounting pattern | 19 × 19 mm, four M3 holes"

### EMAX ECO II 2807 1300KV

- `kv` = 1300; `cells_min` = 3; `cells_max` = 6; `prop_sizes_in` = (6, 7); `mass_kg` = 47.6 g; `i0_a` = 1.3; `rm_ohm` = 58 mΩ; `max_current_a` = 52; `max_power_w` = 1310
  - Source: https://shop.emaxmodel.com/products/emax-eco-ii-series-2807-1300kv-1700kv-1500kv-brushless-motor-for-rc-drone-fpv-racing (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page table '05 / Electrical Specifications', columns KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | Maximum power || 1300KV | 3–6S | 6–7 in | 47.6 g | 1.3 A | 58 mΩ | 52 A at 6S | 1,310 W at 6S"
- `stator` = 2807; `shaft_diameter_mm` = 5; `mount_pattern` = 19 × 19 mm hole pattern
  - Source: https://shop.emaxmodel.com/products/emax-eco-ii-series-2807-1300kv-1700kv-1500kv-brushless-motor-for-rc-drone-fpv-racing (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX ECO II 2807 | Propeller shaft | M5, clockwise thread | Mounting pattern | 19 × 19 mm hole pattern"

### EMAX ECO II 2807 1500KV

- `kv` = 1500; `cells_min` = 3; `cells_max` = 5; `prop_sizes_in` = (6, 7); `mass_kg` = 46.9 g; `i0_a` = 1.6; `rm_ohm` = 49 mΩ; `max_current_a` = 58; `max_power_w` = 1210
  - Source: https://shop.emaxmodel.com/products/emax-eco-ii-series-2807-1300kv-1700kv-1500kv-brushless-motor-for-rc-drone-fpv-racing (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page table '05 / Electrical Specifications', columns KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | Maximum power || 1500KV | 3–5S | 6–7 in | 46.9 g | 1.6 A | 49 mΩ | 58 A at 5S | 1,210 W at 5S"
- `stator` = 2807; `shaft_diameter_mm` = 5; `mount_pattern` = 19 × 19 mm hole pattern
  - Source: https://shop.emaxmodel.com/products/emax-eco-ii-series-2807-1300kv-1700kv-1500kv-brushless-motor-for-rc-drone-fpv-racing (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX ECO II 2807 | Propeller shaft | M5, clockwise thread | Mounting pattern | 19 × 19 mm hole pattern"

### EMAX ECO II 2807 1700KV

- `kv` = 1700; `cells_min` = 3; `cells_max` = 4; `prop_sizes_in` = (6, 7); `mass_kg` = 47.9 g; `i0_a` = 2.1; `rm_ohm` = 41 mΩ; `max_current_a` = 52; `max_power_w` = 870
  - Source: https://shop.emaxmodel.com/products/emax-eco-ii-series-2807-1300kv-1700kv-1500kv-brushless-motor-for-rc-drone-fpv-racing (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page table '05 / Electrical Specifications', columns KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | Maximum power || 1700KV | 3–4S | 6–7 in | 47.9 g | 2.1 A | 41 mΩ | 52 A at 4S | 870 W at 4S"
- `stator` = 2807; `shaft_diameter_mm` = 5; `mount_pattern` = 19 × 19 mm hole pattern
  - Source: https://shop.emaxmodel.com/products/emax-eco-ii-series-2807-1300kv-1700kv-1500kv-brushless-motor-for-rc-drone-fpv-racing (retrieved 2026-12-04)
  - Transcribed: "transcribed from the EMAX page (title and 'Platform Details' table): EMAX ECO II 2807 | Propeller shaft | M5, clockwise thread | Mounting pattern | 19 × 19 mm hole pattern"

### Hobbywing XRotor 2807 1300KV

- `kv` = 1300; `cells_min` = 4; `cells_max` = 6; `prop_sizes_in` = (7); `mass_kg` = 59 g; `i0_a` = 2; `rm_ohm` = 53.8 mΩ; `max_current_a` = 56.7; `max_power_w` = 1361; `stator` = 2807; `shaft_diameter_mm` = 5; `mount_pattern` = Φ19mm-4xM3
  - Source: https://hobbywing.com/en/products/-xrotor2807 (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hobbywing.com specification table (rows: values in the column for this KV): Model XRotor 2807 1300KV | LiPo Cells（LiPo） 4-6S | No-Load Current 2A/24V | Maximum Current 56.7A/6s | Maximum Power 1361W/6s | Motor Weight 59g | Internal Resistance 53.8mΩ | Shaft Diameter D5+M5 | Screw Diameter / Thread Φ19mm-4xM3 | Propeller 4-6S:HQ7x3.5x3; HQ7x4x3"

### Hobbywing XRotor 2807 1500KV

- `kv` = 1500; `cells_min` = 4; `cells_max` = 5; `prop_sizes_in` = (7); `mass_kg` = 58.7 g; `i0_a` = 2.27; `rm_ohm` = 43.6 mΩ; `max_current_a` = 59.5; `max_power_w` = 1195; `stator` = 2807; `shaft_diameter_mm` = 5; `mount_pattern` = Φ19mm-4xM3
  - Source: https://hobbywing.com/en/products/-xrotor2807 (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hobbywing.com specification table (rows: values in the column for this KV): Model XRotor 2807 1500KV | LiPo Cells（LiPo） 4-5S | No-Load Current 2.27A/20V | Maximum Current 59.5A/7s | Maximum Power 1195W/7s | Motor Weight 58.7g | Internal Resistance 43.6mΩ | Shaft Diameter D5+M5 | Screw Diameter / Thread Φ19mm-4xM3 | Propeller 4-5S:HQ7x3.5x3; HQ7x4x3"

### Hobbywing XRotor 2807 1700KV

- `kv` = 1700; `cells_min` = 3; `cells_max` = 4; `prop_sizes_in` = (7); `mass_kg` = 58.4 g; `i0_a` = 2.13; `rm_ohm` = 37.5 mΩ; `max_current_a` = 53.9; `max_power_w` = 864; `stator` = 2807; `shaft_diameter_mm` = 5; `mount_pattern` = Φ19mm-4xM3
  - Source: https://hobbywing.com/en/products/-xrotor2807 (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hobbywing.com specification table (rows: values in the column for this KV): Model XRotor 2807 1700KV | LiPo Cells（LiPo） 3-4S | No-Load Current 2.13A/16V | Maximum Current 53.9A/13s | Maximum Power 864W/13s | Motor Weight 58.4g | Internal Resistance 37.5mΩ | Shaft Diameter D5+M5 | Screw Diameter / Thread Φ19mm-4xM3 | Propeller 3-4S:HQ7x3.5x3; HQ7x4x3"

## Propellers

### HQProp 3X3X4

- `family` = HQProp poly-carbonate; `size_class_in` = 3; `diameter_m` = 3 in; `pitch_m` = 3 in; `blades` = 4; `mass_kg` = 2.07 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hqprop-3x3x4-2cw2ccw-poly-carbonate-p0317.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 3X3X4 (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 3 inch | Pitch : 3 | Blades : 4 | Weight : 2.07g | Shaft:5mm"

### HQ Durable Prop T3X2X3

- `family` = HQProp poly-carbonate; `size_class_in` = 3; `diameter_m` = 3 in; `pitch_m` = 2 in; `blades` = 3; `mass_kg` = 1.2 g; `hub_mount` = 2/1.5/2mm; `hub_shaft_mm` = 1.5
  - Source: https://www.hqprop.com/hq-durable-prop-t3x2x3-2cw2ccw-poly-carbonate--p0365.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQ Durable Prop T3X2X3 （2CW+2CCW)-Poly Carbonate | Propeller Diameter: 3 inch | Pitch : 2 | Blades :3 | Weight :1.2g | Shaft :2/1.5/2mm"

### HQProp T3X2.9X3

- `family` = HQProp poly-carbonate; `size_class_in` = 3; `diameter_m` = 3 in; `pitch_m` = 2.9 in; `blades` = 3; `mass_kg` = 1.7 g; `hub_mount` = 2/1.5/2mm; `hub_shaft_mm` = 1.5
  - Source: https://www.hqprop.com/hqprop-t3x29x3-grey-2cw2ccw-poly-carbonate-p0497.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp T3X2.9X3 Grey (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 3 inch | Pitch : 2.9 | Blades :3 | Weight :1.7g | Shaft :2/1.5/2mm"

### HQProp T2.8X2.4X3

- `family` = HQProp poly-carbonate; `size_class_in` = 3; `diameter_m` = 2.8 in; `pitch_m` = 2.4 in; `blades` = 3; `mass_kg` = 1.83 g; `hub_mount` = 1.5mm; `hub_shaft_mm` = 1.5
  - Source: https://www.hqprop.com/hqprop-t28x24x3-grey-2cw2ccw-poly-carbonate-p0463.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp T2.8X2.4X3 Grey (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 2.8 inch | Pitch : 2.4 | Blades :3 | Weight :1.83g | Shaft :1.5mm (2.8 in is size class 3)"

### HQProp 4X4.3X3V1S

- `family` = HQProp poly-carbonate; `size_class_in` = 4; `diameter_m` = 4 in; `pitch_m` = 4.3 in; `blades` = 3; `mass_kg` = 2.24 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-4x43x3v1s-2cw2ccw-poly-carbonate-p0184.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 4X4.3X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 4 inch | Pitch : 4.3 | Blades : 3 | Weight : 2.24g | Shaft :5mm"

### HQProp 4X3X3

- `family` = HQProp poly-carbonate; `size_class_in` = 4; `diameter_m` = 4 in; `pitch_m` = 3 in; `blades` = 3; `mass_kg` = 2.2 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-4x3x3-2cw2ccw-poly-carbonate-p0181.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 4X3X3 (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 4 inch | Pitch : 3 | Blades : 3 | Weight :2.2g | Shaft :5mm"

### HQProp 4X2.5

- `family` = HQProp poly-carbonate; `size_class_in` = 4; `diameter_m` = 4 in; `pitch_m` = 2.5 in; `blades` = 2; `mass_kg` = 1.7 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-4x25grey-2cw2ccw-poly-carbonate-p0287.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 4X2.5Grey （2CW+2CCW)-Poly Carbonate | Propeller Diameter: 4 inch | Pitch : 2.5 | Blades : 2 | Weight : 1.7g | Shaft :5mm"

### HQProp 4x2.5x3V2S

- `family` = HQProp poly-carbonate; `size_class_in` = 4; `diameter_m` = 4 in; `pitch_m` = 2.5 in; `blades` = 3; `mass_kg` = 2.28 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hqprop-4x25x3v2s2cw2ccw-poly-carbonate-p0277.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 4x2.5x3V2S（2CW+2CCW)-Poly Carbonate | Propeller Diameter: 4 inch | Pitch : 2.5 | Blades :3 | Weight :2.28g | Shaft :5mm"

### HQProp 5X4.3X3V1S

- `family` = HQProp poly-carbonate; `size_class_in` = 5; `diameter_m` = 5 in; `pitch_m` = 4.3 in; `blades` = 3; `mass_kg` = 3.81 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-5x43x3v1s-2cw2ccw-poly-carbonate-p0048.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 5X4.3X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 5 inch | Pitch : 4.3 | Blades : 3 | Weight : 3.81g | Shaft :5mm"

### HQProp 5X4.5X3V1S

- `family` = HQProp poly-carbonate; `size_class_in` = 5; `diameter_m` = 5 in; `pitch_m` = 4.5 in; `blades` = 3; `mass_kg` = 4.19 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-5x45x3v1s-2cw2ccw-poly-carbonate-p0052.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 5X4.5X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 5 inch | Pitch : 4.5 | Blades : 3 | Weight : 4.19g | Shaft :5mm"

### HQProp 5X4X3V1S

- `family` = HQProp poly-carbonate; `size_class_in` = 5; `diameter_m` = 5 in; `pitch_m` = 4 in; `blades` = 3; `mass_kg` = 4.74 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-5x4x3v1s-2cw2ccw-poly-carbonate-p0078.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 5X4X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 5 inch | Pitch : 4 | Blades : 3 | Weight : 4.74g | Shaft :5mm"

### HQProp 5X5X3V1S

- `family` = HQProp poly-carbonate; `size_class_in` = 5; `diameter_m` = 5 in; `pitch_m` = 5 in; `blades` = 3; `mass_kg` = 4.48 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-5x5x3v1s-2cw2ccw-poly-carbonate-p0085.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 5X5X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 5 inch | Pitch : 5 | Blades : 3 | Weight :4.48g | Shaft :5mm"

### HQProp 6X4X3V1S

- `family` = HQProp poly-carbonate; `size_class_in` = 6; `diameter_m` = 6 in; `pitch_m` = 4 in; `blades` = 3; `mass_kg` = 5.7 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-6x4x3v1s-2cw2ccw-poly-carbonate-p0129.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 6X4X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 6 inch | Pitch : 4 | Blades : 3 | Weight : 5.7g | Shaft :5mm"

### HQProp 6X3X3V1S

- `family` = HQProp poly-carbonate; `size_class_in` = 6; `diameter_m` = 6 in; `pitch_m` = 3 in; `blades` = 3; `mass_kg` = 5.87 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-6x3x3v1s-2cw2ccw-poly-carbonate-p0172.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 6X3X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 6 inch | Pitch : 3 | Blades : 3 | Weight : 5.87g | Shaft :5mm"

### HQProp 6X3.5X3

- `family` = HQProp poly-carbonate; `size_class_in` = 6; `diameter_m` = 6 in; `pitch_m` = 3.5 in; `blades` = 3; `mass_kg` = 6.4 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-6x35x3-light-grey-2cw2ccw-poly-carbonate-popo-p0130.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 6X3.5X3 Light Grey (2CW+2CCW)-Poly Carbonate-POPO | Propeller Diameter: 6 inch | Pitch : 3.5 | Blades : 3 | Weight : 6.4g | Shaft :5mm"

### HQProp 6X4.3

- `family` = HQProp poly-carbonate; `size_class_in` = 6; `diameter_m` = 6 in; `pitch_m` = 4.3 in; `blades` = 2; `mass_kg` = 4.7 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hqprop6x43-p0392.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 6X4.3 Grey (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 6 inch | Pitch : 4.3 | Blades :2 | Weight : 4.7g | Shaft :5mm"

### HQProp 7X3.5X3V1S

- `family` = HQProp poly-carbonate; `size_class_in` = 7; `diameter_m` = 7 in; `pitch_m` = 3.5 in; `blades` = 3; `mass_kg` = 7.76 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-7x35x3v1s-2cw2ccw-poly-carbonate-p0132.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 7X3.5X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 7 inch | Pitch : 3.5 | Blades : 3 | Weight : 7.76g | Shaft :5mm"

### HQProp 7X4X3

- `family` = HQProp poly-carbonate; `size_class_in` = 7; `diameter_m` = 7 in; `pitch_m` = 4 in; `blades` = 3; `mass_kg` = 9.7 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-7x4x3-light-grey-2cw2ccw-poly-carbonate-popo-p0133.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 7X4X3 Light Grey (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 7 inch | Pitch : 4 | Blades : 3 | Weight : 9.7g | Shaft :5mm"

### HQProp 7X4.5

- `family` = HQProp poly-carbonate; `size_class_in` = 7; `diameter_m` = 7 in; `pitch_m` = 4.5 in; `blades` = 2; `mass_kg` = 6.6 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hq-durable-prop-7x45-light-grey-2cw2ccw-poly-carbonate-popo-p0205.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 7X4.5 Light Grey (2CW+2CCW)-Poly Carbonate-POPO | Propeller Diameter: 7 inch | Pitch : 4.5 | Blades : 2 | Weight : 6.6 g | Shaft :5mm"

### HQProp 7X3.7X3

- `family` = HQProp poly-carbonate; `size_class_in` = 7; `diameter_m` = 7 in; `pitch_m` = 3.7 in; `blades` = 3; `mass_kg` = 8.2 g; `hub_mount` = 5mm; `hub_shaft_mm` = 5
  - Source: https://www.hqprop.com/hqprop-7x37x3-grey-2cw2ccw-poly-carbonate-p0394.html (retrieved 2026-12-04)
  - Transcribed: "transcribed from the hqprop.com listing title and Description lines: HQProp 7X3.7X3 Grey (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 7 inch | Pitch : 3.7 | Blades : 3 | Weight : 8.2g | Shaft :5mm"

## 4-in-1 ESCs

### Hobbywing XRotor FPV G2 45A 4in1 ESC

- `continuous_current_a` = 45; `burst_current_a` = 60; `cells_min` = 3; `cells_max` = 6; `mass_kg` = 12 g
  - Source: https://hobbywing.com/en/products/xrotor-fpv-g2-45a-4in1-esc (retrieved 2026-12-04)
  - Transcribed: "transcribed from the product page spec table: Cont./Peak Current | 45Ax4/60Ax4 | Input Voltage | 3-6S LiPo | Size & Weight | 40x33x5mm | 12g"
- `mount_pattern` = 20x20
  - Source: https://hobbywing.com/en/uploads/file/20250324/715cf619a357b18a11761e3bb13e4f6d.pdf (retrieved 2026-12-04)
  - Transcribed: "transcribed from the manual Specifications table: XRotor FPV G2 ESC (4in1) - 45A | Mounting Hole | 20x20mm M3"

### Hobbywing XRotor FPV G2 65A 4in1 ESC

- `continuous_current_a` = 60; `burst_current_a` = 80; `cells_min` = 3; `cells_max` = 6; `mass_kg` = 15 g
  - Source: https://hobbywing.com/en/products/xrotor-fpv-g2-65a-4in1-esc268 (retrieved 2026-12-04)
  - Transcribed: "transcribed from the product page spec table: Cont./Peak Current | 60Ax4/ 80Ax4 | Input Voltage | 3-6S Lipo | Size & Weight | 52x42x6.6mm | 15g"
- `mount_pattern` = 30.5x30.5
  - Source: https://hobbywing.com/en/uploads/file/20250324/715cf619a357b18a11761e3bb13e4f6d.pdf (retrieved 2026-12-04)
  - Transcribed: "transcribed from the manual Specifications table: XRotor FPV G2 ESC (4in1) - 65A | 65A | 80A | 5V@0.6A | 3-6S | 15g | 52x42x6.6mm | Mounting Hole 30.5x30.5mm"

### Hobbywing XRotor 65A 4in1 6S Lite AT RTF

- `continuous_current_a` = 65; `burst_current_a` = 80; `cells_min` = 4; `cells_max` = 6; `mass_kg` = 15 g
  - Source: https://hobbywing.com/en/products/xrotor-65a-4in1-6s-lite-at-rtf (retrieved 2026-12-04)
  - Transcribed: "transcribed from the product page spec table: Cont./Peak Current | Input Voltage | 65Ax4/80Ax4 | 4-6S LiPo | Size & Weight | 44x42x5.86mm | 15g"
- `mount_pattern` = 30.5x30.5
  - Source: https://hobbywing.com/en/uploads/file/20251120/bb78608ce6a12ed90ede04a04c8f5dd1.pdf (retrieved 2026-12-04)
  - Transcribed: "transcribed from the manual (page 3): XROTOR-65A-4in1-Lite-6S-AT/BLS-RTF ... Mounting Hole Spacing: 30.5mm × 30.5mm"

### Hobbywing XRotor 80A 4in1 8S Lite AT RTF

- `continuous_current_a` = 80; `burst_current_a` = 100; `cells_min` = 4; `cells_max` = 8
  - Source: https://hobbywing.com/en/products/xrotor-80a-4in1-8s-lite-at-rtf (retrieved 2026-12-04)
  - Transcribed: "transcribed from the product page spec table: Cont./Peak Current | Input Voltage | 80Ax4/100Ax4 | 4-8S LiPo | Size & Weight | 56x57x7mm | 39g"
- `mass_kg` = 41.3 g; `mount_pattern` = 30.5x30.5
  - Source: https://hobbywing.com/en/uploads/file/20251120/c57cd3bc9acd0a77b94a068328483395.pdf (retrieved 2026-12-04)
  - Transcribed: "transcribed from the manual Specifications table and the motor-wiring drawing: 80A-4in1-Lite-AT | 80A | 100A | None | 4-8S LiPo | 41.3g | 56.1*52*7mm; drawing label 30.5mm (hole spacing)"

## Packs

`burst_c` (ruling FR-30, Task 10 fix round) is the "<n>C Burst" figure in each pack's transcribed line below; the 650mAh 6S page gives none. No transcribed CNHL line states how long the burst may be held, so `burst_duration_s` is unset on every pack and the evaluation checks full throttle against continuous C. A re-check of the pages on 2026-12-05 was refused by the store (HTTP 429); a search of chinahobbyline.com found no burst duration either.

### CNHL MiniStar 1300mAh 4S 120C

- `chemistry` = lipo; `series` = 4; `capacity_mah` = 1300; `continuous_c` = 120; `nominal_voltage_v` = 14.8; `mass_kg` = 152 g; `connector` = XT60
  - Source: https://chinahobbyline.com/products/cnhl-ministar-series-1300mah-14-8v-4s-120c-lipo-battery-with-xt60-plug (retrieved 2026-12-04)
  - Transcribed: "transcribed from the CNHL product title and specification list: CNHL MiniStar 1300mAh 14.8V 4S 120C Lipo Battery | Capacity: 1300mAh | Voltage: 14.8V / 4-Cell / 4S2P | Discharge Rate: 120C Continual / 240C Burst | Approx Weight(±5g) : 152g | Output Connector: XT60"

### CNHL MiniStar 650mAh 6S 70C

- `chemistry` = lipo; `series` = 6; `capacity_mah` = 650; `continuous_c` = 70; `nominal_voltage_v` = 22.2; `mass_kg` = 125 g; `connector` = XT30U
  - Source: https://chinahobbyline.com/products/cnhl-ministar-series-650mah-22-2v-6s-70c-lipo-battery-with-xt30-plug (retrieved 2026-12-04)
  - Transcribed: "transcribed from the CNHL product title and specification list: CNHL MiniStar 650mAh 22.2V 6S 70C Lipo Battery | Capacity: 650mAh | Voltage: 22.2V /6-Cell / 6S1P | Discharge Rate: 70C Continual | Approx Weight(±5g) : 125g | Output Connector: XT30U"

### CNHL MiniStar 850mAh 6S 70C

- `chemistry` = lipo; `series` = 6; `capacity_mah` = 850; `continuous_c` = 70; `nominal_voltage_v` = 22.2; `mass_kg` = 153 g; `connector` = XT60
  - Source: https://chinahobbyline.com/products/cnhl-ministar-series-850mah-22-2v-6s-70c-lipo-battery-with-xt60-plug (retrieved 2026-12-04)
  - Transcribed: "transcribed from the CNHL product title and specification list: CNHL MiniStar 850mAh 22.2V 6S 70C Lipo Battery | Capacity: 850mAh | Voltage: 22.2V / 6-Cell / 6S | Discharge Rate: 70C Continual / 140C Burst | Approx Weight(±5g) : 153g | Output Connector: XT60"

### CNHL MiniStar 1300mAh 6S 120C

- `chemistry` = lipo; `series` = 6; `capacity_mah` = 1300; `continuous_c` = 120; `nominal_voltage_v` = 22.2; `mass_kg` = 214 g; `connector` = XT60
  - Source: https://chinahobbyline.com/products/cnhl-ministar-series-1300mah-22-2v-6s-120c-lipo-battery-with-xt60-plug (retrieved 2026-12-04)
  - Transcribed: "transcribed from the CNHL product title and specification list: CNHL MiniStar 1300mAh 22.2V 6S 120C Lipo Battery | Capacity: 1300mAh | Voltage: 22.2V / 6-Cell / 6S1P | Discharge Rate: 120C Continual / 240C Burst | Approx Weight(±5g) : 214g | Output Connector: XT60"

### CNHL MiniStar 1500mAh 6S 120C

- `chemistry` = lipo; `series` = 6; `capacity_mah` = 1500; `continuous_c` = 120; `nominal_voltage_v` = 22.2; `mass_kg` = 232 g; `connector` = XT60
  - Source: https://chinahobbyline.com/products/cnhl-ministar-series-1500mah-22-2v-6s-120c-lipo-battery-with-xt60-plug (retrieved 2026-12-04)
  - Transcribed: "transcribed from the CNHL product title and specification list: CNHL MiniStar 1500mAh 22.2V 6S 120C Lipo Battery | Capacity: 1500mAh | Voltage: 22.2V / 6-Cell / 6S1P | Discharge Rate: 120C Continual / 240C Burst | Approx Weight(±5g) : 232g | Output Connector: XT60"

### CNHL MiniStar 1800mAh 6S 120C

- `chemistry` = lipo; `series` = 6; `capacity_mah` = 1800; `continuous_c` = 120; `nominal_voltage_v` = 22.2; `mass_kg` = 302 g; `connector` = XT60
  - Source: https://chinahobbyline.com/products/cnhl-ministar-series-1800mah-22-2v-6s-120c-lipo-battery-with-xt60-plug (retrieved 2026-12-04)
  - Transcribed: "transcribed from the CNHL product title and specification list: 22.2V 6S 1800mAh LiPo 120C | Capacity: 1800mAh | Voltage: 22.2V / 6-Cell / 6S1P | Discharge Rate: 120C Continuous / 240C Burst | Approx. Weight (±5g): 302g | Output Connector: XT60"

### CNHL Black Series 2000mAh 6S 100C

- `chemistry` = lipo; `series` = 6; `capacity_mah` = 2000; `continuous_c` = 100; `nominal_voltage_v` = 22.2; `mass_kg` = 346 g; `connector` = XT60
  - Source: https://chinahobbyline.com/products/cnhl-black-series-2000mah-22-2v-6s-100c-lipo-battery-with-xt60-plug (retrieved 2026-12-04)
  - Transcribed: "transcribed from the CNHL product title and specification list: CNHL Black Series 2000mAh 22.2V 6S 100C Lipo Battery | Capacity: 2000mAh | Voltage: 22.2V / 6-Cell / 6S1P | Discharge Rate: 100C Continual / 200C Burst | Approx Weight(±5g) : 346g | Output Connector: XT60"

### CNHL Black Series 2200mAh 6S 40C

- `chemistry` = lipo; `series` = 6; `capacity_mah` = 2200; `continuous_c` = 40; `nominal_voltage_v` = 22.2; `mass_kg` = 372 g; `connector` = XT60
  - Source: https://chinahobbyline.com/products/cnhl-black-series-2200mah-6s-22-2v-40c-lipo-battery-with-xt60-plug (retrieved 2026-12-04)
  - Transcribed: "transcribed from the CNHL product title and specification list: CNHL Black Series 2200mAh 6S 22.2V 40C Lipo Battery | Capacity: 2200mAh | Voltage: 22.2V / 6-Cell / 6S1P | Discharge Rate: 40C Continual / 80C Burst | Approx Weight(±5g) : 372g/each | Output Connector: XT60"

## Thrust tables

### EMAX E3 1507 2700KV with HQProp 4X4.3X3V1S at 24 V

Source: https://shop.emaxmodel.com/products/emax-e3-1507-brushless-motor (retrieved 2026-12-04). Transcribed from the EMAX E3 1507 page table 'EMAX E3 1507 Brushless Motor 2700KV — HQ4*4.3 (3-blade propeller) · 4 test points', columns Voltage V | Current A | Thrust g | Power W | Efficiency g/W | Speed RPM | Throttle %. Each row backs `voltage_v`, `throttle`, `thrust_g` and `current_a`; the maker's printed line is kept as literal text.

| Throttle | Thrust (g) | Current (A) | Voltage (V) | Maker line (transcribed) |
|---|---|---|---|---|
| 0.4 | 284 | 3.56 | 24 | `24 | 3.56 | 284 | 85.44 | 3.32 | 20758 | 40` |
| 0.6 | 499 | 7.72 | 24 | `24 | 7.72 | 499 | 185.28 | 2.69 | 27547 | 60` |
| 0.8 | 734 | 14.2 | 24 | `24 | 14.2 | 734 | 340.8 | 2.15 | 33436 | 80` |

### EMAX E3 1507 3600KV with HQProp 4X4.3X3V1S at 16 V

Source: https://shop.emaxmodel.com/products/emax-e3-1507-brushless-motor (retrieved 2026-12-04). Transcribed from the EMAX E3 1507 page table 'EMAX E3 1507 Brushless Motor 3600KV — HQ4*4.3 (3-blade propeller) · 4 test points', columns Voltage V | Current A | Thrust g | Power W | Efficiency g/W | Speed RPM | Throttle %. Each row backs `voltage_v`, `throttle`, `thrust_g` and `current_a`; the maker's printed line is kept as literal text.

| Throttle | Thrust (g) | Current (A) | Voltage (V) | Maker line (transcribed) |
|---|---|---|---|---|
| 0.4 | 232 | 4.25 | 16 | `16 | 4.25 | 232 | 68 | 3.41 | 18904 | 40` |
| 0.6 | 392 | 8.54 | 16 | `16 | 8.54 | 392 | 136.64 | 2.87 | 24468 | 60` |
| 0.8 | 569 | 15.15 | 16 | `16 | 15.15 | 569 | 242.4 | 2.35 | 29459 | 80` |

### Hobbywing XRotor 2807 1300KV with HQProp 7X3.5X3V1S at 24 V

Source: https://hobbywing.com/en/uploads/file/20251117/fd94f27f8842dd667fec8a668940d7b2.pdf (retrieved 2026-12-04). Transcribed from the Hobbywing 'XRotor-2807 1300KV Specification' PDF, Load Performance table '24V (6S LIPO) HQ7x3.5x3 Propeller', columns Throttle（%) | Thrust(g) | Current(A) | Power(W) | Speed(RPM) | Efficiency(g/W). Each row backs `voltage_v`, `throttle`, `thrust_g` and `current_a`; the maker's printed line is kept as literal text.

| Throttle | Thrust (g) | Current (A) | Voltage (V) | Maker line (transcribed) |
|---|---|---|---|---|
| 0.4 | 596 | 5.3 | 24 | `40% 596 5.3 128 10925 4.66` |
| 0.5 | 913 | 9 | 24 | `50% 913 9.0 215 13198 4.24` |
| 0.6 | 1258 | 13.8 | 24 | `60% 1258 13.8 332 15318 3.79` |
| 0.7 | 1635 | 20.3 | 24 | `70% 1635 20.3 487 17419 3.36` |
| 0.8 | 2053 | 28.6 | 24 | `80% 2053 28.6 688 19433 2.98` |
| 0.9 | 2482 | 38.7 | 24 | `90% 2482 38.7 930 21096 2.67` |
| 1 | 2824 | 48.5 | 24 | `100% 2824 48.5 1165 22329 2.43` |

### Hobbywing XRotor 2807 1300KV with HQProp 7X4X3 at 24 V

Source: https://hobbywing.com/en/uploads/file/20251117/fd94f27f8842dd667fec8a668940d7b2.pdf (retrieved 2026-12-04). Transcribed from the Hobbywing 'XRotor-2807 1300KV Specification' PDF, Load Performance table '24V (6S LIPO) HQ7x4x3 Propeller', columns Throttle（%) | Thrust(g) | Current(A) | Power(W) | Speed(RPM) | Efficiency(g/W). Each row backs `voltage_v`, `throttle`, `thrust_g` and `current_a`; the maker's printed line is kept as literal text.

| Throttle | Thrust (g) | Current (A) | Voltage (V) | Maker line (transcribed) |
|---|---|---|---|---|
| 0.4 | 648 | 6.4 | 24 | `40% 648 6.4 155 10608 4.19` |
| 0.5 | 966 | 10.7 | 24 | `50% 966 10.7 257 12747 3.76` |
| 0.6 | 1326 | 16.6 | 24 | `60% 1326 16.6 400 14736 3.31` |
| 0.7 | 1732 | 24.6 | 24 | `70% 1732 24.6 591 16623 2.93` |
| 0.8 | 2162 | 34.4 | 24 | `80% 2162 34.4 827 18358 2.61` |
| 0.9 | 2560 | 46.1 | 24 | `90% 2560 46.1 1107 19775 2.31` |
| 1 | 2818 | 56.7 | 24 | `100% 2818 56.7 1361 20611 2.07` |

### Hobbywing XRotor 2807 1500KV with HQProp 7X3.5X3V1S at 20 V

Source: https://hobbywing.com/en/uploads/file/20251117/5a28abc3f6f28d186a75261dfa3f21a3.pdf (retrieved 2026-12-04). Transcribed from the Hobbywing 'XRotor-2807 1500KV Specification' PDF, Load Performance table '20V (5S LIPO) HQ7x3.5x3 Propeller', columns Throttle（%) | Thrust(g) | Current(A) | Power(W) | Speed(RPM) | Efficiency(g/W). Each row backs `voltage_v`, `throttle`, `thrust_g` and `current_a`; the maker's printed line is kept as literal text.

| Throttle | Thrust (g) | Current (A) | Voltage (V) | Maker line (transcribed) |
|---|---|---|---|---|
| 0.4 | 535 | 5.5 | 20 | `40% 535 5.5 110 10429 4.86` |
| 0.5 | 808 | 9.3 | 20 | `50% 808 9.3 188 12590 4.30` |
| 0.6 | 1119 | 14.5 | 20 | `60% 1119 14.5 292 14650 3.83` |
| 0.7 | 1471 | 21.2 | 20 | `70% 1471 21.2 427 16672 3.44` |
| 0.8 | 1863 | 29.9 | 20 | `80% 1863 29.9 601 18599 3.10` |
| 0.9 | 2266 | 40.3 | 20 | `90% 2266 40.3 810 20250 2.80` |
| 1 | 2607 | 50.7 | 20 | `100% 2607 50.7 1019 21513 2.56` |

### Hobbywing XRotor 2807 1500KV with HQProp 7X4X3 at 20 V

Source: https://hobbywing.com/en/uploads/file/20251117/5a28abc3f6f28d186a75261dfa3f21a3.pdf (retrieved 2026-12-04). Transcribed from the Hobbywing 'XRotor-2807 1500KV Specification' PDF, Load Performance table '20V (5S LIPO) HQ7x4x3 Propeller', columns Throttle（%) | Thrust(g) | Current(A) | Power(W) | Speed(RPM) | Efficiency(g/W). Each row backs `voltage_v`, `throttle`, `thrust_g` and `current_a`; the maker's printed line is kept as literal text.

| Throttle | Thrust (g) | Current (A) | Voltage (V) | Maker line (transcribed) |
|---|---|---|---|---|
| 0.4 | 605 | 6.5 | 20 | `40% 605 6.5 130 10200 4.65` |
| 0.5 | 895 | 11.1 | 20 | `50% 895 11.1 224 12233 4.00` |
| 0.6 | 1227 | 17.4 | 20 | `60% 1227 17.4 351 14120 3.50` |
| 0.7 | 1600 | 25.6 | 20 | `70% 1600 25.6 515 15929 3.11` |
| 0.8 | 1995 | 35.9 | 20 | `80% 1995 35.9 722 17646 2.76` |
| 0.9 | 2366 | 48.2 | 20 | `90% 2366 48.2 967 19087 2.45` |
| 1 | 2646 | 59.5 | 20 | `100% 2646 59.5 1195 19984 2.22` |

### Hobbywing XRotor 2807 1700KV with HQProp 7X3.5X3V1S at 16 V

Source: https://hobbywing.com/en/uploads/file/20251117/986a3b74ff9f5f971bb8a84ba58f4777.pdf (retrieved 2026-12-04). Transcribed from the Hobbywing 'XRotor-2807 1700KV Specification' PDF, Load Performance table '16V (4S LIPO) HQ7x3.5x3 Propeller', columns Throttle（%) | Thrust(g) | Current(A) | Power(W) | Speed(RPM) | Efficiency(g/W). Each row backs `voltage_v`, `throttle`, `thrust_g` and `current_a`; the maker's printed line is kept as literal text.

| Throttle | Thrust (g) | Current (A) | Voltage (V) | Maker line (transcribed) |
|---|---|---|---|---|
| 0.4 | 404 | 4.9 | 16 | `40% 404 4.9 79 9342 5.10` |
| 0.5 | 628 | 8.6 | 16 | `50% 628 8.6 137 11353 4.57` |
| 0.6 | 885 | 13.3 | 16 | `60% 885 13.3 213 13211 4.16` |
| 0.7 | 1173 | 19.2 | 16 | `70% 1173 19.2 309 15015 3.80` |
| 0.8 | 1491 | 27 | 16 | `80% 1491 27.0 432 16799 3.45` |
| 0.9 | 1825 | 36.5 | 16 | `90% 1825 36.5 585 18397 3.12` |
| 1 | 2129 | 45.6 | 16 | `100% 2129 45.6 731 19601 2.91` |

### Hobbywing XRotor 2807 1700KV with HQProp 7X4X3 at 16 V

Source: https://hobbywing.com/en/uploads/file/20251117/986a3b74ff9f5f971bb8a84ba58f4777.pdf (retrieved 2026-12-04). Transcribed from the Hobbywing 'XRotor-2807 1700KV Specification' PDF, Load Performance table '16V (4S LIPO) HQ7x4x3 Propeller', columns Throttle（%) | Thrust(g) | Current(A) | Power(W) | Speed(RPM) | Efficiency(g/W). Each row backs `voltage_v`, `throttle`, `thrust_g` and `current_a`; the maker's printed line is kept as literal text.

| Throttle | Thrust (g) | Current (A) | Voltage (V) | Maker line (transcribed) |
|---|---|---|---|---|
| 0.4 | 453 | 5.8 | 16 | `40% 453 5.8 92 9085 4.91` |
| 0.5 | 695 | 10.2 | 16 | `50% 695 10.2 163 11030 4.26` |
| 0.6 | 959 | 15.8 | 16 | `60% 959 15.8 253 12742 3.78` |
| 0.7 | 1253 | 22.9 | 16 | `70% 1253 22.9 367 14381 3.41` |
| 0.8 | 1586 | 32.1 | 16 | `80% 1586 32.1 514 16007 3.08` |
| 0.9 | 1934 | 43.5 | 16 | `90% 1934 43.5 697 17463 2.78` |
| 1 | 2205 | 53.9 | 16 | `100% 2205 53.9 864 18503 2.55` |

## Thrust-table gate result (Task 9)

How the gate works now:
- **Calibration per propeller** (user decision 2026-12-04; rulings FR-24 to FR-27; spec §10.3 as amended).
- **Per propeller:** a thrust factor on CT and a power factor on CP.
- **Per motor family:** a series resistance (the ESC and wiring drop) and a throttle exponent.
- **All four terms are fitted** to the log errors in thrust, V × I power and rpm. They are stored in
  `src/tools/fpv/calibration_values.py` with their provenance.
- **Each independent block** (propellers and motor families joined by shared rows) is fitted from 16 seeded starts:
  the default start plus 15 Latin-hypercube points. The lowest cost wins, so the result is deterministic. Parameters
  that end on a search bound are flagged.
- **Hold-out is by motor/KV.**
- **The gate** is thrust and power within 15 % on held-out rows. rpm is reported, not gated.
- **Tables** are compared at ISA sea level, on the FPV density axis (FR-26).

| Propeller | Size | Maker tables / motors | Fit worst thrust / power / rpm | Held-out worst thrust / power / rpm | Offered |
|---|---|---|---|---|---|
| HQProp 4X4.3X3V1S | 4 | 2 / 2 | 11.4 % / 15.0 % / 9.4 % | 24.7 % / 24.8 % / 12.6 % | no |
| HQProp 7X3.5X3V1S | 7 | 3 / 3 | 6.7 % / 5.4 % / 6.6 % | 8.0 % / 6.0 % / 6.8 % | **yes** |
| HQProp 7X4X3 | 7 | 3 / 3 | 9.8 % / 4.7 % / 6.9 % | 12.5 % / 5.0 % / 7.4 % | **yes** |

The other 17 catalogued propellers have no maker thrust table and are not offered.

Fitted figures (fitted 2026-12-05), for the final fit and each fold:

| Set | 4X4.3X3V1S k_T / k_P | 7X3.5X3V1S k_T / k_P | 7X4X3 k_T / k_P | EMAX E3 1507 R_s / γ | Hobbywing XRotor 2807 R_s / γ | Block costs (EMAX, Hobbywing) | Flags |
|---|---|---|---|---|---|---|---|
| final (all rows) | 1.27628 / 0.67323 | 1.06263 / 1.10663 | 1.14567 / 1.28603 | 0.187754 Ω / 0.828467 | 0.0632525 Ω / 0.955534 | 0.0700301, 0.0487857 | none |
| held out EMAX E3 1507 2700KV | 1.38044 / 0.708315 | 1.06263 / 1.10663 | 1.14567 / 1.28603 | 0.191114 Ω / 0.775389 | 0.0632525 Ω / 0.955534 | 0.00121231, 0.0487857 | none |
| held out EMAX E3 1507 3600KV | 1.24754 / 0.683362 | 1.06263 / 1.10663 | 1.14567 / 1.28603 | 0.2 Ω / 0.879726 | 0.0632525 Ω / 0.955534 | 0.011034, 0.0487857 | EMAX E3 1507.series_resistance_ohm at upper bound 0.2 |
| held out Hobbywing XRotor 2807 1300KV | 1.27628 / 0.67323 | 1.07426 / 1.11139 | 1.165 / 1.27445 | 0.187754 Ω / 0.828467 | 0.0621413 Ω / 0.95358 | 0.0700301, 0.00975369 | none |
| held out Hobbywing XRotor 2807 1500KV | 1.27628 / 0.67323 | 1.05328 / 1.10041 | 1.13027 / 1.28279 | 0.187754 Ω / 0.828467 | 0.0615639 Ω / 0.959011 | 0.0700301, 0.0412976 | none |
| held out Hobbywing XRotor 2807 1700KV | 1.27628 / 0.67323 | 1.07325 / 1.11997 | 1.15772 / 1.31454 | 0.187754 Ω / 0.828467 | 0.0694748 Ω / 0.95232 | 0.0700301, 0.0313291 | none |

Notes:
- **4-inch.** The 4X4.3X3V1S's worst miss on its own six rows is 11.4 % thrust, 15.0 % power, 9.4 % rpm. That is the best of
  the seeded starts, confirmed by a 60-start probe. The verdict comes from the held-out rows:
  - judged on the fit made without them, the 2700KV rows come out 18–25 % high and the 3600KV rows 14–25 % low;
  - so the two KVs disagree by more than the fitted drive terms absorb, and the prop is not offered;
  - its fit is also physically strained: power factor 0.67, series resistance 0.19 Ω (0.2 Ω, on the bound, in the
    fold holding out 3600KV) and throttle exponent 0.83.
- **The earlier figures were wrong.** The "fails even on its own fit rows" statement came from a single-start fit that
  stopped in the worse of two cost basins. It is withdrawn (review I-1).
- **7-inch.** With rpm in the fit, the factors are near the table/maker ratios measured in round 1 (thrust factor
  1.06–1.15). Calibrated rpm is within 7.4 % of the maker's on held-out rows.
- **The 100 % row of 7X4X3 + Hobbywing 1500KV** draws the motor's rated 59.5 A. Under this calibration it is a
  reachable point and is gated, within 15 %.

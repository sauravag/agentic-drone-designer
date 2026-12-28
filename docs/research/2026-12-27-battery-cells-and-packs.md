# Battery cells and packs for small drones: sources and the model the app uses

Research of 2026-12-27, asked for by the user ("I think your battery assumptions might be wrong. For example, max
discharge, energy density. Research the internet for the best batteries available and see if your assumptions need to
be updated."). Three reports merged: cylindrical Li-ion cells (part 1), pouch and semi-solid-state packs (part 2), and
pack overhead, energy under load, current ceilings, reserve and cold (part 3). Each keeps its own tables, its marks
for what was opened (a maker's datasheet, a maker's web page, a test, or only a search snippet) and its source list.

## What the app takes from it (Task 13j)

- **Cells** (`src/tools/database/cells_catalog.py`): only cells whose maker's datasheet was opened and read, with a
  nominal voltage of 3.6 V among the cylindrical ones (each other voltage is a voltage class of its own in the
  propulsion matcher): Molicel M35A, P30B, P42A, P45B (Ver 0.2, flagged tentative), P50B, M65A (tentative Rev 0.1,
  2026-02-26); Tenpower 60XG (V0.1 draft, flagged); Samsung 40T; Amprius SA124 and SA17; and the Amprius SA08
  silicon-anode pouch (3.40 V). Mass is the sheet's maximum. The continuous current is the maker's rating without a
  temperature cut-off where the sheet gives one; the higher rating with its condition is recorded, not used.
  Left out, each with its reason in `EXCLUDED_CELLS`: cells known only from a product page (P60C, P30S, P50S), cells
  whose sheet states no continuous current (Samsung 53G, Sony VTC6) or no maker's mass (Samsung 50S), cells of
  another nominal voltage (Amprius SA110, SA112, SA117; LG M58T, MJ1; EVE 50E; Samsung 50E; Ampace JP40), and any
  4680 (no purchasable cell with a public datasheet).
- **LiPo, high-voltage LiPo and semi-solid-state**: no cell datasheet was read, so each row is the per-cell share of a
  named pack whose page was opened (Gens Ace G-Tech 2200 3S; Tattu G-Tech 5200 4S, 6000 6S, 10000 6S, 30000 6S;
  Tattu Plus 16000 and 22000 6S; Tattu HV 22000, 23000, 25000 6S; Tattu 380 Wh/kg-series 12 Ah 6S, 330 Wh/kg-series
  33 Ah 6S, 350 Wh/kg 33 Ah 12S). The pack's mass is already in the row, so no overhead is added. High-voltage LiPo
  and semi-solid-state are used only when a user asks for them.
- **Pack mass** = cells x datasheet mass x 1.15 (6 cells or fewer), 1.10 (7-35), 1.07 (36 or more), part 3 question 1;
  + 10 % of the cells' mass for a smart BMS, which no design carries today.
- **Energy under load** = rated Wh x f_rate(class, C-rate) x 0.97 (3.0 V cut-off), each mission segment at its own
  current: energy cells 0.95 / 0.92 / 0.87 at 0.5 / 1 / 2 C (not above 2 C), power cells 0.96 / 0.95 / 0.93 / 0.91 /
  0.87 at 0.5 / 1 / 2 / 3 / 5 C, linear between, never extrapolated (part 3 question 2). The 20 % reserve is kept
  from the delivered energy. No rate data was found for LiPo or the new classes: their rated energy is used.
- **Current ceilings**: Li-ion energy cells 2 C, power cells 4 C (part 3 question 3); LiPo under 16 Ah 25 C, 16 Ah and
  over 3.64 C (Tattu Plus stated amps); high-voltage LiPo 2.73 C (Tattu HV 22000: 60 A); semi-solid-state 2 C (a
  labelled stand-in: the makers say 1 C in text and 3 C in tables).
- **Cold**: a note on flight time only (part 3 question 4), no temperature input.

## Fix round 1 (review of 2026-12-27)

- Nominal voltage is no longer a reason to leave a cell out: Amprius SA110, SA112, SA117, LG MJ1, LG M58T (its Rev 1.5
  says it is not the final version: flagged tentative), EVE 50E, Samsung 50E and Ampace JP40 are entered.
- Each row says whether a small builder can buy it, with the seller (NKON, IMR Batteries, Genstattu, Foxtech's store)
  and the price and stock read on 2026-12-27. No seller of Amprius cells or of priced Amprius packs was found: they are
  "unconfirmed". The automatic choice takes only final-sheet, confirmed cells; one assumption admits the rest.
- Silicon-anode cells carry the graphite cells' rate, cut-off, ceiling and cold rules as labelled stand-ins.
- Pack overhead for a Li-ion pouch pack: 1.14 (Dan-Tech TN6S2P-SA08). Packing allowance: 1.09 for round cells (Samsung's
  > 1 mm spacing), 1.06 for pouches (Upgrade Energy GOLD SA08, snippet only).
- The delivered fractions are applied to rated Ah x nominal voltage, the basis they were measured on; current ceilings
  use the maker's Ah. A plain LiPo pack keeps its label (Tattu: "any C-rating shown ... refers to the discharge
  capability of the battery cells only"); one LiPo ceiling, 25C.

## What could not be verified

- No Battery Mooch test page could be opened; several e-cigarette-forum and GetFPV pages were blocked.
- No measurement of a drone pack's temperature without airflow was found; the papers that may hold one returned 503.
- Nickel-strip current figures are vendor and forum figures only.
- No independent test of a semi-solid-state pack's usable energy, sag or cold behaviour was found.
- No conventional (graphite-anode) Li-ion pouch drone pack with a maker's page was found; no 4680 cell can be bought
  with a public datasheet.
- Several maker pages contradict themselves (Tattu 26.3 vs 36.8 Ah; the "350 Wh/kg" pack computes to 322; Grepow's
  "1C" text against "3C" columns; Foxtech's placeholder mass). The figures used are the ones a row's arithmetic holds.
- Pack listings rarely say whether the stated mass includes leads and connector.

## Part 1. Cylindrical Li-ion cells

Research date: 2026-12-27. Every figure below was read from the source named. "Computed" means I worked it out from that source's own numbers, and the arithmetic is shown. Specific energy (Wh/kg) is computed from the datasheet's stated energy, or from capacity x nominal voltage, divided by the datasheet mass. Where a sheet gives only a maximum mass, the result is a conservative (low) figure, and I say so. Where the maker prints its own Wh/kg, it is quoted next to mine.

How to read the "Read?" column:
- **DS** = I downloaded the maker's specification or product data sheet and read its text. In most cases the copy was hosted by a distributor or reseller (named in the source list), because Molicel, Samsung, LG and Panasonic gate or do not publish them. The documents carry the maker's own header, document number and revision.
- **MP** = the maker's own product web page (molicel.com), not a datasheet.
- **2nd** = a secondary source only (retailer, tester or search snippet), named in the row.

---

### 1. 18650 cells

| Maker / model | Cap. (Ah) and rating condition | V nom | Energy (Wh) | Mass (g) | Wh/kg (computed) | Max continuous discharge, as the maker states it | IR | Charge / cut-off | Cycle life (maker) | Read? |
|---|---|---|---|---|---|---|---|---|---|---|
| Molicel INR-18650-M35A | 3.45 typ / 3.35 min (rate not printed on the sheet) | 3.6 | 12.5 typ (stated) | 48 max | 12.5/0.048 = **260** (sheet prints 264) | **10 A** "Continuous Discharge Current Maximum" (no temperature condition) | not given | 4.2 / 2.5 V | chart only (4/6/8 A cycling) | DS (Product Data Sheet, no version printed) |
| LG INR18650 MJ1 | 3.5 nom / 3.35 min at 0.2C (670 mA) to 2.5 V | 3.635 | 3.5 x 3.635 = 12.72 (computed) | "Approx. Max. 49.0" | 12.72/0.049 = **260** | **10 A** "Max. Discharge Current" (no conditions) | AC ≤ 40 mΩ | 4.2 / 2.5 V | ≥ 80 % of Cmin after 400 cycles | DS (Product Specification, Rev 1, 2016-06-30) |
| Panasonic NCR18650GA | 3.45 typ / 3.35 min at 25 °C; 3.3 rated min at 20 °C | 3.6 | 3.45 x 3.6 = 12.42 (computed) | 49.5 max with tube | 12.42/0.0495 = **251** | **10 A** "Continuous*" (*cycle life not considered); 8 A "cycle considered" | not given | CC-CV 4.2 V / 2.5 V (test curves) | "more than 60 % at 300 cycle" (expected) | DS (Panasonic spec sheet, says "not guaranteed values"; also a Conrad-hosted "tentative" copy with the same 49.5 g) |
| **Amprius SA110 (SiCore)** | 4.0 typ / 3.85 min at C/5 | 3.52 | 14.08 typ (stated) | 48.0 ± 2.0 | 14.08/0.048 = **293** (sheet prints 290) | **12.0 A (3C)** max continuous; 20 A (5C) pulse ≤ 30 s | ACIR ≤ 25 mΩ | 4.2 / 2.5 V | 500 cycles to 80 % SOH, +0.5C/-1C, 4.2–2.75 V | DS (AMP-TDS-SA110-R3, in Amprius Product Catalog, ©2026) |
| Molicel INR-18650-P30B | 3.0 typ / 2.9 min | 3.6 | 10.8 typ (stated) | 47 max | 10.8/0.047 = **230** (sheet prints 234) | **30 A continuous (80 °C cut-off)** on datasheet v1.0. The product page instead says "maximum continuous cycling ... up to 36A" | AC 8 mΩ (30 % SOC); DC 17 mΩ (50 % SOC). The page says "lowest ... 15.39 mOhm" | 4.2 / 2.5 V; charge 3 A std, 9 A max (60 °C cut-off) | Page: 75 % after 500 cycles at 100 W discharge / 1C charge | DS (Product Data Sheet Version 1.0) + MP |
| Sony/Murata US18650VTC6 | 3.0 rated (0.2C to 2.0 V); 3.13 nominal | 3.6 | 10.8 rated / 11.3 nominal (stated) | 46.5 average | 10.8/0.0465 = **232** (average mass, so optimistic vs. a max-mass figure) | **Not stated** in the Rev 0.1 technical information. Cycle tests run at 7.5 A and 15 A with a 90 °C cut-off. Retailers quote "15 A / 30 A with 80 °C cut" (2nd) | AC 1 kHz (value not legible in the text) | 4.2 V; 2.0 V (rating) / 2.5 V (rate tests) | 60 % min at 500 cycles (7.5 A, 15 A discharge) | DS (Sony Technical Information Rev 0.1, 2015-01-20) |
| Molicel INR-18650-P30S ("Safety" series) | 3.0 typ | 3.6 | 10.8 (computed) | 48 max | 10.8/0.048 = **225** (the page prints 234, the same as P30B, which does not match 48 g) | **54 A** "Discharge Current". The page does not say whether this is continuous | n/a | n/a | n/a | MP only (datasheet behind a form) |
| Molicel INR-18650-P28A | 2.8 typ / 2.7 min | 3.6 | 10.3 typ (stated) | 46 **typical** | 10.3/0.046 = **224** (sheet prints 219) | **35 A** "Discharge Current Maximum" (the sheet does not say "continuous", and gives no temperature condition) | AC 20 mΩ max; DC 20 mΩ (10 A/1 s) | 4.2 / 2.5 V; charge 2.8 A std, 8.4 A max | not on the sheet (lygte lists "400 cycles to 80 % at 20 A" as official, 2nd) | DS (Product Data Sheet; rosebatteries copy V2) |

Not re-verified (dropped from the "best" ranking because a cell above beats it on both Wh/kg and current): Samsung 35E, 30Q and 25R; LG HG2 and M36; Sony VTC5D; Panasonic NCR18650BD. I did not open the LG M36 datasheet. The one tester I found reports the sheet says 5 A, while sellers say 10 A (2nd: endless-sphere and BLF, via a search snippet).

---

### 2. 21700 cells

| Maker / model | Cap. (Ah) and rating condition | V nom | Energy (Wh) | Mass (g) | Wh/kg (computed) | Max continuous discharge, as the maker states it | IR | Charge / cut-off | Cycle life (maker) | Read? |
|---|---|---|---|---|---|---|---|---|---|---|
| **Molicel INR-21700-M65A** | 6.5 typ / 6.4 min at 1.3 A (0.2C) to 2.5 V, 23 °C | 3.6 | 23.4 typ (page); ≥ 23.04 (spec: 6.40 Ah x 3.6 V) | 74.5 ± 2.0 | 23.4/0.0745 = **314** (spec prints 301–322; the page prints 322) | **26.0 A** "Maximum continuous Discharging current. Cycle life is reduced at high rates." Cell surface limit ≤ 80 °C | AC ≤ 14.5 mΩ at shipping | 4.2 / 2.5 V; charge 6.5 A max | ≥ 80 % after 500 cycles at 6.5 A/6.5 A. 13 A and 26 A cycling: "TBD". The page says "over 1000 cycles (+1C/1C)" | DS (Approval Sheet **Tentative**, INR21700M65A-01 Rev 0.1, dated 2026-02-26) + MP |
| **Amprius SA112 (SiCore)** | 6.5 typ / 6.35 min at C/5 | 3.46 | 22.5 typ (stated) | 72.0 ± 1.0 | 22.5/0.072 = **313** (sheet prints 315) | **13.0 A (2C)**; 26 A (4C) pulse ≤ 30 s | ACIR ≤ 22 mΩ | 4.2 / 2.5 V | 500 cycles to 80 % SOH at +3 A/-7.5 A | DS (AMP-TDS-SA112-R4, catalog ©2026) |
| Amprius SA17 / SA117 (SiCore) | 6.0 typ (5.85 min on SA17; 5.9 min on SA117) at C/5 | 3.60 (SA17) / 3.52 (SA117) | 21.6 (SA17) / 21.12 (SA117), stated | 74 ± 1 (SA17) / 72 ± 2 (SA117) | SA17: 21.6/0.074 = **292**; SA117: 21.12/0.072 = **293** (sheets print 300 and 290) | SA17 **18 A (3C)**, 30 A pulse. SA117 **12 A (2C)**, 24 A pulse | ≤ 25 mΩ AC | 4.2 / 2.5 V | 600 cycles (SA17); 500 to 80 % (SA117) | DS (AMP-TDS-SA17-R4 "Q3 2025"; AMP-TDS-SA117-R3) |
| **Molicel INR-21700-P60C** | 6.0 typ | 3.6 | 21.6 (page) | 75 max (molicel.com product list) | 21.6/0.075 = **288** (page prints 284) | **100 A** "Maximum Discharge Current". The page gives no continuous/thermal condition; its rate-map tests use an 83 °C cut-off. 660 W for 2 s. "Over 16C discharging" | chart only, ~10–35 mΩ vs SOC | 4.2 / 2.65 V (rate map); 2.5 V (cycling); "up to 5C" charge | "over 70 % capacity" after 1000 cycles at 100 W; 360 cycles to 80 % at -10 °C | **MP only** (datasheet gated) |
| Tenpower INR21700-60XG | 6.0 nom / 5.9 min at 0.2C to 2.5 V | 3.6 | 21.6 (computed) | 76.0 max | 21.6/0.076 = **284** | **40 A without temperature cut-off; 60 A with 75 °C cut-off**; 160 A for 3 s | AC ≤ 5 mΩ | 4.2 / 2.5 V; charge 16 A max | ≥ 60 % after 500 cycles at 40 A (75 °C cut) | DS (Product Spec **V0.1 draft**, effective 2025-12-09; NKON-hosted) |
| LG INR21700M58T | **5.57 min** (no typical given) at 1.12 A | 3.59 | ≥ 20.0 min (stated) | 73.2 max | 20.0/0.0732 = **273** (min/max, so conservative) | **12.5 A** at cell surface -20 to 70 °C ("should not be fully discharged with constant current of 12,500 mA ... without temperature and voltage limits"); 15 A for 15 s pulse | AC ≤ 15 mΩ; DC ≤ 20 mΩ | 4.2 / 2.5 V | ≥ 80 % of 20.3 Wh after 500 cycles (2.7 A/4.1 V charge, 7.5 A discharge) | DS (Product Specification Rev 1.5, 2022-05-31; it says "NOT the final version") |
| Samsung INR21700-53G | 5.3 typ / 5.14 min at 0.2C | 3.63 | 5.3 x 3.63 = 19.24 (computed) | 70.5 ± 1.5 | 19.24/0.0705 = **273** typ; 5.14 x 3.63 / 0.072 = 259 worst case | **Not stated** as a number. The rate table stops at 2C (10.6 A) | AC 13.0 ± 5.0 mΩ | 4.2 V (4.15 for cycle life) / 2.5 V | ≥ 80 % after 1000 cycles (0.33C/1C, 4.15–3.0 V) | DS (Spec INR21700-53G1 Ver 1.2; date of application 2022-05-25) |
| EVE INR21700/50E | 5.0 nom / 4.9 min at 0.2C | 3.65 | 18.25 (computed) | 69.0 ± 2.0 | 18.25/0.069 = **264** | **15 A** "Max Continuous Discharge current" (no condition) | n/a | 4.2 / 2.5 V | ≥ 70 % after 1000 cycles (1 A/1 A, 4.2–3.0 V) | DS (Spec, effective 2022-05-23, edition A) |
| Samsung INR21700-50E | **4.9 min** at 0.2C; 4.753 min at 1C | 3.63 | 4.9 x 3.63 = 17.79 (computed) | 69.5 max | 17.79/0.0695 = **256** | **9.8 A** "for continuous discharge"; 14.7 A "not for continuous discharge" | AC ≤ 14 ± 5 mΩ | 4.2 / 2.5 V | ≥ 80 % after 500 cycles at 0.5C/1C | DS (Spec INR21700-50E2 V1.0, application date 2019-11-05) |
| BAK N21700CG-50E | 5.0 nom / 4.9 min at 0.2C | 3.60 | 18.0 (computed) | ≤ 70 | 18.0/0.070 = **257** | **3C (15 A)** "25 °C, not for cycle" | ≤ 25 mΩ AC | 4.2 / 2.5 V | cycle charts only | DS (BAK technical report 2022-11-02) |
| **Molicel INR-21700-P50B** | 5.0 typ / 4.85 min | 3.6 | 18.0 typ / 17.5 min (stated) | 71 max | 18.0/0.071 = **254** (sheet prints 260; the page prints 265) | **60 A continuous (80 °C cut-off)** | AC 6.5 mΩ (30 % SOC); DC 12.8 mΩ (50 % SOC) | 4.2 / 2.5 V; charge 5 A std, 25 A max (70 °C cut-off) | Page: 700–1,400 cycles (+1C / -100 W) | DS (Product Data Sheet Version 1.1) + MP |
| Samsung INR21700-50S | 5.0 typ at 0.2C; 4.8 min at 10 A | 3.60 | 18.0 (computed); measured 17.58 Wh at 5 A | **not found in a Samsung document.** About 70 g (retailer), 72 g (forum), both 2nd | ~18.0/0.070 = ~257 (**mass unverified**) | **25 A without T-cut; 45 A with 80 °C T-cut** | AC ≤ 14 mΩ; DC (10 A–1 A) ≤ 22 mΩ | 4.2 / 2.5 V; charge 2.5 A std, 6 A max | 60 % after 250 cycles at 25 A without T-cut; 60 % after 100 cycles at 45 A with 80 °C T-cut | DS (Samsung SDI "Introduction of 50S", 2021, V2 20210104) |
| **EVE INR21700/50PL** (tabless) | 5.0 nom / 4.8 min at 1 A (0.2C) | 3.60 | 18.0 (computed) | 72.0 max | 18.0/0.072 = **250** | **"Maximum Discharge 125 A (25C)"**, recommended 75 °C cut-off, Tmax 80 °C cut-off; 180 A for 2 s. The sheet calls it "Maximum Discharge", not "continuous" | AC ≤ 7 mΩ | 4.2 / 2.5 V; charge 10 A max | none in the spec | DS (PBRI-INR21700/50PL-D06-01, version A, 2024-11-29) |
| Amprius SA124 (SiCore, high power) | 5.0 typ / 4.95 min at C/5 | 3.60 | 18.0 (stated) | 69.0 ± 2.0 | 18.0/0.069 = **261** (sheet prints 260) | **50.0 A (10C)** max continuous; 100 A for 3 s | ACIR ≤ 5 mΩ | 4.2 / 2.5 V; 10 A max charge | 900 cycles (+1C/-1C to 80 %); 350 cycles at +1C/-6C | DS (AMP-TDS-SA124-R1, catalog ©2026) |
| Molicel INR-21700-P50S ("Safety") | 5.0 typ | 3.6 | 18.0 (computed) | 71 max | **254** (the page prints 260) | **100 A** "Discharge Current", with no continuity or thermal condition | n/a | n/a | n/a | MP only |
| **Molicel INR-21700-P45B** | 4.5 typ / 4.35 min at 0.9 A to 2.5 V, 23 °C | 3.6 | 16.2 (page) | 70.0 max | 16.2/0.070 = **231** (the page prints 242) | **45 A** "Maximum continuous discharging current. Cycle life is reduced at high rates." Cell surface limit -40 to 80 °C | AC ≤ 8 mΩ at shipping; the page says "max internal resistance 13.8 mOhm" | 4.2 / 2.5 V; 9 A max charge | ≥ 80 % (4.5 A), ≥ 75 % (10 A), ≥ 70 % (20 A) after 500 cycles | DS (Cell Specifications INR21700P45B-01 **Ver 0.2**, marked confidential; kronium.cz copy) + MP |
| Molicel INR-21700-P42A | 4.2 typ / 4.0 min | 3.6 | 15.5 typ / 14.7 min (stated) | 70 max | 15.5/0.070 = **221** (sheet prints 230) | **45 A** "Discharge Current Continuous" (no temperature condition printed) | AC 10 mΩ; DC (10 A/1 s) 16 mΩ | 4.2 / 2.5 V; 4.2 A std charge | not printed | DS (Product Data Sheet V4, file 80092) |
| Ampace "21700A" (sold as **JP40**, tabless) | 4.0 mean at 0.2C (0.8 A); 3.9 mean at 40 A | 3.7 | 4.0 x 3.7 = 14.8 (computed) | 70.0 max | 14.8/0.070 = **211** | **45 A "(Not trigger 80 °C temperature cut)"**; 140 A for 5 s | AC max 4 mΩ | 4.2 / 2.5 V | ≥ 60 % after 400 cycles at 30 A; ≥ 60 % after 300 cycles at 40 A | DS (Ampace Product Specification Rev A, 2025-03-12/13, "PS-GC-Jumbo-Power 21700" file on 18650batterystore). The doc names the part "21700A"; "JP40" comes from the retailer's file name |
| Samsung INR21700-40T | 4.0 min at 0.2C; 3.9 min at 10 A | 3.6 | 14.4 (computed) | 70.0 max | 14.4/0.070 = **206** | **35 A without temperature cut; 45 A with 80 °C temperature cut** | AC ≤ 12 mΩ | 4.2 / 2.5 V; 6 A rated charge | ≥ 60 % (2.4 Ah) after 250 cycles at 35 A | DS (Spec Version 0.0, December 2017) |

Not verified: Molicel P70X (only a news headline seen); Samsung 58E/55E (naming disputed on forums, no Samsung document found); Samsung 50G (the document link returned HTML); LG M50LT and M50T; Lishen LR2170LA and LR2170SD; BAK 45D; HPQ Silicon 6.5–7.0 Ah 21700 (press releases only, with "no market availability announced", 2nd); Vapcell rebrands (skipped).

---

### 3. Capacity actually delivered at high current

Sources are datasheet minimums unless marked "test".

| Cell | Low-rate reference | ~10 A | ~20 A | ~30 A | ≥ 40 A | Source / note |
|---|---|---|---|---|---|---|
| Samsung 50S | 5 A: 4.945 Ah, 17.58 Wh | 10 A: 4.975 Ah, 17.22 Wh | 20 A: 4.921 Ah, 16.39 Wh (65.9 °C); 25 A: 4.865 Ah, 15.93 Wh (79.3 °C) | **30 A: 4.787 Ah, 15.41 Wh, 91.2 °C, 9.6 min** | 45 A (80 °C cut) cycling: 91.2 % after 100 cycles | Samsung SDI 50S introduction (2021), measured by the maker, not a min spec. Energy at 30 A is 88 % of the 5 A energy. |
| Molicel P45B | 0.9 A ≥ 4.35 Ah; 4.5 A ≥ 4.20 Ah | 10 A ≥ 4.15 Ah | 20 A ≥ 4.10 Ah | n/a | n/a | Spec Ver 0.2 (minimums). Test: Mooch measured 4477 and 4488 mAh and suggested rating it at 35 A for comparison with true continuous ratings (BLF post, 2022-05-17, opened) |
| Molicel M65A | 1.3 A ≥ 6.40 Ah; 6.5 A ≥ 6.15 Ah | **13 A ≥ 5.85 Ah** | **19.5 A ≥ 5.75 Ah** | 26 A: "TBD" | n/a | Tentative spec Rev 0.1 (2.5 V or 80 °C cut-off) |
| Tenpower 60XG | 0.2C = 100 % (≥ 5.9 Ah) | 10 A: 94 % | 20 A: 95 % | 30 A: 95 % | 40 A: 93 %; 50 A: 92 % | Spec V0.1 draft |
| EVE 50PL | 10 A = 100 % reference (1 A ≥ 100 %) | 100 % | n/a | 30 A ≥ 95 % | 40 A ≥ 95 % | Spec version A, 2024-11-29 (relative to 10 A capacity) |
| Ampace 21700A / JP40 | 0.8 A = 100 % | n/a | 20 A: 94 % | 32 A: 96 % | 40 A: 98 %; 50 A: 100 % | Spec Rev A 2025 (as printed; the non-monotonic values are the sheet's own) |
| Samsung 40T | 0.2C ≥ 4.0 Ah | 10 A ≥ 3.9 Ah | n/a | n/a | n/a | Spec 2017 |
| Samsung 53G (energy cell) | 0.2C ≥ 5.14 Ah | **2C (10.6 A): 80 % ≈ 4.11 Ah**; 1.5C (7.95 A): 85 % | n/a | n/a | n/a | Spec Ver 1.2. Shows how much a high-energy cell gives up at drone currents. |
| Samsung 50E | 0.2C ≥ 4.9 Ah | 2C (9.8 A): 95 % ≈ 4.66 Ah | n/a | n/a | n/a | Spec V1.0 |
| EVE 50E | 1 A = 100 % | 10 A ≥ 93 %; 15 A ≥ 90 % | n/a | n/a | n/a | Spec 2022 |
| Sony VTC6 | 0.2C 3.0 Ah rated | **10 A: 2940 mAh, 10.5 Wh** | 20 A curve (image only) | n/a | n/a | Sony Technical Info Rev 0.1 |
| Molicel P30B | n/a | n/a | n/a | Test: Mooch's Feb 2025 retest reportedly rates it a true **30 A** continuous (cells reached ~78 °C at 30 A to 2.5 V) | n/a | 2nd: search snippet of the e-cigarette-forum thread; the page itself would not open (browser check) |
| Molicel P28A | n/a | n/a | n/a | Test: lygte-info says the cell "got hot at 30 A" and the test was stopped before empty | n/a | lygte-info review (opened; numbers in images only) |
| Panasonic GA, Molicel P50B, P42A, M35A | n/a | n/a | n/a | n/a | n/a | Rate curves exist only as images on the sheets; no numbers extracted |

---

### 4. 46xx / 4680

| Item | Finding | Read? |
|---|---|---|
| A 4680 NMC cell a small builder can buy with a datasheet | **None found.** One vendor (RYD Energy) lists a "4680 NCM 15000 mAh 3.6 V" cell with the datasheet available only after an RFQ. | 2nd (search snippet) |
| Tesla 4680 teardown | 355 g; estimated 96–99 Wh, 272–296 Wh/kg (InsideEVs). Batemo measured a Model Y (2022) cell at 358.0 g and 233 Wh/kg. Notebookcheck: 244 Wh/kg. No continuous-current rating exists anywhere. | 2nd (search snippets; not opened) |
| CBAK 40130FS (40 x 130 mm, 20 Ah) | This is an **LFP** cell (charge 3.65 V, 164 Wh/kg) and not comparable. | DS (R&D-D-40130FS, effective 2025-06-13) |

---

### 5. Comparison with the program's table

Program Wh/kg = Wh / mass: 12.6/0.048 = 262.5; 10.8/0.047 = 229.8; 9.0/0.045 = 200.0; 18.0/0.069 = 260.9; 16.2/0.068 = 238.2; 15.1/0.070 = 215.7; 79.2/0.355 = 223.1.

| Program row | Program Wh/kg, A | Best real cell for that class (Read?) | Real Wh/kg, A | SE ratio (program / real) | Current ratio (program / real) | Verdict |
|---|---|---|---|---|---|---|
| 18650 energy 3.5 Ah | 262.5, 10 A | Molicel M35A (DS) / LG MJ1 (DS) | 260, 10 A | 1.01 | 1.00 | **About right**: it matches M35A almost exactly. If the class should include silicon-anode cells, Amprius SA110 (DS) gives 293 Wh/kg and 12 A, so the ratios are 0.90 and 0.83 (slightly pessimistic). |
| 18650 power 3.0 Ah | 229.8, 20 A | Molicel P30B (DS) | 230, 30 A (80 °C cut) | 1.00 | 0.67 | SE about right; **current pessimistic** (real is 1.5x). |
| 18650 high-drain 2.5 Ah | 200.0, 30 A | Molicel P28A (DS) | 224 (typ mass), 35 A "max" | 0.89 | 0.86 | **Pessimistic** on both. The class is also obsolete: P30B gives 3.0 Ah, 230 Wh/kg and 30 A continuous at 47 g. |
| 21700 energy 5.0 Ah | 260.9, 10 A | Molicel M65A (DS, tentative spec) | 314, 26 A | 0.83 | 0.38 | **Pessimistic.** It matches the older 5 Ah cells (EVE 50E 264 / 15 A; Samsung 50E 256 / 9.8 A) but not 2025–26 cells: M65A 314, Amprius SA112 313, LG M58T 273 / 12.5 A, Samsung 53G 273 typ. |
| 21700 balanced 4.5 Ah | 238.2, 15 A | Molicel P50B (DS); Tenpower 60XG (DS, draft) | P50B 254, 60 A (80 °C cut); 60XG 284, 40 A without cut | 0.94 (P50B); 0.84 (60XG) | 0.25 (P50B); 0.38 (60XG) | **Pessimistic**, strongly so on current. No modern 4.5 Ah / 15 A cell is the "balanced" choice. |
| 21700 power 4.2 Ah | 215.7, 30 A | Molicel P50B (DS) | 254, 60 A | 0.85 | 0.50 | **Pessimistic.** Even the 2019–2022 power cells beat it: P42A 221 / 45 A; P45B 231 / 45 A. EVE 50PL: 250 Wh/kg, "125 A max" with 75–80 °C cut. Amprius SA124: 261 Wh/kg, 50 A. |
| 4680 22 Ah | 223.1, 100 A | No purchasable cell found | Teardown only: 233 (Batemo) to 272–296 (InsideEVs estimate); no current rating | 0.96 vs Batemo; 0.75–0.82 vs InsideEVs | **Unverifiable** | **Cannot be checked.** The mass (355 g) matches the teardown. Energy and 100 A have no primary source, and a small builder cannot buy the cell. |

---

### 6. Sources (all accessed 2026-12-27)

Primary (maker documents or maker pages; "opened" = I read the text):
1. Molicel product list: https://www.molicel.com/product/ (opened; © 2026)
2. Molicel P60C page: https://www.molicel.com/inr-21700-p60c/ (opened)
3. Molicel M65A page: https://www.molicel.com/inr-21700-m65a/ (opened)
4. Molicel P50B page: https://www.molicel.com/inr-21700-p50b/ (opened)
5. Molicel P45B page: https://www.molicel.com/inr-21700-p45b/ (opened)
6. Molicel P30B page: https://www.molicel.com/inr-18650-p30b/ (opened)
7. Molicel M35A page: https://www.molicel.com/product/inr-18650-m35a/ (opened)
8. Molicel P50S page: https://www.molicel.com/product/inr-21700-p50s/ and P30S page: https://www.molicel.com/product/inr-18650-p30s/ (opened)
9. Molicel P50B Product Data Sheet v1.1: https://www.fsaeonline.com/content/Molicel-TDS--INR-21700-P50B-80122.pdf (opened)
10. Molicel P30B Product Data Sheet v1.0: https://fsaeonline.com/content/INR-18650-P30B-80111.pdf (opened)
11. Molicel M35A Product Data Sheet (V3 file name): https://cdn.shopify.com/s/files/1/1820/0269/files/INR18650M35A-V3-80096.pdf (opened)
12. Molicel M65A Approval Sheet (Tentative) Rev 0.1, 2026-02-26: https://www.nkon.nl/es/amfile/file/download/file/1790/product/6040/ (opened)
13. Molicel P45B Cell Specifications Ver 0.2: https://www.kronium.cz/uploads/p45b-datasheet.pdf (opened). The imrbatteries copy did not download as a PDF.
14. Molicel P42A Product Data Sheet V4: https://www.rcscomponents.kiev.ua/datasheets/INR21700P42A-V4-80092.pdf (opened)
15. Molicel P28A Product Data Sheet V2: https://www.rosebatteries.com/hubfs/INR18650P28A-V2-80093.pdf (opened)
16. LG M58T Product Specification Rev 1.5, 2022-05-31: https://www.nkon.nl/fr/amfile/file/download/file/190/product/5299 (opened)
17. LG MJ1 Product Specification Rev 1, 2016-06-30: https://cdn.shopify.com/s/files/1/0721/2761/1190/files/LG-MJ1.pdf (opened)
18. Samsung 53G spec Ver 1.2 (2022-05-25): https://www.nkon.nl/de/amfile/file/download/file/168/product/5396 (opened)
19. Samsung 50E spec V1.0 (2019-11-05): https://shop.aceongroup.com/cdn/shop/files/RLII-CSI-1618_Samsung_50E_DATASHEET.pdf (opened). An older 2018 "Tentative" copy is at https://static.rapidonline.com/pdf/10-5180_v1.pdf (opened, header only)
20. Samsung "Introduction of INR21700-50S" 2021: https://salespot.com.ua/content/files/introduction-of-inr21700-50s_2021_v220210104-66391931.pdf (opened)
21. Samsung 40T spec Ver 0.0, Dec 2017: https://piekarz.pl/pdf/50840 (opened)
22. Sony VTC6 Technical Information Rev 0.1, 2015-01-20: https://www.kronium.cz/uploads/SONY_US18650VTC6.pdf (opened)
23. Panasonic NCR18650GA spec: https://wamtechnik.pl/wp-content/uploads/2018/07/NCR18650GA1.pdf (opened); Conrad tentative copy: https://asset.conrad.com/media10/add/160267/c1/-/gl/002729929DS00/tehnicni-podatki-2729929-panasonic-specialni-akumulatorji-18650-li-ion-367-v-3450-mah.pdf (opened)
24. EVE 50PL spec version A, 2024-11-29: https://eurolamp.ua/shop/wp-content/uploads/eve-inr21700-50pl-datasheet.pdf (opened)
25. EVE 50E spec, effective 2022-05-23: https://www.nkon.nl/en/amfile/file/download/file/275/product/5496 (opened)
26. BAK N21700CG-50E technical report 2022-11-02: https://cdn.shopify.com/s/files/1/1820/0269/files/BAK_N21700CG-50E_5.0Ah_technical_report_20221102.pdf (opened)
27. Ampace 21700A ("Jumbo Power") spec Rev A, 2025-03-12: https://www.18650batterystore.com/cdn/shop/files/PS-GC-Jumbo-Power_21700-Spec._Rev._A_400_cycles__20250313.pdf (opened)
28. Tenpower 60XG spec V0.1 draft, effective 2025-12-09: https://www.nkon.nl/fr/amfile/file/download/file/1843/product/6073/ (opened)
29. Amprius Product Catalog (©2026; SA110-R3, SA112-R4, SA117-R3, SA124-R1): https://amprius.com/documents/Amprius_Product_Catalog.pdf (opened)
30. Amprius SA17 TDS R4 (Q3 2025): https://kulr.ai/wp-content/uploads/2025/08/Amprius-SA-17-Datasheet.pdf (opened)
31. CBAK 40130FS spec (2025-06-13): https://www.nkon.nl/en/amfile/file/download/file/885/product/5904/ (opened)

Secondary:
32. "Leading Cell Performance Comparison for Drone Applications" (compiled from company sites; P60C marked tentative), 2026-06: https://www.unmannedsystemstechnology.com/wp-content/uploads/2026/06/Drone-Cell-Performance-Comparison-Table.pdf (opened)
33. Mooch, P45B bench test, BLF, 2022-05-17: https://budgetlightforum.com/t/bench-test-results-molicel-p45b-50a-4500mah-21700/70213 (opened; the data tables are images)
34. Mooch P30B retest (Feb 2025), P50B and 50S tests, e-cigarette-forum.com: the pages would not open (browser-validation wall). Only search snippets were seen.
35. lygte-info P28A review: https://lygte-info.dk/review/batteries2012/Molicel%20INR18650-P28A%202800mAh%20%28Gray%29%20UK.html (opened; numbers in images only)
36. Tesla 4680 teardown (InsideEVs) and Batemo measurement: seen in search snippets only, not opened.
37. Retailer figures (18650batterystore, NKON, imrbatteries) for 50S mass and the VTC6 15/30 A rating: search snippets only. 18650batterystore returned HTTP 429.

## Part 2. Pouch-cell and semi-solid-state drone packs

Conventions:
- "Opened" = I opened the page myself with WebFetch. "Snippet" = figure seen only in a search-engine summary; treat as secondary.
- Pack Wh/kg = stated Wh (or Ah x nominal V when Wh not given) / stated pack mass. Pack Wh/L = Wh / (L x W x H box from stated dimensions). Box volume ignores leads, so Wh/L is slightly optimistic.
- No maker stated whether the mass includes leads and connector unless noted. The Tattu pages list the discharge lead (e.g. 160-200 mm of 8 AWG) as part of the product, so the net mass very probably includes it, but none says so explicitly.
- Tattu/Grepow pages carry the line: "Any C-rating shown for this product refers to the discharge capability of the battery cells only." The pack limit is the stated "max continuous discharge current" in A, where given.
- Cell-level vs pack-level is labelled every time. Every Amprius figure is CELL-level unless a pack is named.

---

### 1. Semi-solid-state packs (chemistry as stated by the maker)

Stated chemistry: Tattu/Grepow say "high-nickel NMC cathode, silicon-carbon anode, coated/ceramic separator, dual-electrolyte semi-solid". The product titles call them "Semi-Solid State UAV LiPo Battery". Foxtech says "semi-solid-state Li-ion" and also uses "solid-state" in the product name. T-Drones Ares says "Semi-Solid Li-Ion". Herewin says "High Voltage Semi-Solid" and names no chemistry. None is an all-solid-state cell.

#### 1a. Tattu (Grepow), maker pages

| Pack (SKU) | S | Ah | V nom | Wh | Mass g | Dims mm | Pack Wh/kg (computed) | Pack Wh/L (computed) | Max cont. (as stated) | Pulse | Charge V/cell | Min V/cell | Cycles | Temp | Price | Source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 380 Wh/kg 36 Ah 12S (TARBG3836K12S10X), retail page | 12 | 36 | 44.4 | 1598.4 | 4500 ±100 | 210x89x118.5 | 1598.4/4.500 = **355** | 1598.4/2.215 L = **722** | **100 A (2.8 C)**; "10C" label | 150 A (≤15 s) | 50.4/12 = 4.20 | 30/12 = 2.50 (feature text says 2.75) | >300 | discharge -20 to 60 °C; charge 10-50 °C | $1,967.34 | genstattu.com [S1], opened |
| Same pack, Grepow series table | 12 | 36 | 44.4 | 1598.4 | 4600 ±200 | 127x89x209.5 | 1598.4/4.600 = 347 (table prints 342.65) | 1598.4/2.368 = 675 | 108 A (column labelled "3C"); feature text says "continuous discharge rate of 1C" | 360 A | not stated | land-off 34.32/12 = 2.86 | n/s | n/s | - | grepow.com 380 series [S2], opened |
| 380 series 36 Ah 6S (TARBG3836K06S10X) | 6 | 36 | 22.2 | 799.2 | 2250 | 59x89x206.5 | 799.2/2.250 = **355** | 799.2/1.084 = **737** | 108 A (3C col.) / "1C" text | 360 A | n/s | 17.16/6 = 2.86 | n/s | n/s | $999.04 (retail, out of stock) | [S2], opened; price [S3] |
| 380 series 12 Ah 6S (TARBG3812K06S10X) | 6 | 12 | 22.2 | 266.4 | 860 | 32x71.5x192 | 266.4/0.860 = **310** | 266.4/0.439 = **606** | 36 A | 120 A | n/s | 2.86 | n/s | n/s | $333.03 (retail) | [S2], opened |
| 380 series 8 Ah 6S (TARBG388K06S10X) | 6 | 8 | 22.2 | 177.6 | 585 | 27x65.5x176 | 177.6/0.585 = **304** | 177.6/0.311 = **570** | 24 A | 80 A | n/s | 2.86 | n/s | n/s | - | [S2], opened |
| 380 series 87 Ah 6S | 6 | 87 | 22.2 | 1931.4 | 5300 | 59.5x151.5x287 | 1931.4/5.300 = 364 | 1931.4/2.587 = 747 | 261 A | 870 A | n/s | 2.86 | n/s | n/s | - | [S2], opened |
| 350 Wh/kg 33 Ah 12S (TARBG3533K12S10X), Tattu official page | 12 | 33 (@0.5C) | 44.4 | 1465.2 | 4557 | 212x89.5x118.4 | 1465.2/4.557 = **322** (not 350) | 1465.2/2.247 = **652** | **33 A (1.0 C)** | 330 A (≤15 s) on tattuworld; 150 A on genstattu | 4.20 | 30/12 = 2.50; range text 2.75 | >500; ">80 % after 500+" | discharge -20 to 60 °C | $1,463.58 (genstattu, out of stock) | tattuworld.com [S4] and genstattu.com [S5], both opened |
| 350 Wh/kg "26.3 Ah" 12S (TARBG3536812S10X) | 12 | 36.8 in table / 26.3 in title | 44.4 | 1633.92 / 1167.72 | 5081 | 212x91.5x125.6 | 1633.92/5.081 = 322 (or 230 with the other figure) | 1633.92/2.437 = 671 | 36.8 A (1.0 C) | 150 A | 4.20 | 2.50 | >500 | -20 to 60 °C | - | tattuworld.com [S6], opened (page contradicts itself) |
| 330 Wh/kg 33 Ah 6S (TARBG3333K06S10X) | 6 | 33 | 22.2 | 732.6 | 2324 | 62.1x91.5x207 | 732.6/2.324 = **315** | 732.6/1.176 = **623** | 99 A (3 C column); "1-3C" text | 330 A ≤15 s | n/s | 17.7/6 = 2.95 | >1,200 | -40 to 60 °C | $731.79 (retail) | grepow.com 330 series [S7], opened |
| 330 Wh/kg 33 Ah 12S | 12 | 33 | 44.4 | 1465.2 | 4672 | 124.7x91.5x212 | 314 | 1465.2/2.419 = 606 | 99 A | 330 A | n/s | 2.95 | >1,200 | -40 to 60 °C | $1,463.58 | [S7], opened |
| 300 Wh/kg 30 Ah 6S (TARBG3030K06S10X) | 6 | 30 | 22.2 | 666 | 2324 ±200 | 62.1x91.5x207 | 666/2.324 = **287** | 666/1.176 = **566** | 90 A (3 C) | 300 A ≤15 s | cell option 4.2 | 18.3/6 = 3.05 | >1,200 | -40 to 60 °C | - | grepow.com 300 series [S8], opened |
| 300 Wh/kg 17 Ah 6S | 6 | 17 | 22.2 | 377.4 | 1376 | 50.7x71.5x191.5 | 274 | 377.4/0.694 = 544 | 51 A | 170 A | 4.2 | 3.05 | >1,200 | -40 to 60 °C | - | [S8], opened |
| Tattu "NMC semi-solid" 30 Ah 6S 5C (TARB1130K0605X) | 6 | 30 | 22.2 | 666 | 2525 ±20 | 206x90x65 | 666/2.525 = **264** (page says 275) | 666/1.205 = **553** | **90 A (3 C)** | 150 A (5 C) <3 s | 4.2 (range text) | 2.75 | >300 | n/s | - | grepow.com [S9], opened |

Grepow 350 series table [S10] (opened): 26-99 Ah, 4S-18S, stated 319-340 Wh/kg, continuous column "3C", text "1-3C", land-off 2.88 V/cell, >1,200 cycles, -40 to 60 °C. The page has arithmetic errors (e.g. a 33 Ah 6S listed at 273.6 Wh). I did not use it for per-model figures.

#### 1b. Other semi-solid makers

| Pack | S | Ah | V nom | Wh | Mass g | Dims mm | Pack Wh/kg (computed) | Pack Wh/L | Cont. | Pulse | Charge V/cell | Min V/cell | Cycles | Temp | Price | Source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Herewin HV semi-solid 6S1P 28.5 Ah (P90110165EV) | 6 | 28.5 | 23.4 (3.9 V/cell) | not stated; 28.5x23.4 = 666.9 | 2410 ±100 | 59x117x182 | 666.9/2.410 = **277** (page claims 310) | 666.9/1.256 = **531** | "Max discharge rate 10C" (no continuous/peak split) | - | not stated (3.9 V nominal implies an HV cell, but the charge voltage is not stated) | n/s | ≥100 | n/s | quote only | herewinpower.com [S11], opened |
| Herewin HV semi-solid 12S1P 67 Ah (P10165245EU) | 12 | 67 | 47.4 | 3175.8 (computed) | 11000 ±100 | 129x171x263 | **289** (page claims 300) | 3175.8/5.801 = **547** | "Max 10C" | - | n/s | n/s | ≥300 | n/s | quote | [S12], opened |
| T-Drones Ares 6S 22 Ah "Semi-Solid Li-Ion" | 6 | 22 | 22.2 | not stated; 488.4 computed | 1980 | 195x77x67 | 488.4/1.980 = **247** (page 247) | 488.4/1.006 = **486** | 5C stated as "150 A" (5C x 22 Ah = 110 A; inconsistent) | 10C (220 A) | range 25.2-16.8 V → 4.2 | 2.8 | 300 | discharge -10 to 65 °C; charge 0-45 °C | €525 | kopterworx.com (reseller) [S13], opened |
| T-Drones Ares 6S 30 Ah | 6 | 30 | 22.2 | 666 | 2570 | 213x91x65 | 259 | 666/1.260 = 529 | - | - | - | - | - | - | - | resellers, **snippet only** [S14] |
| Foxtech Diamond Pro "310 Wh/kg" 6S/12S/14S 22-33 Ah | - | - | - | - | "2.00 KGS" for the whole listing | n/s | cannot compute | - | n/s | n/s | n/s | n/s | ">500" | n/s | $310-$1,086 | store.foxtech.com [S15], opened; no per-variant data |
| Foxtech Diamond "400 Wh/kg 4.45 V" 77 Ah 6S-24S | - | 77 | page says "nominal voltage to 4.45 V per cell" (very likely the charge voltage; not clarified) | - | "2.00 KGS" (impossible for 77 Ah; looks like a listing placeholder) | n/s | cannot compute | - | **0.9 C**, max 70 A | 3 C | 4.45 (see note) | n/s | 400 | n/s | $1,057-$4,230 | store.foxtech.com [S16], opened |

#### 1c. Silicon-anode Li-ion pouch (Amprius SiCore). CELL-level, maker datasheets

Source: Amprius Product Portfolio Q4 2026 PDF (file modified 2026-11-16) [S17], opened and text-extracted. Each cell's mass is stated as "including packaging". Pack Wh/kg is not applicable here.

| Cell | Ah (C/5 typ.) | Wh typ. | V nom / charge / min | Mass g | Dims L1xW1xT1 mm | Cell Wh/kg computed (stated) | Cell Wh/L stated | Max cont. | Pulse ≤30 s | Cycle life | Temp (discharge) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SA03 Energy | 11.84 | 40.26 | 3.40 / 4.20 / 2.50 | 102.0 | 139.0x52.5x6.32 | 395 (400 @C/5) | 875 | **11.6 A (1 C)** | 3 C | 300 (100 % DoD to 80 %) | -20 to 55 °C |
| SA02 Balanced | 11.25 | 39.38 | 3.50 / 4.20 / 2.50 | 111.2 | 139.5x52.5x6.74 | 354 (340 @1C) | 770 | 33 A (3 C) | 5 C | 700 | -20 to 55 °C |
| SA08 Power | 11.05 | 37.57 | 3.40 / 4.20 / 2.50 | 106.5 | 144.5x52.0x6.25 | 353 (345 @1C) | 750 | 54 A (5 C) | 8 C | 250 (+1C/-3C) | -20 to 60 °C |
| SA504 High energy + high power | 11.05 | 37.57 | 3.40 / 4.20 / 2.50 | 97.3 | 125.4x42.2x8.25 | 386 (390 @C/5) | 860 | 66.3 A (6 C) | 8 C | 500 | -20 to 60 °C |
| SA88 Ultra-high power (NMCA) | 10.2 | 35.19 | 3.45 / 4.20 / 2.50 | 96.5 | 145x60.3x5.2 | 365 (365 @C/5) | 790 | **102 A (10 C)** | 15 C | 200 | -20 to 60 °C |
| SA134 Power balanced (large) | 35.4 | 123.9 | 3.50 / 4.20 / 2.50 | 378.0 | 187x87x9.8 | 328 (330 @C/5) | 765 | 139 A (4 C) | 8 C | 600 | -20 to 60 °C |
| SA147 High energy, PRELIMINARY | 4.4 (C/10) | 15 | 3.40 / **4.25** / **2.20** | 33.6 | 56.5x49.5x5.6 | 446 (445 @C/10) | 955 | 4.35 A (1 C) | 1 C | 200 (1C/1C) | -10 to 50 °C |

The datasheets include rate-capability, cycle and temperature curves, but those are graphics and their values could not be extracted as text.

#### 1d. Packs built from Amprius SA08 cells

| Pack | Config | Ah | V nom | Wh | Mass | Dims mm | Pack Wh/kg (computed) | Pack Wh/L | Cont. | Pulse | Charge / min | Status | Source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Dan Energy TN6S2P-SA08 | 6S2P | 22.1 | 20.4 | 451 | 1.49 kg (no BMS); 1.72 kg (60/80 A BMS); 1.92 kg (150 A BMS) | 175x63x119 (no BMS) | 451/1.49 = **303** (page says 360, the cell figure); with 80 A BMS 451/1.72 = **262** | 451/1.312 = 344 (loose box) | 108 A (5 C) | 172.8 A (8 C) ≤30 s | 25.2 V (4.2) / 15 V (2.5) | **"Coming Soon / contact us"** | danenergy.com [S18], opened |
| Upgrade Energy GOLD V1 6S3P 33.3 Ah | 6S3P | 33.3 | ~20.4 (not stated) | 679 | 2.0 kg | 154x106x59 | 679/2.0 = **340** | 679/0.963 = **705** | 990 W continuous (≈ 48 A, ≈ 1.5 C at 20.4 V; my conversion) | 168 A peak | 25.2 V max / 15.3 V min | listed | unmannedsystemstechnology.com, **snippet only** (page returned 403) [S19] |
| Upgrade Energy RED V4 6S6P 30 Ah (Molicel; **cylindrical**, not pouch) | 6S6P | 30 | 21.6 | 648 | 2.6 kg | - | 249 (stated) | - | - | - | 25.2 / 15.3 V | listed | **snippet only** [S20] |

---

### 2. Conventional LiPo and LiHV packs (Tattu / Gens Ace maker pages)

| Pack | S | Ah | V | Wh | Mass g | Dims mm | Pack Wh/kg | Pack Wh/L | Label C cont./burst | Pack max cont. A (stated) | Charge V/cell | Cycles | Price | Source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Gens Ace G-Tech 2200 3S 25C (EC3) | 3 | 2.2 | 11.1 | 24.42 | 169 ±20 | 107x33x23 | 24.42/0.169 = **145** | 24.42/0.0812 = **301** | 25C / 50C | not stated | 4.2 | - | $24.11 | genstattu.com [S21], opened |
| Tattu G-Tech 4S 5200 35C | 4 | 5.2 | 14.8 | 76.96 | 436.5 | 133x45x33.5 | **176** | 76.96/0.2005 = **384** | 35C / 70C | n/s | n/s | - | - | grepow.com [S22], opened |
| Tattu 6S 6000 35C | 6 | 6.0 | 22.2 | 133.2 | 885 ±20 | 148x45x59 | **151** | 133.2/0.393 = **339** | 35C / 70C | n/s | n/s | - | - | grepow.com [S23], opened |
| Tattu G-Tech 6S 10000 30C | 6 | 10 | 22.2 | 222 | 1350 ±20 | 176x66x58 | **164** | 222/0.674 = **330** | 30C / 60C | n/s | n/s | n/s | - | grepow.com [S24], opened |
| Tattu Plus 6S 10000 25C (smart) | 6 | 10 | 22.2 | 222 | 1517 ±20 | 186x70x63 | 146 | 222/0.820 = 271 | 25C | - | - | - | - | **snippet only** [S25] |
| Tattu Plus 6S 16000 15C (smart, XT90S) | 6 | 16 | 22.2 | 355.2 | 1932 | 203x82x70 | **184** | 355.2/1.165 = **305** | 15C / 30C | **60 A (3.75 C)**, pulse 90 A | 4.2 (25.2 V) | >500 | $360.99 | genstattu.com [S26], opened |
| Tattu Plus 6S 22000 25C (smart, AS150+XT150) | 6 | 22 | 22.2 | 488.4 | 2650 | 214x96x68 | **184** | 488.4/1.397 = **350** | 25C / 50C | **80 A (3.6 C)**, pulse 120 A | 4.2 | >500 | $486.99 | genstattu.com [S27], opened |
| Tattu G-Tech 6S 30000 25C | 6 | 30 | 22.2 | 666 | 3494 ±30 | 216x125x61 | **191** | 666/1.647 = **404** | 25C / 50C | n/s | n/s | n/s | - | grepow.com [S28], opened |
| **LiHV**: Tattu HV 4.35 V 6S 22000 25C (XT90-S) | 6 | 22 (min 19.6) | 22.8 | 501.6 | 2400 ±120 | 66.5x98x207 | 501.6/2.400 = **209** | 501.6/1.349 = **372** | "25C" in title | **60 A (2.73 C) at 10-45 °C; 0.5 C at 0-10 °C; 0.2 C at -20-0 °C**; 100 A ≤3 s | 4.35 (26.1 V) | n/s | $210 | store.foxtech.com [S29], opened |
| LiHV: Tattu HV 6S 23000 25C (2020 article) | 6 | 23 | 22.8 | 524.4 | 2470 ±20 | 207x90x62 | 212 | 524.4/1.155 = 454 | 25C / 50C | n/s | 4.35 | - | - | grepow.com news, 2020-04-27 [S30], opened (dated) |
| LiHV: Tattu HV 6S 25000 10C (2020 article) | 6 | 25 | 22.8 | 570 | 2577 ±20 | 207x91x65 | 221 | 570/1.224 = 466 | 10C / 20C | n/s | 4.35 | - | - | [S30], opened (dated) |

Minimum voltage is not given on these LiPo pages. The Tattu HV page gives a pack discharge cut-off of 19.2 V, which is 3.2 V per cell.

---

### 3. Li-ion pouch packs for long endurance

Summary of what was found:
- T-Drones Ares 6S 22 Ah (247 Wh/kg, 486 Wh/L, 5C stated): see §1b. The maker calls it "Semi-Solid Li-Ion".
- Packs using Amprius SA08 cells: 303 Wh/kg without a BMS and 262 Wh/kg with an 80 A BMS (Dan Energy, "coming soon"). Upgrade Energy GOLD: 340 Wh/kg (snippet only).
- I did **not** find a maker page for a conventional (graphite-anode) Li-ion *pouch* drone pack from Tattu, Foxtech or MaxAmps. The Foxtech Li-ion 6S 30 Ah appears only in a forum mention. The Upgrade Energy RED line uses cylindrical Molicel cells.

---

### 4. Independent tests and published curves

| Item | What was measured | Date | Source |
|---|---|---|---|
| Foxtech 6S 30 Ah "semi-solid lipo" (bench, hobbyist) | 29.36 Ah delivered at ~30 A (~1 C) to **2.5 V/cell** (15 V); cell spread <15 mV for the first 90 %, approaching 100 mV near 2.5 V; size and mass "within 5 %" of a Tattu 25 Ah LiHV pack (no absolute mass) | 2021-07-19 | ArduPilot forum [S31], opened |
| Same pack type, flight | 82.5 min hover, 4.5-4.6 kg AUW quad, ~29-29.5 Ah used; another user reported power drop at 3.5 V/cell at ~80 A (~3.6 C) with cut-out at 21 V; Foxtech gave a 2.7 V/cell minimum, a Foxtech representative said 3.0 V/cell | 2021-07 to 2021-08 | [S31], opened |
| Tattu 350 Wh/kg 12S | Maker claim only: "Maintains 96 % efficiency at -20 °C"; no method or curve | undated | [S4], opened |
| Amprius cells | Maker rate-capability (C/5 to 6-10 C) and -20 to 60 °C discharge curves are published in the datasheets as graphics; values not extractable | Q4 2026 | [S17], opened |
| PAWELL (Ukraine) cold pack | Claim: ~90 % capacity at -20 °C vs 50-60 % for LiPo; reports say no independent verification published | 2026 | techradar/techspot, **snippet only** [S32] |

No independent lab test was found of a current semi-solid pack's usable energy at 1-5 C, its voltage sag, or its cold behaviour.

---

### 5. Not verified / not purchasable

- **CNHL**: chinahobbyline.com returned HTTP 429. Snippet only: 10000 mAh 6S 100C at about 1200 g (≈185 Wh/kg). Not verified.
- **Zeee, Gaoneng/GNB**: not researched (time).
- **Foxtech Diamond**: no per-variant mass, dimensions or C-rate on the maker pages, so pack Wh/kg cannot be computed.
- **Amprius SiCore 500 (500 Wh/kg)**: press snippet only. Commercial availability is "expected Q4 2026" and was not confirmed.
- **Lyten Li-S**: "taking orders" (May 2025 press). No pack specification published.
- **Factorial, Solid Power, QuantumScape, Cuberg, Zeta**: not researched. No purchasable drone pack was found incidentally.
- **Cell-level LiPo datasheets** (to check the 1.3/2.2/5/10/16/22/30 Ah cell table directly): none opened. Only pack-level data was available.
- **Conventional Li-ion pouch cell datasheets** (graphite anode, ~10/50/100 Ah): none opened.
- Several maker pages contradict themselves (Tattu 26.3 vs 36.8 Ah; the 350 series' "350 Wh/kg" computes to 322; Grepow 350 table energy errors; Foxtech 2.00 kg placeholder). Those discrepancies are recorded in the tables.

---

### Sources (all accessed 2026-12-27)

- [S1] https://genstattu.com/tattu-36000mah-12s-10c-44-4v-lipo-battery-as150-plug-semi-solid-380wh-kg/ (opened)
- [S2] https://www.grepow.com/semi-solid-state-battery/380wh-kg-series-high-energy-density-battery-pack.html (opened; undated)
- [S3] https://genstattu.com/semi-solid-state-battery-for-uav (opened; category/prices)
- [S4] https://tattuworld.com/semi-solid-state-battery/semi-solid-350wh-kg-33000mah-44-4v-10c-12s-battery.html (opened; undated)
- [S5] https://genstattu.com/tattu-semi-solid-state-350wh-kg-33000mah-10c-44-4v-12s1p-lipo-battery-pack-with-as150u-f-plug/ (opened)
- [S6] https://www.tattuworld.com/products/tattu-350wh-kg-26300mah-12s1p-44-4v-10c-semi-solid-state-uav-lipo-battery.html (opened)
- [S7] https://grepow.com/semi-solid-state-battery/330wh-kg-series-high-energy-density-battery-pack.html (opened)
- [S8] https://grepow.com/semi-solid-state-battery/300wh-kg-series-high-energy-density-battery-pack.html (opened)
- [S9] https://grepow.com/semi-solid-state-battery/tattu-g-tech-6s-30000mah-22-2v-5c-lipo-drone-nmc-battery.html (opened)
- [S10] https://grepow.com/semi-solid-state-battery/350wh-kg-series-high-energy-density-battery-pack.html (opened; related news dated 2025-02-18)
- [S11] https://www.herewinpower.com/product/high-voltage-semi-solid-6s1p-23-4v-28500mah-uav-battery/ (opened; ©2026)
- [S12] https://www.herewinpower.com/product/high-voltage-semi-solid-12s1p-47-4v-67000mah-uav-battery/ (opened)
- [S13] https://www.kopterworx.com/t-drones-ares-22000mah-22-2v-6s-li-ion.html (opened; reseller)
- [S14] bzbuas.com / rcdrone.top Ares 6S 30 Ah listings (snippet only; bzbuas page 404)
- [S15] https://store.foxtech.com/diamond-pro-310wh-kg-semi-solid-state-li-ion-batter (opened)
- [S16] https://store.foxtech.com/diamond-400wh-kg-4-45v-high-voltage-battery (opened)
- [S17] https://amprius.com/documents/Amprius_Product_Catalog.pdf ("Product Portfolio Q4 2026", PDF modified 2026-11-16; opened, text extracted)
- [S18] https://www.danenergy.com/catalog/lithium-ion-battery-packs/premium-high-power-amprius-sa08-li-pouch-battery-22100mah-20-4v-108a-max (opened)
- [S19] https://www.unmannedsystemstechnology.com/company/upgrade-energy/gold-v1-6s3p-33-3ah-as150-amprius-sa08/ (403; snippet only)
- [S20] https://www.unmannedsystemstechnology.com/company/upgrade-energy/red-v4-6s6p-30ah-as150/ (snippet only)
- [S21] https://genstattu.com/gens-ace-2200mah-3s-11-1v-25c-g-tech-lipo-battery-pack-with-ec3-plug-for-rc-plane/ (opened)
- [S22] https://www.grepow.com/uav-battery/tattu-g-tech-4s-5200mah-14-8v-35c-lipo-drone-battery.html (opened)
- [S23] https://www.grepow.com/uav-battery/tattu-6s-6000mah-22-2v-35c-lipo-drone-battery.html (opened)
- [S24] https://grepow.com/uav-battery/tattu-g-tech-6s-10000mah-22-2v-30c-lipo-drone-battery.html (opened)
- [S25] https://genstattu.com/ta-p2-25c-10000-6s1p-ec5.html (snippet only)
- [S26] https://genstattu.com/tattu-plus-16000mah-6s-15c-22-2v-lipo-battery-pack-with-xt90s/ (opened)
- [S27] https://genstattu.com/ta-p2-25c-22000-6s1p-as150.html (opened)
- [S28] https://www.grepow.com/uav-battery/tattu-g-tech-6s-30000mah-22-2v-25c-lipo-drone-battery.html (opened)
- [S29] https://store.foxtech.com/tattu-hv-series-6s-22000mah-25c-uav-drone-battery (opened)
- [S30] https://www.grepow.com/battery-news/tattu-6s-high-voltage-uav-drone-battery.html (opened; dated 2020-04-27)
- [S31] https://discuss.ardupilot.org/t/foxtech-30000mah-6s-battery-any-one-try-it/57151?page=2 (opened; posts 2021-2022)
- [S32] https://www.techspot.com/news/114780-ukrainian-engineers-they-built-drone-batteries-keep-about.html (snippet only)

## Part 3. Pack overhead, energy under load, current ceiling, reserve and cold

Compiled 2026-12-27. Every figure below was read from a source listed at the end. My own arithmetic (ratios, fractions) is marked "calc". Figures read off a chart by eye are marked "chart read, approx." and carry roughly ±0.3 Wh or ±100 mAh of reading error. Independent tests are labelled **[TEST]**. Maker datasheets are labelled **[DS]**. Retailer or maker listings are labelled **[LISTING]**. Forum posts are labelled **[FORUM]**.

Program assumptions under review: pack-level 200 Wh/kg against a cell-level table of about 260 Wh/kg (about 24 % of pack mass is overhead); rated Wh at nominal voltage whatever the rate; a 3C continuous ceiling for Li-ion; a 20 % reserve.

---

### 1. Pack overhead (pack mass ÷ bare-cell mass)

Cell masses used (calc basis):

| Cell | Datasheet max mass | Measured mass [TEST] | Rated capacity / energy | Source |
|---|---|---|---|---|
| Molicel P42A | 70 g max [DS] | 66.5 g (lygte, 1-2019) | 4200 mAh typ, 15.5 Wh typ; min 4000 mAh / 14.7 Wh; datasheet states 230 Wh/kg | S1, S10 |
| Molicel P50B | 71 g max [DS] | — | 5000 mAh typ, 18.0 Wh; datasheet states 260 Wh/kg | S2 |
| Molicel P45B | 70.0 g max [DS] | — | 4.5 Ah typ | S4 |
| Samsung 50S | 72 g, "stated weight 72.7 g" [LISTING, NKON]; Samsung intro doc gives no mass | — | 5000 mAh typ, min 4800 @10 A | S3, S22 |
| Sony/Murata VTC6 | 48 g [LISTING, NKON] (Murata datasheet not opened) | 46.9 g (lygte, 7-2016) | 3120 typ / 3000 min mAh | S10, S23 |
| Samsung 50E | 69.5 g max [DS] | 69.0 g (lygte, 12-2018) | min 4900 mAh @0.2C, 3.63 V nominal | S5, S10 |

#### Pack table

Ratio = stated pack mass ÷ (cell count × datasheet max cell mass) (calc). Where a measured mass exists, the ratio against measured mass is also shown. Pack Wh/kg = stated or computed pack Wh ÷ stated pack mass (calc).

| # | Pack (maker) | Config | Cell | Stated pack mass | Leads/connector included? | Cells' mass (max) | Ratio (max mass) | Ratio (measured mass) | Pack Wh | Pack Wh/kg (calc) | Stated continuous current | Source, date |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Upgrade Energy Dark Lithium 6S 4100 | 6S1P | P42A | 420 g | XT60 + JST-XH listed; inclusion in mass not stated | 420 g | 1.00 | 1.05 | 90.7 (calc, 6×4.2×3.6) | 216 | "Maximum Discharge 25C (45A)" | S11 (ProgressiveRC listing, read 2026-12) |
| 2 | GEPRC VTC6 6S1P 3000 | 6S1P | VTC6 | 304.2 g | XT60 power lead; inclusion not stated | 288 g | 1.06 | 1.08 | 64.8 (calc) | 213 | 30 A max continuous | S12 (fpv24 listing) |
| 3 | GEPRC VTC6 6S2P 6000 | 6S2P | VTC6 | 607 g | XT60; inclusion not stated | 576 g | 1.05 | 1.08 | 129.6 (calc) | 214 | 30 A max continuous | S13 (GetFPV listing) |
| 4 | WREKD / Nexus Battery Systems | 4S1P | P42A | 300 g | "Custom discharge cables" included; inclusion in mass not stated | 280 g | 1.07 | 1.13 | 60.48 (stated) | 202 | 45 A | S14 |
| 5 | WREKD / Nexus | 11S2P | P42A | 1650 g | as above | 1540 g | 1.07 | 1.13 | 332.64 (stated) | 202 | 90 A | S14 |
| 6 | WREKD / Nexus | 6S4P | P42A | 1800 g | as above | 1680 g | 1.07 | 1.13 | 362.88 (stated) | 202 | 180 A | S14 |
| 7 | WREKD / Nexus | 6S7P | P42A | 3150 g | as above | 2940 g | 1.07 | 1.13 | 635.04 (stated) | 202 | 315 A | S14 |
| 8 | WREKD / Nexus | 6S10P | P42A | 4500 g | as above | 4200 g | 1.07 | 1.13 | 907.2 (stated) | 202 | 450 A | S14 |
| 9 | Dan-Tech TN6S1P-P50B-01 | 6S1P | P50B | 0.5 kg | PVC shrink; connector XT90 (no-BMS version) | 426 g | 1.17 | — | 108 | 216 | 25 A cont.; 60 A "max continuous" | S15 (Dan-Tech 6S datasheet, undated) |
| 10 | Dan-Tech TN6S3P-P50B-01 | 6S3P | P50B | 1.4 kg | as above | 1278 g | 1.10 | — | 324 | 231 | 75 A; 120 A max cont. | S15 |
| 11 | Dan-Tech TN12S3P-P50B-01 | 12S3P | P50B | 2.8 kg | as above | 2556 g | 1.10 | — | 648 | 231 | 75 A; 180 A max cont. | S16 (Dan-Tech 12S datasheet) |
| 12 | Dan-Tech TN12S6P-P50B | 12S6P | P50B | 5.5 kg (datasheet); web page 5.54 kg no BMS, 6.05 kg with BMS | web: "No BMS, no connector" for the current rating | 5112 g | 1.08 (5.54 kg); 1.18 with BMS | — | 1296 | 234 (no BMS); 214 (BMS) | 150 A; 360 A "when discharge is cut off at 80°C cell temperature" | S16, S17 |
| 13 | Dan-Tech TN6S1P-50S-01 | 6S1P | 50S | 0.5 kg | as #9 | 432 g | 1.16 | — | 108 | 216 | 25 A; 45 A max cont. | S15 |
| 14 | Dan-Tech TN6S3P-50S-01 | 6S3P | 50S | 1.4 kg | as #9 | 1296 g | 1.08 | — | 324 | 231 | 75 A; 90 A | S15 |
| 15 | Dan-Tech TN12S3P-50S-01 | 12S3P | 50S | 2.8 kg | as #9 | 2592 g | 1.08 | — | 648 | 231 | 75 A; 135 A | S16 |
| 16 | Dan-Tech TN12S6P-50S-01 | 12S6P | 50S | 5.5 kg | as #9 | 5184 g | 1.06 | — | 1296 | 236 | 150 A; 270 A | S16 |
| 17 | Dan-Tech TN14S8P-50S | 14S8P | 50S | 8.62 kg no BMS; 9.41 kg with BMS | "no BMS, no connector" | 8064 g | 1.07 no BMS; 1.17 with BMS | — | 2016 | 234 / 214 | 200 A without temperature cut-off; 360 A with 80 °C cut-off | S18 |

**Statistics (calc, rows 1-17, no-BMS figure where both are given; the with-BMS variants of #12 and #17 are excluded):** range **1.00-1.17**; median **≈1.07-1.08** (the median of all 20 values in my working, including the BMS variants, is 1.07). In other words the overhead is **about 7 % of cell mass, or 6-7 % of pack mass**, not 24 %. A smart BMS adds a further 0.51 kg on the 12S6P (≈10 % of cell mass) and 0.79 kg on the 14S8P (≈10 %) (calc from S17, S18).

**Variation with size (calc):**
- Dan-Tech, one maker using the same construction: 6 cells → 1.16-1.17; 18-36 cells → 1.08-1.10; 72-112 cells → 1.06-1.08. Overhead falls as the cell count grows. Caveat: the masses are rounded to 0.1 kg, so the 6-cell figures (0.5 kg) carry ±10 % rounding.
- FPV makers (Upgrade Energy, GEPRC) reach 1.00-1.08 even at 6-12 cells. Their packs are minimal: shrink wrap, short leads, no case.
- WREKD/Nexus gives exactly 75 g per cell for every configuration from 4S1P to 6S10P (calc: 300/4 = 1650/22 = 1800/24 = 3150/42 = 4500/60 = 75). These masses look formula-generated rather than weighed, so they count as one data point, not five.
- 4S2P against 12S8P: I found no listing for either exact configuration with a stated mass. Interpolating the Dan-Tech trend gives about 1.10-1.15 for an 8-cell pack and about 1.06-1.07 for a 96-cell pack (calc, interpolation).

**Pack-level Wh/kg (calc):** 202-216 Wh/kg for P42A or VTC6 packs; 216 for 6-cell P50B or 50S packs; 231-236 for 18-112-cell P50B or 50S packs without a BMS; 214 with a BMS.

**Packs excluded or inconsistent:**
- MaxAmps MA-14000-12s4p Li-ion [DS of pack, PDF modified 2025-07-16]: 2302 g, 604.8 Wh, "ENERGY DENSITY @ Nominal Voltage - 262Wh/kg", 40 A continuous, 100 A peak. The cell model is not stated, so no ratio can be computed. 262 Wh/kg at pack level is at or above the cell-level figure of the 3.5 Ah 18650 cells I read (calc: 35E 12.6 Wh / 48.3 g = 261; GA 12.6 / 47.4 = 266). Treat it as suspect or near-zero overhead (S19).
- Lumenier NAV 20000 mAh 6S: 1740 g, 444.0 Wh, "±78g (Per Cell)", cell model not named; 35 A at 80 °C cut-off (20 A without temperature cut), 90 A burst. 24 cells × 78 g = 1872 g, which exceeds the pack mass. The data are internally inconsistent, so the pack is excluded (S20).
- Upgrade Energy RED V4 6S2P (0.860 kg, 216 Wh, stated 251 Wh/kg, 43 A constant) and GOLD V1 6S2P (1.278 kg, 483 Wh, stated 378 Wh/kg): built on Amprius SA124 and SA03 cells. These are not 18650 or 21700 cells and I did not read their datasheets (S21).
- Auline V45 6S2P 594 g and S70 6S1P 428.7 g: Oscar Liang's review (1 Aug 2025) says "Auline hasn't disclosed the exact cell model", so no ratio is possible (S24).
- Dan-Tech M65A 12S6P: 5.54 kg, 1,685 Wh, stated 322 Wh/kg. Pre-production ("Full-Scale Production Expected Q1 2027"); not used.
- Not found or not opened: Titan Power, Foxtech Li-ion (only semi-solid-state packs found), Tattu Li-ion (only LiPo found), Ampow, CNHL Li-ion, iFlight Fullsend (page returned no product data), More Volts (no masses on the page), Pro-Range / robu (403/503), UAVGarage 6S2P (page not found), Vapcell / NKON-built packs.

**Note on stated pack Wh/kg:** Dan-Tech's datasheets print "Energy Density 260 Wh/kg" (50S) and "265 Wh/kg" (P50B) for packs whose own Wh and kg give 216-236 Wh/kg (calc). The printed numbers are cell-level figures. Derive pack Wh/kg from Wh ÷ kg, never from a maker's density line.

#### Verdict on Q1

- **The implied 24 % overhead is pessimistic.** Real overhead is 0-17 % of cell mass (median about 7 %), or about 17 % with a smart BMS.
- **The 200 Wh/kg pack-level figure is about right for P42A or VTC6-class packs** (202-216 Wh/kg) **and pessimistic by about 15 % for large 50S or P50B packs** (231-236 Wh/kg).
- The errors partly cancel. The cell-level 260 Wh/kg is optimistic for most power cells (calc: P42A 15.12 Wh / 70 g = 216 at max mass, 227 at measured mass; P50B 18.0 / 71 = 254; 50S 18.0 / 72 = 250). It is roughly right for the best energy cells (50E 18.0 / 69.5 = 259; LG M50 18.0 / 69.2 = 260).

**Recommendation:** compute pack mass as Σ(cell datasheet max mass) × k, with k = 1.15 for 6 cells or fewer, 1.10 for 7-35 cells and 1.07 for 36 cells or more. Add 0.10 × cell mass for a smart BMS or hard case. Keep cell energy and cell mass per cell model rather than using a generic 260 Wh/kg.

---

### 2. Usable capacity and energy under load

#### Maker data [DS]

- **Samsung 50E** (spec V1.0, 2019-11-05), capacity to 2.5 V at 23 °C, relative to 4,900 mAh: 0.2C 100 %, 1C 97 %, 2C 95 %. Rated (1C) capacity is at least 4,753 mAh, which is 97 % of 4,900. The 2C test current, 9,800 mA, is also the maximum continuous current (S5).
- **Samsung 50S** (Samsung SDI "Introduction of INR21700-50S", 2021), CC discharge to 2.5 V, single cell (S3):

| Current | 5 A (1C) | 10 A (2C) | 15 A (3C) | 20 A (4C) | 25 A (5C) | 30 A (6C) |
|---|---|---|---|---|---|---|
| Capacity (Ah) | 4.945 | 4.975 | 4.956 | 4.921 | 4.865 | 4.787 |
| Energy (Wh) | 17.58 | 17.22 | 16.81 | 16.39 | 15.93 | 15.41 |
| Fraction of 18.0 Wh (5.0 Ah × 3.6 V) (calc) | 0.977 | 0.957 | 0.934 | 0.911 | 0.885 | 0.856 |
| Cell temperature at end (°C) | 32.8 | 42.9 | 53.7 | 65.9 | 79.3 | 91.2 |

- **Molicel P45B** (cell spec Ver 0.2), minimum capacity to 2.5 V at 23 °C: 0.9 A ≥4.35 Ah; 4.5 A ≥4.20 Ah; 10 A ≥4.15 Ah; 20 A ≥4.10 Ah, against 4.5 Ah typical (S4).
- **Molicel P42A and P50B** datasheet curves (to 2.5 V). Chart read, approx.: every P42A curve from 0.84 A to 30 A ends at about 4,000-4,200 mAh. The P50B curves from 0.2C to 30 A end at about 4,700-4,900 mAh. **The P50B 50 A and 60 A curves stop at about 2,500 and 2,100 mAh**, which is consistent with the "Discharge Current (80°C cut-off) Continuous 60 A" note: the cell hits its temperature cut-off before it is empty (S1, S2).

#### Independent tests [TEST] (lygte-info.dk)

Measured energy to the 2.8 V end of the charts, single fresh cell, room temperature. Fraction = measured Wh ÷ (rated Ah × 3.6 V) (calc).

| Cell (test date) | Rated Wh (calc) | 0.5C | 1C | 2C | 3C | 5C |
|---|---|---|---|---|---|---|
| Samsung 50E (12-2018) | 18.0 | 0.952 | 0.919 | ≈0.867 (10 A, chart read) | ≈0.78 (15 A, above the 9.8 A rating, chart read) | n/a |
| Samsung 50G (8-2020) | 18.0 | 0.950 | 0.928 | — | — | — |
| LG M50 (12-2018), proxy for M50LT | 18.0 | 0.966 | 0.936 | — | — | — |
| Samsung 35E (1-2016) | 12.6 | 0.946 | 0.910 | ≈0.865 (7 A, chart read) | ≈0.82 (10 A ≈ 2.9C, above the 8 A rating, chart read) | — |
| Panasonic/Sanyo NCR18650GA (1-2016) | 12.6 | 0.922 | 0.895 | 0.876 (5 A ≈ 1.4C) | — | — |
| Molicel P42A (1-2019) | 15.12 | 0.960 | 0.944 | ≈0.926 (10 A ≈ 2.4C) | ≈0.893 (15 A ≈ 3.6C) | ≈0.866 (20 A ≈ 4.8C) |
| Samsung 40T (8-2018) | 14.4 | 0.969 | 0.950 | ≈0.94 (10 A) | ≈0.90 (15 A ≈ 3.75C) | ≈0.87 (20 A) |
| Sony VTC6 (7-2016) | 10.8 | 1.00 | 0.981 | 0.964 (5 A ≈ 1.7C) | — | — |

Raw lygte tables, energy in Wh at 0.2 / 0.5 / 1 / 2 / 3 / 5 A:
- 50E: 17.933 / 17.791 / 17.597 / 17.263 / 17.000 / 16.550
- 50G: 17.774 / 17.634 / 17.476 / 17.191 / 16.994 / 16.702
- M50: 18.074 / 17.972 / 17.863 / 17.522 / 17.265 / 16.851
- 35E: 12.505 / 12.365 / 12.167 / 11.838 / 11.565 / 11.158
- GA: 12.275 / 12.099 / 11.850 / 11.546 / 11.358 / 11.043
- P42A: 14.899 / 14.805 / 14.699 / 14.523 / 14.386 / 14.196
- 40T: 14.285 / 14.187 / 14.073 / 13.948 / 13.773 / 13.586
- VTC6: 11.087 / 11.005 / 10.895 / 10.737 / 10.595 / 10.409

#### Effect of a 3.0-3.3 V cut-off (chart read, approx., lygte energy charts)

- **50E at 5 A (1C):** about 16.1 Wh to 3.0 V (0.89), about 15.0 Wh to 3.2 V (0.83), about 13.7 Wh to 3.3 V (0.76). An energy cell under load sits near 3.3 V for much of the second half of the discharge. A 3.3 V **loaded** cut-off therefore forfeits a large share of its energy.
- **P42A at 5 A (≈1.2C):** about 14.0 Wh to 3.0 V (0.93) and about 13.5 Wh to 3.3 V (0.89). At 10 A (≈2.4C): about 13.6 Wh to 3.0 V (0.90) and about 12.3 Wh to 3.3 V (0.81).

#### Verdict on Q2

Using rated Wh at nominal voltage is optimistic:
- **At 1C**, by about 5-10 % for energy cells (delivered 0.90-0.94 to 2.8 V) and 2-6 % for power cells (0.94-0.98).
- **At 3C**, by about 7-11 % for power cells (0.89-0.93). Energy cells are outside their ratings at 3C, and delivered energy falls to about 0.78-0.82.
- With a 3.0 V cut-off, take off a further 1-3 points. With a 3.3 V loaded cut-off, take off a further 4-15 points.

**Recommendation:** usable energy = rated Wh × f(C-rate, cell class) × f(cut-off).

| Cell class | 0.5C | 1C | 2C | 3C | 5C |
|---|---|---|---|---|---|
| Energy cells | 0.95 | 0.92 | 0.87 | not allowed | not allowed |
| Power cells | 0.96 | 0.95 | 0.93 | 0.91 | 0.87 |

These factors are to 2.5-2.8 V on fresh cells. Multiply by about 0.97 for a 3.0 V loaded cut-off. Cold derating (section 4) is applied on top.

---

### 3. Continuous-current ceiling

#### Maker ratings [DS]

| Cell | Maximum continuous discharge as stated | In C (calc) |
|---|---|---|
| Samsung 50E | 9,800 mA continuous; 14,700 mA "not for continuous" | 2C |
| LG M50 | 7.275 A (lygte's "Rated A") | ≈1.5C |
| Samsung 35E | 8 A (lygte's "Rated A") | ≈2.3C |
| Panasonic/Sanyo NCR18650GA | 10 A (lygte's "Rated A") | ≈2.9C |
| Samsung 50S | "Max discharge capability (without T-Cut): 25A"; 45 A with an 80 °C T-cut | 5C / 9C |
| Molicel P42A | 45 A | ≈10.7C |
| Molicel P45B | 45 A, "Cycle life is reduced at high rates"; cell surface limit while discharging −40 to 80 °C | 10C |
| Molicel P50B | "Discharge Current (80°C cut-off) Continuous 60 A" | 12C |
| Samsung 40T | 35 A (lygte's "Rated A") | ≈8.75C |
| Sony/Murata VTC6 | 30 A (NKON listing); lygte's "Rated A" is also 30 | 10C |

Sources: S1-S5, S10, S23.

#### What limits a pack

- **Temperature.** The Samsung 50E spec says "Discharge OTP … should not be over 70°C of Cell surface temperature", and its pack guideline recommends more than 1 mm spacing between cells (S5).
- **Single-cell heating, 50S, Samsung's own data.** End-of-discharge temperature is 53.7 °C at 3C, 65.9 °C at 4C and 79.3 °C at 5C. The 45 A rating exists only with an 80 °C cut-off. Cycle life is 60 % after 250 cycles at 25 A and after 100 cycles at 45 A with the 80 °C cut-off (S3).
- **P50B.** The 50 A and 60 A curves end early at the 80 °C cut-off (S2).
- **Test observations [TEST].** Lygte's 35E review recommends staying at or below 10 A, as reported in search snippets; I did not read that text page itself. Lygte's own text on the 50E says the cells "do not like high current".
- **Packs without airflow.** Cells inside a shrink-wrapped block lose heat more slowly than the single cells in these tests. I found no primary paper that I could open quantifying this for drone packs. A Nature Comms Eng paper (s44172-023-00153-5), reported in a search summary as showing a 12.5 °C higher peak rise in a parallel string, returned HTTP 503, so that figure is unverified. The Buidin & Mariasiu (Batteries 2022, 8, 291) experiment covers single cells only: an NCA 18650 "can easily exceed 70 °C" at 3C.
- **Pack makers' own derating.** Dan-Tech rates its 50S and P50B packs at 5 A per cell continuous (1C on a 5 Ah cell is 5 A, so this is 1C per cell, i.e. 25 A on a 6S1P pack), with higher "max continuous" figures only with an 80 °C cut-off (S15-S18). Lumenier's NAV pack quotes 20 A without temperature cut against 35 A at 80 °C (S20).
- **Nickel strip and welds.** Only vendor and forum figures were found, roughly 8-15 A for an 8 mm × 0.15 mm pure-nickel strip. These are unverified and not from a standard. A 5 Ah cell at 4C carries 20 A, which exceeds a single strip by those figures.
- **Voltage sag.** See the lygte charts in section 2. The P42A plateau at 20 A is about 0.4 V below its 1 A plateau (chart read, approx.).

#### Verdict on Q3

A single 3C ceiling is **optimistic for energy cells**: their makers allow 1.5-2C (50E, M50) and at most about 2.9C (GA). It is **pessimistic for power cells**, whose makers allow 5-12C. For a full-duration discharge in a pack without airflow, the Samsung 50S data put the single-cell end temperature at 54 °C at 3C and 66 °C at 4C. With the extra heat retained by a pack, 4C is close to the 70 °C OTP limit that Samsung's pack guideline sets.

**Recommendation:** ceiling = min(maker continuous rating without temperature cut, class cap).
- **Energy cells:** 2C (1.5C for M50-type cells).
- **Power cells:** 4C continuous. Up to 5C only with airflow, or for short climb or VTOL transition segments.
- **LiPo:** the program's 25C is not examined here.

---

### 4. Reserve and cold

#### Autopilot documentation

- **ArduPilot Copter "Battery Failsafe":** BATT_LOW_MAH "20% of the battery's full capacity is a good choice (i.e. "1000" for a 5000mAh battery)". BATT_LOW_VOLT default 10.5 V. Recommended actions: BATT_FS_LOW_ACT = 2 (RTL) and BATT_FS_CRT_ACT = 1 (Land) (S6).
- **ArduPilot Discourse, Mission Planner "Initial parameters" formulas** [FORUM, 2022-10-18]: Li-ion critical 2.8 V per cell. BATT_CRT_VOLT = (critical + 0.2) × cells, which is 3.0 V per cell for Li-ion. BATT_LOW_VOLT = (critical + 0.3) × cells, which is 3.1 V per cell. LiPo critical is 3.3 V (S9).
- **PX4 parameter reference:** BAT_LOW_THR default 0.15; BAT_CRIT_THR 0.07 ("commonly will trigger Return"); BAT_EMERGEN_THR 0.05 ("commonly will trigger landing"). BAT1_V_EMPTY default 3.6 V, with the note "A typical lithium battery can only be discharged under high load down to 10% before it drops off to a voltage level damaging the cells" (S8).
- **PX4 battery guide, per-cell Li-ion:** conservative no-load 3.0 V; "real" minimum under load 2.7 V; damage under load 2.5 V. The LiPo equivalents are 3.7, 3.5 and 3.0 V (S7).
- **DJI:** Matrice 30 and TB65 guidance, from search snippets only, is to land immediately at the low-battery warning. I could not confirm DJI's percentage thresholds.
- **Battery maker:** Dan-Tech rates cycle life at "1,000 cycles (at 80% Depth of Discharge, 25°C)" (S15, S16).

#### Is there a Li-ion-specific basis for 20 %?

I found **none**. The 20 % in the ArduPilot docs is chemistry-neutral. PX4 defaults put the landing trigger at 5-7 %. The physical argument comes from the cell curves:
- Li-ion has a long sloping tail. Below about 3.3 V loaded, an energy cell at 1C still holds about 15 % of its energy (50E, section 2), so a voltage-based landing trigger is much less reliable than on LiPo.
- The cut-off values from cell makers and the 80 % DoD cycle-life rating both support a capacity-counted reserve.

#### Cold [DS]

- **Samsung 50E**, 1C to 2.5 V, charged at 23 °C: −10 °C gives 70 %, 23 °C 97 %, 40 °C 97 % (relative to 4,900 mAh) (S5).
- **Molicel P45B** at 4.5 A (1C) to 2.5 V, minimum: 0 °C ≥3.85 Ah; −20 °C ≥3.60 Ah; 23 °C ≥4.20 Ah (calc: 92 % and 86 % of the 23 °C minimum) (S4).
- **Samsung 50S** at −20 °C: 20 A gives 4,832 mAh, 30 A 4,750 mAh and 40 A 4,555 mAh to 2.5 V. Self-heating at high current keeps capacity near the room-temperature value, but the "1st hump voltage" is 2.94 / 2.62 / 2.28 V, i.e. a deep sag at the start (S3).
- **Molicel P42A** curve at 4.2 A (chart read, approx.): 0 °C ends at about 4,000 mAh and −20 °C at about 3,800-3,900 mAh against about 4,200 at 23 °C. The voltage plateau at 0 °C is visibly about 0.15-0.2 V lower, so energy falls more than capacity (S1).
- **Molicel P50B** curves (chart read, approx.): 0 °C ends at about 4,650 mAh against about 4,950 at 23 °C. The coldest plotted curve ends near 4,100 mAh but I could not match its legend colour with certainty (S2).

#### Verdict on Q4

**20 % is about right** as the landing reserve; ArduPilot documents it. But it must be taken off **delivered** energy, after the rate and cold factors, not off rated energy.

**Recommendation:**
- Usable energy = rated Wh × f_rate × f_cutoff × f_temp × 0.80.
- f_temp: 1.0 at 20 °C or warmer; about 0.90 at 0 °C (P45B ≈0.92 capacity, less in energy); about 0.70 at −10 °C for energy cells at 1C (50E datasheet); about 0.85 at −20 °C for power cells at 1C (P45B).
- Land on capacity counting, with a loaded-voltage backstop of 3.0-3.1 V per cell (ArduPilot community formula; PX4 table).

---

### Could not verify / not opened

- **Battery Mooch:** none of his test pages were found or opened.
- **Thunderheart Reviews:** the 50E capacity test was seen in a search snippet only and not opened.
- **lygte-info:** has no tests of P45B, P50B, 50S or M50LT; M50 is used as the proxy for M50LT.
- **LG M50LT** datasheet: not read.
- **Murata VTC6** datasheet: not read; mass taken from the NKON listing and lygte's measurement.
- **Samsung 50S cell mass:** from a retailer (NKON) only.
- **Panasonic NCR18650GA:** cold curves not read.
- **Pack thermal behaviour without airflow:** Springer s42452-025-07604-y and Nature s44172-023-00153-5 returned 503. No drone-pack measurement was found.
- **Nickel-strip ampacity:** only vendor and forum figures; not verified.
- **DJI** reserve percentages: not confirmed.
- **Pages blocked or rate-limited:** GetFPV pages other than the GEPRC 6S2P listing, robu.in, rcdrone.top, RaceDayQuads, Springer and Nature.
- **Pack listings never state** whether the stated mass includes leads and connector. Dan-Tech's "no connector" wording appears on its current ratings, not explicitly on its masses.
- **Missing pack data:** no 4S2P or 12S8P pack with a stated mass was found. No Tattu, Foxtech, Titan Power, Ampow or CNHL Li-ion pack with a named cell and a stated mass was found.

---

### Sources

- S1 Molicel, Product Data Sheet INR-21700-P42A (copy, file "V4-80092"). https://www.rcscomponents.kiev.ua/datasheets/INR21700P42A-V4-80092.pdf
- S2 Molicel, Product Data Sheet INR-21700-P50B, Version 1.1. https://www.fsaeonline.com/content/Molicel-TDS--INR-21700-P50B-80122.pdf
- S3 Samsung SDI, "Introduction of INR21700-50S" (2021). https://salespot.com.ua/content/files/introduction-of-inr21700-50s_2021_v220210104-66391931.pdf
- S4 E-One Moli, Cell Specifications INR-21700-P45B, Doc INR21700P45B-01 Ver 0.2. https://www.kronium.cz/uploads/p45b-datasheet.pdf
- S5 Samsung SDI, Specification of Product INR21700-50E, V1.0, application date 2019-11-05. https://shop.aceongroup.com/cdn/shop/files/RLII-CSI-1618_Samsung_50E_DATASHEET.pdf
- S6 ArduPilot Copter docs, Battery Failsafe. https://ardupilot.org/copter/docs/failsafe-battery.html
- S7 PX4 docs, Battery and Power Module Setup. https://docs.px4.io/main/en/config/battery.html
- S8 PX4 Parameter Reference (BAT_LOW_THR, BAT_CRIT_THR, BAT_EMERGEN_THR, BAT1_V_EMPTY). https://docs.px4.io/main/en/advanced_config/parameter_reference.html
- S9 ArduPilot Discourse [FORUM], "Parameters related to battery chemistry", post by xfacta, 2022-10-18. https://discuss.ardupilot.org/t/parameters-related-to-battery-chemistry/92108
- S10 lygte-info.dk [TEST] review pages and their summary tables and energy charts:
  - Samsung INR21700-50E (Cyan)
  - Molicel INR21700-P42A (Gray)
  - Samsung INR21700-40T (Cyan)
  - Samsung INR21700-50G (Green)
  - Samsung INR18650-35E (Pink)
  - Sanyo NCR18650GA (Red)
  - LG 21700 M50 (Grey)
  - Sony US18650VTC6 (Green)

  e.g. https://lygte-info.dk/review/batteries2012/Molicel%20INR21700-P42A%204200mAh%20(Gray)%20UK.html
- S11 ProgressiveRC, Upgrade Energy Dark Lithium 6S 4100mAh. https://www.progressiverc.com/collections/6s-batteries/products/upgrade-energy-dark-lithium-6s-4100mah-li-ion-battery
- S12 fpv24, GEPRC VTC6 6S1P 3000mAh. https://fpv24.com/en/geprc/geprc-liion-3000mah-4s-battery-xt60
- S13 GetFPV, GEPRC VTC6 18650 6S2P 6000mAh. https://www.getfpv.com/geprc-vtc6-18650-6s2p-6000mah-22-2v-li-ion-battery.html
- S14 WREKD / Nexus Battery Systems P42A packs:
  - https://wrekd.com/products/4s1p-14-4v-molicel-p42a-4200mah-li-ion-battery-pack
  - https://tuah.wrekd.com/products/11s2p-39-6v-molicel-p42a-8400mah-li-ion-battery-pack
  - https://es.wrekd.com/products/6s4p-21-6v-molicel-p42a-16800mah-li-ion-battery-pack
  - https://wrekd.com/products/6s7p-21-6v-molicel-p42a-29400mah-li-ion-battery-pack
  - https://ca.wrekd.com/products/6s10p-21-6v-molicel-p42a-42000mah-li-ion-battery-pack
- S15 Dan-Tech Energy, Drone Series datasheet, 6S series. https://shop.danenergy.com/cdn/shop/files/drone-series-a.pdf
- S16 Dan-Tech Energy, Drone Series datasheet, 12S series. https://shop.danenergy.com/cdn/shop/files/drone-series-b.pdf
- S17 Dan-Tech, TN12S6P-P50B product page. https://danenergy.com/catalog/lithium-ion-battery-packs/li-ion-drone-battery-30000mah-43-2v-150a-12s6p-p50b
- S18 Dan-Tech, TN14S8P-50S product page. https://www.danenergy.com/catalog/lithium-ion-battery-packs/li-ion-drone-battery-40000mah-50-4v-200a-14s8p-50s
- S19 MaxAmps, MA-14000-12s4p Li-ion data sheet (PDF modified 2025-07-16). https://cdn.shopify.com/s/files/1/0609/0811/0079/files/MaxAmps_14000_12S4P_Li-ion_Data_sheet.pdf
- S20 Lumenier, NAV 20000mAh 6S 21700. https://www.lumenier.com/products/lumenier-nav-20000mah-6s-21700-lithium-ion-battery-xt60
- S21 Unmanned Systems Technology, Upgrade Energy RED V4 6S2P 10Ah (published 2026-06-03) and GOLD V1 6S2P:
  - https://www.unmannedsystemstechnology.com/company/upgrade-energy/red-v4-6s2p-10ah-xt60/
  - https://www.unmannedsystemstechnology.com/company/upgrade-energy/gold-v1-6s2p-23-68ah-xt60-amprius-sa03/
- S22 NKON, Samsung INR21700-50S listing. https://www.nkon.nl/en/rechargeable/samsung-inr21700-50s-5000mah-35a.html
- S23 NKON, Murata US18650VTC6 listing. https://www.nkon.nl/en/sony-konion-us18650vtc6-3120mah-30a-met-button-top.html
- S24 Oscar Liang [TEST/review], Auline V45 and S70, 2025-08-01. https://oscarliang.com/auline-v45-6s-3000mah-s70-4500mah-li-ion-battery/
- S25 Buidin & Mariasiu, "Parametric Evaluation of Thermal Behavior for Different Li-Ion Battery Chemistries", Batteries 2022, 8(12), 291. https://www.mdpi.com/2313-0105/8/12/291

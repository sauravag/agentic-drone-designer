# Small-hybrid parts research (Task 9, later queue item C step 1)

All pages read 2026-12-10 (WebFetch / Exa page fetch; no figure comes from a search snippet alone). Rule applied: every
figure needs a read vendor page; a part with any required field unsourced is rejected.

## Step 2: the gap reproduced on this commit (be15735)

`size_aircraft(G1_ELECTRIC_FW.model_copy(update={"endurance_hours": 4.0, "propulsion_type": "auto"}))` raises:

```
NeitherPowertrainMatchError: Neither powertrain closes the mission: no propulsion set meets every matching rule;
limiting constraints - cruise propulsor (propellers up to 0.322 m diameter): motor voltage rating below the charged
pack (84 of 99 candidates); current at Climb (15 of 99 candidates)
```

## (a) Gensets <= 1 kW with a regulated 4S/5S output (14.8-18.5 V nominal): NONE FOUND

| Candidate | Vendor / URL | What the page states | Verdict |
|---|---|---|---|
| UAVHE RW1-500APU | https://uavhe.eu/products/rw1-500apu/ | "80 kW continuous electrical output (DC)", "Configurable Output Voltage 48 / 96 / 144 / 192 VDC", 36 kg | Rejected: 80 kW, 48 V+ |
| OS Engines GT33REU range extender | https://www.os-engines.co.jp/OS_professional/engines/gt33reu/index_e.html | "Generator body 2,200g", controller 440 g; output voltage, power, dimensions, fuel consumption not stated | Rejected: voltage and power unsourced |
| Loweheiser HYBGEN 32 | https://www.loweheiser.com/hybrid-drone-generators/ | "2400 W", "3,7 kg"; output voltage "Confirm for selected configuration" | Rejected: 2.4 kW, voltage unstated |
| Foxtech Halo-6000 | https://store.foxtech.com/halo-6000-efi-generator-for-hybrid-drone/ | 6 kW, 58 V, 9.8 kg, 700 g/kWh, $9,500 | Rejected: 6 kW, 58 V |
| Currawong CE1000 | https://www.currawongeng.com/power-supply/ | Regulated supply (not a generator): 250 W, 290 g, payload 12-21 VDC | Rejected: a DC-DC supply that needs a source; no engine/genset |
| Currawong Cortex hybrid engine/CHPS | same page | no output voltage, power or mass stated | Rejected: unsourced |
| Hackaday "Hybrid generator for drones" | https://hackaday.io/project/166306-hybrid-generator-for-drones | 500 W is "soon" a prototype; no voltage or mass for it; not for sale | Rejected: DIY, unsourced, unavailable |
| Search hits not opened as a page (Gimbaluav FLY2400, Lowental GH-02, GE-30, F6000 agri unit) | listed by search only | not read; no figure taken from the listing | Rejected: out of class per search listing; not read |

No real genset at or below 1 kW with a 14.8-18.5 V output was found; every commercial unit read is 24 V+ or 48 V+ and at least 2 kW.

## (b) 1806-2814-class motors rated for 6S

### Proposed (one source, with a caveat)

QX-MOTOR QAA2814. Page: https://www.qx-motor.com/products/qx-motor-qaa2814-2814-3536-600kv-700kv-900kv-1000kv-1100kv-1250kv-brushless-motor-cw-ccw-for-rc-3d-fixed-wing-aircraft-airplane
(read 2026-12-10, via Exa page fetch; vendor is the maker's own store, price 29.9 USD).

Page text (verbatim): "model QAA2814 KV(rpm) 430KV/600KV/700K/900KV/1000KV/1000KV/1250KV Configuration 12N14P Shaft Diameter
28mm Stator length 14mm Motor Dimension(Diaxl) 35*36 weight(g) 92 No.f cells 3-6s (W)max continuous power/10S 700W
(A)max continuous current/10S 50A". Tables give 22.2 V (6S) test rows for the 430KV (APC12*38, up to 12.0 A / 266 W) and
600KV (APC11*47, up to 19.5 A / 433 W) and 14.8 V rows for the 700KV (EMP12*6, up to 22.7 A / 336 W).

| Field | Value | Source text |
|---|---|---|
| name | QX-MOTOR QAA2814 (430 / 600 / 700 KV variants) | page title |
| mass_kg | 0.092 | "weight(g) 92" (one value for the model) |
| kv | 430, 600, 700 (page also lists 900, 1000, 1100, 1250) | "KV(rpm)" list |
| voltage rating (cells) | 3-6S, so 25.2 V charged | "No.f cells 3-6s" |
| continuous_power_w | not used (ruling L-9): the "/10S" 700 W | "(W)max continuous power/10S 700W" |
| max current | not used (ruling L-9): the "/10S" 50 A | "(A)max continuous current/10S 50A" |
| max_power_w | not stated separately (only the continuous figure) | n/a |
| stator | 12N14P, stator length 14 mm (stator diameter is written "Shaft Diameter 28mm", evidently 28 mm, so 2814) | page text |
| dimensions | diameter 35 mm, length 36 mm -> 0.035 x 0.036 m | "Motor Dimension(Diaxl) 35*36" |

Caveats Task 10 must weigh:
1. "/10S" in the power and current labels is unexplained. It most likely means a 10-second rating, which makes 700 W a
   short-duration figure, not a true continuous one. Do not treat it as 24/7 continuous.
2. The 6S rating is only the vendor's "3-6s" cell line; the 700KV test rows are at 4S, the 6S rows belong to 430/600KV.
3. Page has no `max_power_w` apart from the 700 W figure; the catalogue's separate max and continuous columns cannot both
   be filled from this page without choosing one.

### Rejected

| Candidate | URL (read 2026-12-10) | Why rejected |
|---|---|---|
| T-Motor 2814 KV900 "Unmarked" | https://uav-en.tmotor.com/2026/fpv-motor_0126/1336.html | Rated 4-8S, 83.7 g, peak 41.59 A, "881W" max power, phi32.9*40.55. No continuous power or current stated (only peak and the 100 % throttle test row), so continuous_power_w is unsourced. Closest real fit; a candidate if Task 10 accepts max power only (a decision, not a sourced fact). |
| SunnySky V2814 700KV | https://sunnyskyusa.com/products/sunnysky-v2814-motors | Weight 120 g, 35 mm outside diameter, 34 mm body, stator 28x14: but no cell rating, no power or current; out of stock. |
| SunnySky X2814 / T-Motor AT2814 / AT2312 / AT2317 / AXi 2814 / Pulso X 2814 | search results only | Out of class per search listing (not 6S); not read, no figure taken. |
| EMAX E3 2207 / 2807, EMAX ECO II 2807, Hobbywing XRotor 2207.5SL / 2807 | already in `src/schemas/fpv_catalog/motors.py` with sourced notes (research doc 2026-12-03-fpv-propulsion.md) | Genuinely 6S-rated with sourced max power, but the makers give peak figures, no continuous rating, so cruise `continuous_power_w` is unsourced. Task 10 can reuse them as sourced FPV rows if the hybrid matcher may read the FPV catalogue. |

## Verdict

- Gensets: none found: the genset side of the gap stays.
- Motors: rows for Task 10: 3 (QX-MOTOR QAA2814 at 430, 600, 700 KV), conditional on accepting the "/10S" caveat above.
- The gap can close through the motor route only (6S-rated motor), not the genset route. The secondary 700 W/kg genset specific-power issue is untouched by this research.

## Task 10 outcome (controller ruling L-9)

Catalogued (catalogue 20, `seed_data.SOURCED_CRUISE_MOTORS`): QX-MOTOR QAA2814-430KV and QX-MOTOR QAA2814-600KV only.
The 700KV is left out (its test rows are 4S only: no 6S data).

| Row | kv | mass_kg | voltage_v (6S charged) | continuous = max power | max current | dimensions |
|---|---|---|---|---|---|---|
| QX-MOTOR QAA2814-430KV | 430 | 0.092 | 25.2 | 266 W | 12.0 A | 0.035 x 0.036 m |
| QX-MOTOR QAA2814-600KV | 600 | 0.092 | 25.2 | 433 W | 19.5 A | 0.035 x 0.036 m |

Basis of the power and current: vendor 6S test point; no continuous rating published. Each is the page's highest
22.2 V test row (430KV on APC12*38, 600KV on APC11*47), a demonstrated operating point. The "/10S" 700 W / 50 A figure
is not used as a continuous rating. The page gives no separate 6S max power, so max_power_w is the same test point.
The `cruise_motors` schema has no notes column, so this basis is recorded here and in the seed comment. The
equivalent-circuit constants (rm, i0) are not on the page; they follow the catalogue's existing estimate rule
(`catalog_variants.motor_constants`: 7 % copper loss and 3 % iron loss at the test point). No genset rows (none found).

Result: `size_aircraft(G1_ELECTRIC_FW` at 4 h, propulsion "auto") now closes as series hybrid on the QAA2814-430KV
(6S LiPo 1.3Ah 50C buffer, 10x10 in prop, ESC 20A 6S), MTOW 2.936 kg, genset booked at 700 W/kg (0.132 kg for
80.3 W). Task 11 replaces that genset booking.

Outcome after Task 11 (genset booked from the catalogue's genset rows, ruling L-11 local slope for hotel load): g1 at
4 h, auto, still closes as series hybrid, MTOW 5.207 kg, on the QAA2814-600KV (ESC 30A 6S, 10x8 in prop), but only on
the ESTIMATED "2-stroke genset 0.35 kW" catalogue row (1.6 kg, matched as its 6S regulated variant for a 114.5 W
generator). No real genset of 1 kW or less was found (section (a)), so the closure rests on an estimated genset
row with no real counterpart; the motor side is sourced.

## (c) Real gensets of 3 kW or less (later-queue Task 13c)

All pages read 2026-12-10 (WebFetch, Exa page fetch, or the vendor PDF rendered page by page; no figure comes from a
search snippet alone). The `ice_generators` schema needs, per row: mass, continuous power, BSFC (kg/kWh), fuel type,
length, width, height and, for bus matching, the regulated output voltage. A part becomes a row only when the vendor
states every one of them. A part with a sourced mass AND continuous power but another field missing is a mass anchor:
the sizing mass curve reads it, the matcher never does.

### Rows (catalogue 21, `seed_data.SOURCED_ICE_GENERATORS`)

| Row | Source (read 2026-12-10) | Continuous power | Mass | Output voltage | BSFC | Fuel | L x W x H |
|---|---|---|---|---|---|---|---|
| LaunchPoint HPS015 28V / 50V | https://launchpointeps.com/wp-content/uploads/2023/08/LP_DataSheetHPS015D081723.pdf (rev.A02) | "Continuous Power (8,500 RPM, sea level, 25 °C ambient) ... 1,250" W | "Complete System Weight 3.26" kg | "Nominal Bus Voltage Options ... 28 V or 50 V" (one row per option) | "Fuel Consumption EFI Estimated (1.25 kW, 8,500 RPM) 600" g/kWh: the vendor's own estimate | 2-stroke, "Premix" 40:1 (gasoline) | 233.8 x 168.3 x 240.3 mm, read off the datasheet drawing (top, front, side view); the 131.5 x 33.9 mm controller box is separate and its mass is inside the 3.26 kg |
| Foxtech NOVA-2000 | Manual V1.1 https://f.foxtech.com/fpv/2106051/nova-2000-manual-1211.pdf; same table in V2.1 https://www.foxtechfpv.com/product/generator/NOVA-Manual-180208.pdf | "1.8kW Continuous/ 2.0kW Max. Power" | "4.0kg(8.8lb) w/o Accessories/ 5.2kg(11.5lb) Total": 4.0 kg booked (the fuel system is booked as `FUEL_SYSTEM_FRACTION` and the buffer pack is sized, so neither belongs in the genset) | "12 S (49V)" | "560 g/kw·h (hovering 1.5 L/h)" | "Automotive #95 or above + 2T oil" (25:1) | "260 x 312 x 325 mm" |
| Gimbaluav FD-2000W | https://www.gimbaluav.com/product/fd-2000w-hybrid-uav-gasoline-drone-generator/ (EUR 5,380) | "1.8kw(continuous), 2kw(max)" | "Generator weight: 4.5kg" (the 4.5 L tank is a separate item) | "Voltage: 48V" | "620g/kw.h" | "25:1(gasoline:oil)" | "283x272x264mm" |

### Mass anchors (`seed_data.GENSET_MASS_ANCHORS`: in the mass curve, never matched)

| Anchor | Source (read 2026-12-10) | Power, mass | Missing field |
|---|---|---|---|
| Loweheiser HYBGEN 32 | https://www.loweheiser.com/hybrid-drone-generators/ | "Max. electric output (continuous) 2400 W", "Weight 3,7 kg" | Output voltage "Confirm for selected configuration" (the "Supply voltage 12 S" line is not stated as the output); fuel only "1 – 3 l /hr"; no dimensions in text |
| Foxtech NOVA-2400 | Manual V3.0 https://www.foxtechfpv.com/product/nova-2400-manual-start/NOVA-2400-manual-200120.pdf | "2.4kW(3.3hp) Continuous", "4.2kg(9.3lbs) w/o Accessories" | Fuel only "2.5L/h at 2400W output": a g/kWh figure would need an assumed fuel density, so BSFC is not sourced |

### Rejected

| Candidate | URL | Why |
|---|---|---|
| Sky Power SP-55 FI TS generator application | https://skypower-international.com/product/sp-55-fi-ts-generator-application/ ; https://skypower.online/sp-55-fi-ts-2044/ | "maximum electrical power output of 2 kW at 48 VDC": a maximum, no continuous rating; no generator mass stated (the 2.76 kg on the SP-55 FI TS ROS page is the bare engine "without subcomponents", another product) |
| Gimbaluav / Nuobashi FLY2400 | https://nuobashi.en.made-in-china.com/product/tfDYQUKyvLWl/... | Seller is a "Trading Company", not the maker; the page read lists no generator specifications; the 4.2 / 4.5 kg figures were search-listing text only |
| Pegasus Aeronautics 2,000 W unit | https://www.aeroexpo.online/prod/pegasus-aeronautics/product-185767-35094.html | HTTP 403: not read |
| Foxtech store listings (NOVA-2000, NOVA-2400, Halo-2000) | store.foxtech.com/... | HTTP 404 on every fetch; the vendor manuals above were used instead |
| Hirth UAV generators | https://hirthengines.com/high-performance-uav-generators/ | "up to 1 kW" in general; no model, mass, voltage or BSFC |
| Lowental GH-02 / LH-01 | unmannedsystemstechnology.com directory pages | Parallel hybrids (the engine drives the propeller), not series gensets; lowental.com does not resolve |
| LaunchPoint 3 kW configuration | https://launchpointeps.com/gensets/ | "1.5 kW to 3 kW Configurations": only the 1.5 kW datasheet is published |
| Foxtech Halo-6000, UAVHE RW1-500APU | section (a) | Over 3 kW |
| Foxtech Halo-2000 (an anchor until the later-queue final review, M8) | Manual https://www.foxtechfpv.com/product/generator/halo-2000/Halo-2000-generator-manual-211203.pdf | "Rated Power KW 1.8", "Weight kg 4.5": "rated" is not stated as continuous, so it cannot book a continuous power; fuel only "Average Fuel Consumption L/h 1.65" at no stated power. Dropping it moved no curve point |

No real genset below 1.25 kW continuous was found. The smallest real one is the LaunchPoint HPS015: 1250 W, 3.26 kg.

### The mass curve (`genset_mass.lightest_at_least`)

Points: the estimate rows above 3 kW, the sourced rows and the anchors. A point stays only if it is the lightest
genset delivering at least its power, so the curve never falls with power. A heavier part of no more power is never
the lightest choice: the NOVA-2000 (1.8 kW, 4.0 kg), FD-2000W (4.5 kg) and NOVA-2400 (2.4 kW,
4.2 kg) all lose to the HYBGEN 32 (2.4 kW, 3.7 kg). The curve is 3.26 kg flat up to 1250 W, linear to 3.7 kg at
2400 W, then to the 4 kW estimate (7.0 kg) and on through the estimates. The estimate rows of 3 kW or less (0.35,
0.6, 1.0, 1.5, 2 and 3 kW) are retired from the catalogue, so neither the curve nor the matcher can use them.

### Outcome (size_as_built, before -> after)

| Mission | MTOW before | MTOW after | Group | Genset booked |
|---|---|---|---|---|
| 6 h SRS VTOL hybrid | 25.271 kg | 26.537 kg | 3 -> 3 (past 24.95 kg) | 2.698 -> 3.260 kg |
| 4 h SRS VTOL hybrid | 23.817 kg | 24.671 kg | 2 -> 2 | 2.669 -> 3.260 kg |
| g1 at 4 h, auto | 5.207 kg | 7.939 kg | 1 -> 1, closes | 1.600 -> 3.260 kg |
| g2 at 8 h, auto | 13.664 kg | 16.681 kg | 2 -> 2 | 1.858 -> 3.260 kg |
| g3 | 289.251 kg | 289.251 kg | 3 | 18.070 kg (estimate rows above 3 kW) |

The real small gensets are heavier than the retired estimates at every power below 1.25 kW. The 6 h mission does not
return to Group 2. A bus of 6S or less still finds a genset in its window only on an estimate row above 3 kW: no real
genset's stated voltage (28, 48, 49, 50 V) sits in a 6S window.

After ruling L-17 (matched sizing passes book the genset the BOM picks for the matched bus; the curve books only
pass 0):

| Mission | MTOW | Group | Genset booked = BOM genset |
|---|---|---|---|
| 6 h SRS VTOL hybrid | 26.537 kg | 3 | LaunchPoint HPS015 50V, 3.26 kg (sourced) |
| 4 h SRS VTOL hybrid | 24.671 kg | 2 | LaunchPoint HPS015 50V, 3.26 kg (sourced) |
| 3 h SRS VTOL hybrid | 24.077 kg | 2 | (the agent tests' converging mission) |
| g1 at 4 h, auto | 13.971 kg | 2 (was 1) | EFI genset 4 kW 6S, 7.0 kg (ESTIMATE: no real genset sits in a 6S window) |
| g2 at 8 h, auto | 18.846 kg | 2 | LaunchPoint HPS015 28V, 3.26 kg (sourced) |
| g3 | 296.689 kg | 3 | Rotary genset 15 kW 48S, 19.0 kg (ESTIMATE) |

# G1 electric fixed-wing: hand-checked cost estimate (excluding airframe)

Design (re-checked by hand 2026-12-21, the gust-flutter branch's merge of master): the final `G1_ELECTRIC_FW`, closed
on its kit (`size_as_built`, later-queue ruling L-5), which since the user decision of 2026-12-17 carries the
NextVision Raptor. Under the V_C wing gust (gust-flutter Task 6) it builds no kit at the default knobs; the critic's
capacity levers end at root x1.06 (`tests.reference_designs.LEVER_END_KNOBS`), where it closes on its kit, resolving a
kit/no-kit cycle: MTOW 3.1812 kg, the 3S8P Li-ion 18650 pack (Li-ion 18650 high-drain 2.5Ah), cruise motor Outrunner
2212-1288KV, propeller 8x8 in, ESC 30A 3S, the NextVision Raptor (0.64 kg, eo_ir). The kit's airframe is **not**
priced here ("excludes airframe"), so the table holds the bought parts only. Basis: one aircraft, retail USD,
excluding shipping, tax, labour, tooling, certification and spares. Every price below was read from the CSV rows in
`data/prices/` (all retrieved 2026-12-02, plus the 2026-12-10 BMS row), and each line's matching key applied by hand,
not taken from the code; `tests/test_cost_references.py::test_g1_worked_example_matches_the_estimate` compares this
table with the code's estimate to $0.01.

History: until later-queue Task 15 this example priced the standalone `size_aircraft` g1 (4.278 kg, 2S16P, 2212-1713KV,
ESC 60A 2S): $11,744.22 - $19,201.45 with 5 lines not priced. From Task 15 to Task 11c it priced the final g1 with its
1.0 kg Custom payload (4.0614 kg, 4S8P, 2212-966KV, ESC 30A 4S, the payload in the LiDAR class): $11,677.33 -
$19,216.02 with 4 lines not priced. The LiDAR left the catalogue and the G1 reference moved to the NextVision Raptor on
2026-12-17, so that design no longer exists. From Task 11c to the gust-flutter merge it priced the Raptor G1 closed
on its kit at the default knobs (3.2408 kg, 3S5P Li-ion 21700 4.2Ah): $7,412.10 - $20,053.03 with 5 lines not
priced. Under the gust that design has no kit; this table is the Raptor G1 at its levers' end, checked again by hand:
only the cells and the three wire lengths changed.

Rules (spec 5.2): an **exact** product takes the min-max of its own rows (a sensor plus its pitot option is one sum);
**comparables** take the min-max of up to 4 like products by matching key, and when fewer than 3 are found the range
is **widened** (low x 0.75, high x 1.25); a row its researcher marked "not representative" is not an exact price: the
part is priced from its class's other parts (ruling F-3); **wire and connectors** are bought in whole retail units
(spool, pack), low = cheapest purchase that covers the need, high = dearest, leaving out a listing that buys more than
10x the need while a closer one covers it (review M1).

## Lines

Columns: group, line, quantity, rule, sources (CSV row), arithmetic, low, high.

| Group | Line | Qty | Rule | Sources and arithmetic | Low (USD) | High (USD) |
|---|---|---|---|---|---|---|
| propulsion | Cruise motor (Outrunner 2212-1288KV) | 1 | comparables (4) | motors.csv, stator 22 x 12 mm within the key (±3 mm, ±4 mm) and KV within 1288 ±25 % (966-1610 KV): five rows match; the four closest by KV deviation, ties by item_key: SunnySky X2212 1400KV $16.99 and X2212 V3 1400KV $20.99 (ReadyMadeRC; 112/1288 = 0.087), Emax XA2212 KV980 $14.50 (Aloft Hobbies) and SunnySky X2212 980KV $15.99 (ReadyMadeRC; 308/1288 = 0.239; the third 980KV row, X2212 V3, sorts after them); four comparables, not widened: min 14.50, max 20.99 | 14.50 | 20.99 |
| propulsion | Cruise propeller (8x8 in) | 1 | no estimate | propellers.csv has no non-folding propeller within 8 in ±10 % diameter and 8 in ±10 % pitch (7.2-8.8 in each): the nearest are the 10x8 rows (diameter outside) and the HQProp 7 in rows (pitch 3.5-4.5 in, outside); no source, counted as not priced | no estimate | no estimate |
| propulsion | Cruise ESC (ESC 30A 3S) | 1 | comparables (2, widened) | escs.csv: the key is 30-45 A continuous and 12.6-25.2 V maximum: ChinaHobbyLine Hobbywing SkyWalker V2 30A 3-4S $13.99, Pyrodrone Hobbywing Skywalker 40A V2 $19.99 (both 16.8 V); 13.99 x 0.75 = 10.4925, 19.99 x 1.25 = 24.9875 | 10.49 | 24.99 |
| energy | Battery cells (3S8P) | 24 | comparables (2, widened) | cells.csv Li-ion 18650 cells within 2.5 Ah ±15 % (2.125-2.875 Ah): Samsung 25R 2500mAh $3.49, Molicel P26A 2600mAh $5.99 (18650BatteryStore); the 3.0 Ah 18650 rows are outside the band; 24 x 3.49 x 0.75 = 62.82, 24 x 5.99 x 1.25 = 179.70 | 62.82 | 179.70 |
| energy | Pack protection board (BMS) | 1 | comparables (2, widened) | pack_assembly.csv: the key is Li-ion, max series 3-7 and at least 30 A continuous (the cruise ESC's rating): Batteryspace PCM-L04S30-566 (4S, 30 A) $57.50 and Batteryspace PCM-LI14.8V100A (4S, 100 A) $143.75; the other 4S boards are rated 12 A and 10 A, below the key, and the 12S boards are outside the series band; 57.50 x 0.75 = 43.125, 143.75 x 1.25 = 179.6875 | 43.13 | 179.69 |
| payload | Payload (NextVision Raptor) | 1 | comparables (3) | payloads.csv has no NextVision Raptor row (its catalogue price is "quote only"), so it is priced from eo_ir rows within its catalogue 0.64 kg ±40 % (0.384-0.896 kg): SIYI UniPod MT11 (0.5335 kg) $5,038.95, SIYI ZT30 (0.854 kg) $7,634.85, Gremsy Vio F1 (0.854 kg) $16,500.00; the DJI Zenmuse H30T (0.920 kg) and SIYI ZT6 (0.197 kg) are outside the band; three comparables, not widened: min 5038.95, max 16500.00 | 5038.95 | 16500.00 |
| avionics | Flight controller | 1 | exact | avionics.csv: CubePilot Cube Orange+ with ADS-B carrier, RobotShop $451.01 | 451.01 | 451.01 |
| avionics | GPS (CubePilot Here3) | 1 | class comparables (1, widened) | the Here3 row (IR-Lock $1,240.00) is marked "not representative", so it is not used (ruling F-3); the GPS class's other priced part stands in: avionics.csv: Here4 Multiband RTK GNSS, IR-Lock $255.00; 255 x 0.75 = 191.25, 255 x 1.25 = 318.75 | 191.25 | 318.75 |
| avionics | Airspeed sensor | 1 | exact | avionics.csv: 3DR CAN DLVR base $136.90 + pitot tube set option $26.00 = 162.90 | 162.90 | 162.90 |
| avionics | Power module | 1 | exact | avionics.csv: Holybro PM06 V2 14S, ReadymadeRC $25.56 | 25.56 | 25.56 |
| avionics | RC receiver | 1 | exact | avionics.csv: TBS Crossfire Nano Rx $24.95 | 24.95 | 24.95 |
| avionics | Datalink (air unit) | 1 | comparables (1, widened) | avionics.csv: Doodle Labs RM-2450-12M3 (Mini Mesh Rider class), Mouser $1,755.23; 1755.23 x 0.75 = 1316.4225, 1755.23 x 1.25 = 2194.0375 | 1316.42 | 2194.04 |
| wiring | Wire 12 AWG (0.529 m needed) | 0.529 m | exact, whole units | the run set's two 12 AWG runs, 2 x (0.0866 + 0.1779) m; electrical.csv: HobbyKing 1 m $2.40 (low); ReadyMadeRC 1 m $4.29 (high); the Powerwerx 100 ft (30.48 m) spool $65.82 buys over 10x the need while a 1 m listing covers it, so it is left out (review M1) | 2.40 | 4.29 |
| wiring | Wire 18 AWG (1.041 m needed) | 1.041 m | exact, whole units | 2 x (0.3748 + 0.1455) m; electrical.csv: HobbyKing 5 m $2.45 (low); ReadyMadeRC 1 m $1.39 x 2 m = $2.78 (high) | 2.45 | 2.78 |
| wiring | Wire 26 AWG (13.34 m needed) | 13.34 m | exact, whole units | 4 x (0.2883 + 0.7261 + 0.5204) + 3 x (0.5527 + 2 x 0.7261 + 2 x 0.1970) m (the power-module cable's own wire not bought); electrical.csv: HobbyKing 5 m $1.42, 3 spools = 15 m: 3 x 1.42 = 4.26 | 4.26 | 4.26 |
| wiring | Connector XT60 | 2 pairs | exact, whole units | electrical.csv: GetFPV Amass XT60H 5-set pack $8.99, one pack covers 2 pairs | 8.99 | 8.99 |
| wiring | Connector XT30 | 4 pairs | exact, whole units | electrical.csv: GetFPV 5-pair pack $9.99, one pack covers 4 pairs | 9.99 | 9.99 |
| wiring | Connector JST-GH | 5 pairs | no estimate | no price row in electrical.csv; counted as not priced | no estimate | no estimate |
| wiring | Connector servo-plug | 5 pairs | no estimate | no price row in electrical.csv; counted as not priced | no estimate | no estimate |
| wiring | Builder-supplied regulator (telemetry) | 1 | no estimate | builder-supplied item, no row; counted as not priced | no estimate | no estimate |
| wiring | Builder-supplied regulator (payload) | 1 | no estimate | builder-supplied item, no row; counted as not priced | no estimate | no estimate |
| airframe | Airframe materials | 1 kit | no kit | the kit's airframe is not priced in this example: "excludes airframe" (not counted as not priced) | no estimate | no estimate |
| ground | Datalink ground unit | 1 | comparables (1, widened) | avionics.csv: same Doodle Labs row as the air unit; 1755.23 x 0.75 = 1316.4225, x 1.25 = 2194.0375 | 1316.42 | 2194.04 |

The wire and connector quantities are the estimate run set's (sizing's wiring run set, flagged "estimate run set"
because this example uses no routed connection table).

**The three wire lines (12, 18 and 26 AWG) take their run lengths as inputs; they are not derived by hand.** Each
length in the "Basis" column (for example 0.0866 m and 0.1779 m for the 12 AWG runs) is copied from the run set the
code lays out on the closed design's geometry (`wiring_estimate.estimated_runs`, rebuilt for pricing by
`estimate_run_rows`). The hand check covers what is done with those lengths: the sum per gauge, the whole retail
units bought and the prices. It does not re-derive where a run starts and ends.

## Subtotals

| Subtotal | Arithmetic | Low | High |
|---|---|---|---|
| Propulsion | 14.50 + 10.4925 = 24.9925; 20.99 + 24.9875 = 45.9775 (the propeller not priced) | 24.99 | 45.98 |
| Energy | 62.82 + 43.125 = 105.945; 179.70 + 179.6875 = 359.3875 | 105.95 | 359.39 |
| Payload | 5038.95 / 16500.00 | 5038.95 | 16500.00 |
| Avionics | 451.01 + 191.25 + 162.90 + 25.56 + 24.95 + 1316.4225 = 2172.0925; 451.01 + 318.75 + 162.90 + 25.56 + 24.95 + 2194.0375 = 3177.2075 | 2172.09 | 3177.21 |
| Wiring | 2.40 + 2.45 + 4.26 + 8.99 + 9.99 = 28.09; 4.29 + 2.78 + 4.26 + 8.99 + 9.99 = 30.31 | 28.09 | 30.31 |

Air-vehicle total: $7,370.07 - $20,112.88

Check: low 24.9925 + 105.945 + 5038.95 + 2172.0925 + 28.09 = 7370.07; high 45.9775 + 359.3875 + 16500.00 + 3177.2075 +
30.31 = 20112.8825. The total excludes the airframe. Every total the tool shows reads
"$7,370 – $20,113 + 5 lines not priced (excl. airframe)" (ruling F-2).

Ground kit: $1,316.42 - $2,194.04 (the datalink ground unit; the RC transmitter is not priced).

Lines not priced: 5 (the 8x8 in cruise propeller, JST-GH, servo-plug, and the two builder-supplied regulators). The
propeller is new: no sourced propeller row lies within the 8x8 in key, so it has no estimate rather than an invented
one. The other four were unpriced before this re-check too. The airframe line is the "no kit" label, not a not-priced
count.

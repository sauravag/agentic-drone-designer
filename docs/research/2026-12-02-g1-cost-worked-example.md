# G1 electric fixed-wing: hand-checked cost estimate (excluding airframe)

Note (2026-12-17, Task 11c): the G1 reference now carries the NextVision Raptor (user decision). This example still
prices the G1 mission with its earlier 1.0 kg Custom payload; the test reads it as `G1_CUSTOM_PAYLOAD`.

Design: the final `G1_ELECTRIC_FW`, closed on its kit (`size_as_built`, later-queue ruling L-5): MTOW 4.0614 kg, the
4S8P Li-ion 18650 pack, cruise motor Outrunner 2212-966KV, ESC 30A 4S, Custom payload booked at its stated 1.0 kg.
The kit's airframe is **not** priced here ("excludes airframe"), so the table holds the bought parts only. Basis: one
aircraft, retail USD, excluding shipping, tax, labour, tooling, certification and spares. Every price below was read
from the CSV rows in `data/prices/` (all retrieved 2026-12-02, plus the 2026-12-10 BMS row), not from the code;
`tests/test_cost_references.py::test_g1_worked_example_matches_the_estimate` compares this table with the code's
estimate to $0.01.

History: until later-queue Task 15 this example priced the standalone `size_aircraft` g1 (4.278 kg, 2S16P, 2212-1713KV,
ESC 60A 2S): $11,744.22 - $19,201.45 with 5 lines not priced. The final g1 (Task 7 K-36, rulings L-2 and L-8) flies a
4S pack, so its ESC (30 A, 4S) is now priced from comparables and the 2S rows of Task 5 no longer apply to it. Those
rows stay valid for any 2S design. No part of the final g1 is newly unpriced: the 4 lines without a price were already
unpriced before.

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
| propulsion | Cruise motor (Outrunner 2212-966KV) | 1 | comparables (3) | motors.csv, stator 22 x 12 mm within the key (±3 mm, ±4 mm) and KV within 966 ±25 % (724.5-1207.5 KV): Aloft Hobbies Emax XA2212 KV980 $14.50, ReadyMadeRC SunnySky X2212 980KV $15.99, ReadyMadeRC SunnySky X2212 V3 980KV $20.99; three comparables, so not widened: min 14.50, max 20.99 | 14.50 | 20.99 |
| propulsion | Cruise propeller | 1 | comparables (2, widened) | propellers.csv: APC 10x8 Thin Electric $3.69 (Adrenaline RC), Master Airscrew GF 10x8 $4.59; 3.69 x 0.75 = 2.7675, 4.59 x 1.25 = 5.7375 | 2.77 | 5.74 |
| propulsion | Cruise ESC (ESC 30A 4S) | 1 | comparables (2, widened) | escs.csv: the key is 30-45 A continuous and 16.8-33.6 V maximum: ChinaHobbyLine Hobbywing SkyWalker V2 30A 3-4S $13.99, Pyrodrone Hobbywing Skywalker 40A V2 $19.99 (both 16.8 V); 13.99 x 0.75 = 10.4925, 19.99 x 1.25 = 24.9875 | 10.49 | 24.99 |
| energy | Battery cells (4S8P) | 32 | comparables (2, widened) | cells.csv Li-ion 18650 cells within 2.5 Ah ±15 %: Samsung 25R 2500mAh $3.49, Molicel P26A 2600mAh $5.99 (18650BatteryStore); 32 x 3.49 x 0.75 = 83.76, 32 x 5.99 x 1.25 = 239.60 | 83.76 | 239.60 |
| energy | Pack protection board (BMS) | 1 | comparables (2, widened) | pack_assembly.csv: the key is Li-ion, max series 4-8 and at least 30 A continuous (the cruise ESC's rating): Batteryspace PCM-L04S30-566 (4S, 30 A) $57.50 and Batteryspace PCM-LI14.8V100A (4S, 100 A, added 2026-12-10) $143.75; the other 4S boards are rated 12 A and 10 A, below the key; 57.50 x 0.75 = 43.125, 143.75 x 1.25 = 179.6875 | 43.13 | 179.69 |
| payload | Payload (LiDAR mapping unit) | 1 | comparables (1, widened) | payloads.csv, LiDAR rows within the booked 1.0 kg ±40 %: DJI Zenmuse L2 (0.905 kg) $12,430.00 (ROCK Robotic); 12430 x 0.75 = 9322.50, 12430 x 1.25 = 15537.50 | 9322.50 | 15537.50 |
| avionics | Flight controller | 1 | exact | avionics.csv: CubePilot Cube Orange+ with ADS-B carrier, RobotShop $451.01 | 451.01 | 451.01 |
| avionics | GPS (CubePilot Here3) | 1 | class comparables (1, widened) | the Here3 row (IR-Lock $1,240.00) is marked "not representative", so it is not used (ruling F-3); the GPS class's other priced part stands in: avionics.csv: Here4 Multiband RTK GNSS, IR-Lock $255.00; 255 x 0.75 = 191.25, 255 x 1.25 = 318.75 | 191.25 | 318.75 |
| avionics | Airspeed sensor | 1 | exact | avionics.csv: 3DR CAN DLVR base $136.90 + pitot tube set option $26.00 = 162.90 | 162.90 | 162.90 |
| avionics | Power module | 1 | exact | avionics.csv: Holybro PM06 V2 14S, ReadymadeRC $25.56 | 25.56 | 25.56 |
| avionics | RC receiver | 1 | exact | avionics.csv: TBS Crossfire Nano Rx $24.95 | 24.95 | 24.95 |
| avionics | Datalink (air unit) | 1 | comparables (1, widened) | avionics.csv: Doodle Labs RM-2450-12M3 (Mini Mesh Rider class), Mouser $1,755.23; 1755.23 x 0.75 = 1316.4225, 1755.23 x 1.25 = 2194.0375 | 1316.42 | 2194.04 |
| wiring | Wire 12 AWG (0.576 m needed) | 0.576 m | exact, whole units | electrical.csv: HobbyKing 1 m $2.40 (low); ReadyMadeRC 1 m $4.29 (high); the Powerwerx 100 ft (30.48 m) spool $65.82 buys over 10x the need while a 1 m listing covers it, so it is left out (review M1) | 2.40 | 4.29 |
| wiring | Wire 18 AWG (1.129 m needed) | 1.129 m | exact, whole units | electrical.csv: HobbyKing 5 m $2.45 (low); ReadyMadeRC 1 m $1.39 x 2 m = $2.78 (high) | 2.45 | 2.78 |
| wiring | Wire 26 AWG (14.65 m needed) | 14.65 m | exact, whole units | electrical.csv: HobbyKing 5 m $1.42, 3 spools = 15 m: 3 x 1.42 = 4.26 | 4.26 | 4.26 |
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

## Subtotals

| Subtotal | Arithmetic | Low | High |
|---|---|---|---|
| Propulsion | 14.50 + 2.7675 + 10.4925 = 27.76; 20.99 + 5.7375 + 24.9875 = 51.715 | 27.76 | 51.72 |
| Energy | 83.76 + 43.125 = 126.885; 239.60 + 179.6875 = 419.2875 | 126.89 | 419.29 |
| Payload | 9322.50 / 15537.50 | 9322.50 | 15537.50 |
| Avionics | 451.01 + 191.25 + 162.90 + 25.56 + 24.95 + 1316.4225 = 2172.0925; 451.01 + 318.75 + 162.90 + 25.56 + 24.95 + 2194.0375 = 3177.2075 | 2172.09 | 3177.21 |
| Wiring | 2.40 + 2.45 + 4.26 + 8.99 + 9.99 = 28.09; 4.29 + 2.78 + 4.26 + 8.99 + 9.99 = 30.31 | 28.09 | 30.31 |

Air-vehicle total: $11,677.33 - $19,216.02

Check: low 27.76 + 126.885 + 9322.50 + 2172.0925 + 28.09 = 11677.3275; high 51.715 + 419.2875 + 15537.50 + 3177.2075 +
30.31 = 19216.02. The total excludes the airframe. Every total the tool shows reads
"$11,677 – $19,216 + 4 lines not priced (excl. airframe)" (ruling F-2).

Ground kit: $1,316.42 - $2,194.04 (the datalink ground unit; the RC transmitter is not priced).

Lines not priced: 4 (JST-GH, servo-plug, and the two builder-supplied regulators). They were unpriced before this
re-baseline too; no price row has been sourced for them. The airframe line is the "no kit" label, not a not-priced
count.

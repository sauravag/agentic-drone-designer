# G1 electric fixed-wing: hand-checked cost estimate (sizing-only)

Design: `G1_ELECTRIC_FW` sized and matched with the default catalogue, run **without CAD**, so no kit is built and the
airframe is not priced ("excludes airframe"). Basis: one aircraft, retail USD, excluding shipping, tax, labour,
tooling, certification and spares. Every price below was read from the CSV rows in `data/prices/` (all retrieved
2026-12-02), not from the code; `tests/test_cost_references.py::test_g1_worked_example_matches_the_estimate` compares
this table with the code's estimate to $0.01.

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
| propulsion | Cruise motor | 1 | comparables (3) | motors.csv: Emax XA2212 KV980 $14.50 (Aloft Hobbies), SunnySky X2212 980KV $15.99 and X Series V3 X2212 980KV $20.99 (ReadyMadeRC); min and max, no widening | 14.50 | 20.99 |
| propulsion | Cruise propeller | 1 | comparables (2, widened) | propellers.csv: APC 10x8 Thin Electric $3.69 (Adrenaline RC), Master Airscrew GF 10x8 $4.59; 3.69 x 0.75 = 2.7675, 4.59 x 1.25 = 5.7375 | 2.77 | 5.74 |
| propulsion | Cruise ESC | 1 | comparables (2, widened) | escs.csv: Hobbywing SkyWalker V2 30A $13.99 (ChinaHobbyLine), Skywalker 40A V2 $19.99 (Pyrodrone); 13.99 x 0.75 = 10.4925, 19.99 x 1.25 = 24.9875 | 10.49 | 24.99 |
| energy | Battery cells (4S5P) | 20 | comparables (3) | cells.csv 21700 cells: Molicel P42A $6.99, Molicel P45B $7.99, Samsung 40T $7.99 (18650BatteryStore); 20 x 6.99 = 139.80, 20 x 7.99 = 159.80 | 139.80 | 159.80 |
| energy | Pack protection board (BMS) | 1 | comparables (1, widened) | pack_assembly.csv: Batteryspace 4-cell Li-ion PCM $57.50; 57.50 x 0.75 = 43.125, 57.50 x 1.25 = 71.875 (the board only: pack wiring, nickel strip, balance lead and wrap are not priced) | 43.13 | 71.88 |
| payload | Payload (LiDAR mapping unit) | 1 | comparables (1, widened) | payloads.csv: DJI Zenmuse L2 $12,430.00 (ROCK Robotic); 12430 x 0.75 = 9322.50, 12430 x 1.25 = 15537.50 | 9322.50 | 15537.50 |
| avionics | Flight controller | 1 | exact | avionics.csv: CubePilot Cube Orange+ with ADS-B carrier, RobotShop $451.01 | 451.01 | 451.01 |
| avionics | GPS (CubePilot Here3) | 1 | class comparables (1, widened) | the Here3 row (IR-Lock $1,240.00) is marked "not representative", so it is not used (ruling F-3); the GPS class's other priced part stands in: avionics.csv: Here4 Multiband RTK GNSS, IR-Lock $255.00; 255 x 0.75 = 191.25, 255 x 1.25 = 318.75 | 191.25 | 318.75 |
| avionics | Airspeed sensor | 1 | exact | avionics.csv: 3DR CAN DLVR base $136.90 + pitot tube set option $26.00 = 162.90 | 162.90 | 162.90 |
| avionics | Power module | 1 | exact | avionics.csv: Holybro PM06 V2 14S, ReadymadeRC $25.56 | 25.56 | 25.56 |
| avionics | RC receiver | 1 | exact | avionics.csv: TBS Crossfire Nano Rx $24.95 | 24.95 | 24.95 |
| avionics | Datalink (air unit) | 1 | comparables (1, widened) | avionics.csv: Doodle Labs RM-2450-12M3 (Mini Mesh Rider class), Mouser $1,755.23; 1755.23 x 0.75 = 1316.4225, 1755.23 x 1.25 = 2194.0375 | 1316.42 | 2194.04 |
| wiring | Wire 12 AWG (0.887 m needed) | 0.887 m | exact, whole units | electrical.csv: HobbyKing 1 m $2.40 (low), ReadyMadeRC 1 m $4.29 (high); the Powerwerx 100 ft (30.48 m) spool $65.82 buys over 10x the need while a 1 m listing covers it, so it is left out (review M1) | 2.40 | 4.29 |
| wiring | Wire 18 AWG (1.142 m needed) | 1.142 m | exact, whole units | electrical.csv: HobbyKing 5 m $2.45 (low); ReadyMadeRC 1 m $1.39 x 2 m = $2.78 (high) | 2.45 | 2.78 |
| wiring | Wire 26 AWG (12.65 m needed) | 12.65 m | exact, whole units | electrical.csv: HobbyKing 5 m $1.42, 3 spools = 15 m: 3 x 1.42 = 4.26 | 4.26 | 4.26 |
| wiring | Connector XT60 | 2 pairs | exact, whole units | electrical.csv: GetFPV 5-pair pack $8.99, one pack covers 2 pairs | 8.99 | 8.99 |
| wiring | Connector XT30 | 4 pairs | exact, whole units | electrical.csv: GetFPV 5-pair pack $9.99, one pack covers 4 pairs | 9.99 | 9.99 |
| wiring | Connector JST-GH | 5 pairs | no estimate | no price row in electrical.csv; counted as not priced | no estimate | no estimate |
| wiring | Connector servo-plug | 5 pairs | no estimate | no price row in electrical.csv; counted as not priced | no estimate | no estimate |
| wiring | Builder-supplied regulator (telemetry) | 1 | no estimate | builder-supplied item (>= 8 W out, >= 16.8 V in), no row; counted as not priced | no estimate | no estimate |
| wiring | Builder-supplied regulator (payload) | 1 | no estimate | builder-supplied item (>= 15 W out, >= 16.8 V in), no row; counted as not priced | no estimate | no estimate |
| airframe | Airframe materials | 1 kit | no kit | no CAD stage in this run: "excludes airframe" (not counted as not priced) | no estimate | no estimate |
| ground | Datalink ground unit | 1 | comparables (1, widened) | avionics.csv: same Doodle Labs row as the air unit; 1755.23 x 0.75 = 1316.4225, x 1.25 = 2194.0375 | 1316.42 | 2194.04 |

The wire and connector quantities are the estimate run set's (sizing's wiring run set, flagged "estimate run set"
because there is no routed connection table without CAD).

## Subtotals

| Subtotal | Arithmetic | Low | High |
|---|---|---|---|
| Propulsion | 14.50 + 2.7675 + 10.4925 = 27.76; 20.99 + 5.7375 + 24.9875 = 51.715 | 27.76 | 51.72 |
| Energy | 139.80 + 43.125 = 182.925; 159.80 + 71.875 = 231.675 | 182.93 | 231.68 |
| Payload | 9322.50 / 15537.50 | 9322.50 | 15537.50 |
| Avionics | 451.01 + 191.25 + 162.90 + 25.56 + 24.95 + 1316.4225 = 2172.0925; 451.01 + 318.75 + 162.90 + 25.56 + 24.95 + 2194.0375 = 3177.2075 | 2172.09 | 3177.21 |
| Wiring | 2.40 + 2.45 + 4.26 + 8.99 + 9.99 = 28.09; 4.29 + 2.78 + 4.26 + 8.99 + 9.99 = 30.31 | 28.09 | 30.31 |

Air-vehicle total: $11,733.37 - $19,028.41

Check: low 27.76 + 182.925 + 9322.50 + 2172.0925 + 28.09 = 11733.3675; high 51.715 + 231.675 + 15537.50 + 3177.2075 +
30.31 = 19028.4075. The total excludes the airframe (no CAD in this run). Every total the tool shows reads
"$11,733 – $19,028 + 4 lines not priced (excl. airframe)" (ruling F-2).

Ground kit: $1,316.42 - $2,194.04 (the datalink ground unit; the RC transmitter is not priced).

Lines not priced: 4 (JST-GH, servo-plug, and the two builder-supplied regulators). The airframe line is the "no kit"
label, not a not-priced count.

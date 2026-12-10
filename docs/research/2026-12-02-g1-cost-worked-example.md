# G1 electric fixed-wing: hand-checked cost estimate (sizing-only)

Design: `G1_ELECTRIC_FW` sized and matched with the default catalogue (feat/kit-fix after the 2026-12-03 master merge:
the 2S16P booked pack, Custom payload booked at its stated 1.0 kg), run **without CAD**, so no kit is built and the
airframe is not priced ("excludes airframe"). Basis: one aircraft, retail USD, excluding shipping, tax, labour,
tooling, certification and spares. Every price below was read from the CSV rows in `data/prices/` (all retrieved
2026-12-02, plus the 2026-12-10 rows for the 2S motor, BMS and XT90), not from the code; `tests/test_cost_references.py::test_g1_worked_example_matches_the_estimate` compares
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
| propulsion | Cruise motor (Outrunner 2212-1713KV) | 1 | comparables (3) | motors.csv rows added 2026-12-10, stator 22 x 12 mm within the key and KV within 1713 ±25 % (1285-2141 KV): ReadyMadeRC SunnySky X2212 1400KV $16.99, SunnySky X2212 V3 1400KV $20.99 (same family, not independent), EMAX GTII-2212T 1800KV $19.99; three comparables, so not widened: min 16.99, max 20.99 | 16.99 | 20.99 |
| propulsion | Cruise propeller | 1 | comparables (2, widened) | propellers.csv: APC 10x8 Thin Electric $3.69 (Adrenaline RC), Master Airscrew GF 10x8 $4.59; 3.69 x 0.75 = 2.7675, 4.59 x 1.25 = 5.7375 | 2.77 | 5.74 |
| propulsion | Cruise ESC (ESC 60A 2S) | 1 | no estimate | escs.csv: the key is 60-90 A continuous and 8.4-16.8 V maximum; the 80 A and 60 A rows are rated 25.2 V and 50.4 V, the 16.8 V rows 30 A and 40 A; the 2026-12-10 search found no 60-90 A airplane ESC limited to 4S (Hobbywing SkyWalker 60/80 A are 3-6S, the only 2-4S 60 A units are RC-car ESCs), see docs/research/2026-12-02-cost-comparables.md, section "2S cruise ESC (2026-12-10)"; counted as not priced | no estimate | no estimate |
| energy | Battery cells (2S16P) | 32 | comparables (2, widened) | cells.csv Li-ion 18650 cells within 2.5 Ah ±15 %: Samsung 25R 2500mAh $3.49, Molicel P26A 2600mAh $5.99 (18650BatteryStore); 32 x 3.49 x 0.75 = 83.76, 32 x 5.99 x 1.25 = 239.60 | 83.76 | 239.60 |
| energy | Pack protection board (BMS) | 1 | comparables (1, widened) | pack_assembly.csv: the key is Li-ion, max series 2-6 and at least 60 A continuous (the cruise ESC's rating); the older 4S boards are rated 30 A, 12 A and 10 A, below the key; the one in-key row is Batteryspace PCM-LI14.8V100A (4S, 100 A) $143.75 (added 2026-12-10); 143.75 x 0.75 = 107.8125, 143.75 x 1.25 = 179.6875 | 107.81 | 179.69 |
| payload | Payload (LiDAR mapping unit) | 1 | comparables (1, widened) | payloads.csv, LiDAR rows within the booked 1.0 kg ±40 %: DJI Zenmuse L2 (0.905 kg) $12,430.00 (ROCK Robotic); 12430 x 0.75 = 9322.50, 12430 x 1.25 = 15537.50 | 9322.50 | 15537.50 |
| avionics | Flight controller | 1 | exact | avionics.csv: CubePilot Cube Orange+ with ADS-B carrier, RobotShop $451.01 | 451.01 | 451.01 |
| avionics | GPS (CubePilot Here3) | 1 | class comparables (1, widened) | the Here3 row (IR-Lock $1,240.00) is marked "not representative", so it is not used (ruling F-3); the GPS class's other priced part stands in: avionics.csv: Here4 Multiband RTK GNSS, IR-Lock $255.00; 255 x 0.75 = 191.25, 255 x 1.25 = 318.75 | 191.25 | 318.75 |
| avionics | Airspeed sensor | 1 | exact | avionics.csv: 3DR CAN DLVR base $136.90 + pitot tube set option $26.00 = 162.90 | 162.90 | 162.90 |
| avionics | Power module | 1 | exact | avionics.csv: Holybro PM06 V2 14S, ReadymadeRC $25.56 | 25.56 | 25.56 |
| avionics | RC receiver | 1 | exact | avionics.csv: TBS Crossfire Nano Rx $24.95 | 24.95 | 24.95 |
| avionics | Datalink (air unit) | 1 | comparables (1, widened) | avionics.csv: Doodle Labs RM-2450-12M3 (Mini Mesh Rider class), Mouser $1,755.23; 1755.23 x 0.75 = 1316.4225, 1755.23 x 1.25 = 2194.0375 | 1316.42 | 2194.04 |
| wiring | Wire 8 AWG (0.191 m needed) | 0.191 m | exact, whole units | electrical.csv: HobbyKing 1 m $3.64 (the only 8 AWG row) | 3.64 | 3.64 |
| wiring | Wire 10 AWG (0.396 m needed) | 0.396 m | exact, whole units | electrical.csv: ReadyMadeRC 1 m $7.09; the Powerwerx 100 ft (30.48 m) spool $97.02 and the HobbyKing 10 m $27.71 buy over 10x the need while the 1 m listing covers it, so they are left out (review M1) | 7.09 | 7.09 |
| wiring | Wire 18 AWG (1.149 m needed) | 1.149 m | exact, whole units | electrical.csv: HobbyKing 5 m $2.45 (low); ReadyMadeRC 1 m $1.39 x 2 m = $2.78 (high) | 2.45 | 2.78 |
| wiring | Wire 26 AWG (14.95 m needed) | 14.95 m | exact, whole units | electrical.csv: HobbyKing 5 m $1.42, 3 spools = 15 m: 3 x 1.42 = 4.26 | 4.26 | 4.26 |
| wiring | Connector AS150 | 1 pair | exact, whole units | electrical.csv: Pyrodrone AS150 male/female (one mated pair) $8.99 | 8.99 | 8.99 |
| wiring | Connector XT90 | 1 pair | exact, whole units | electrical.csv (added 2026-12-10): ReadyMadeRC XT90 male 0.99 + female 0.89 = $1.88 (low); Pyrodrone Amass XT90 male 1.99 + female 1.99 = $3.98 (high); one mated pair each | 1.88 | 3.98 |
| wiring | Connector XT30 | 4 pairs | exact, whole units | electrical.csv: GetFPV 5-pair pack $9.99, one pack covers 4 pairs | 9.99 | 9.99 |
| wiring | Connector JST-GH | 5 pairs | no estimate | no price row in electrical.csv; counted as not priced | no estimate | no estimate |
| wiring | Connector servo-plug | 5 pairs | no estimate | no price row in electrical.csv; counted as not priced | no estimate | no estimate |
| wiring | Builder-supplied regulator (telemetry) | 1 | no estimate | builder-supplied item (>= 8 W out, >= 8.4 V in), no row; counted as not priced | no estimate | no estimate |
| wiring | Builder-supplied regulator (payload) | 1 | no estimate | builder-supplied item (>= 15 W out, >= 8.4 V in), no row; counted as not priced | no estimate | no estimate |
| airframe | Airframe materials | 1 kit | no kit | no CAD stage in this run: "excludes airframe" (not counted as not priced) | no estimate | no estimate |
| ground | Datalink ground unit | 1 | comparables (1, widened) | avionics.csv: same Doodle Labs row as the air unit; 1755.23 x 0.75 = 1316.4225, x 1.25 = 2194.0375 | 1316.42 | 2194.04 |

The wire and connector quantities are the estimate run set's (sizing's wiring run set, flagged "estimate run set"
because there is no routed connection table without CAD).

## Subtotals

| Subtotal | Arithmetic | Low | High |
|---|---|---|---|
| Propulsion | 16.99 + 2.7675 = 19.7575 (motor and propeller; ESC not priced); 20.99 + 5.7375 = 26.7275 | 19.76 | 26.73 |
| Energy | 83.76 + 107.8125 = 191.5725; 239.60 + 179.6875 = 419.2875 | 191.57 | 419.29 |
| Payload | 9322.50 / 15537.50 | 9322.50 | 15537.50 |
| Avionics | 451.01 + 191.25 + 162.90 + 25.56 + 24.95 + 1316.4225 = 2172.0925; 451.01 + 318.75 + 162.90 + 25.56 + 24.95 + 2194.0375 = 3177.2075 | 2172.09 | 3177.21 |
| Wiring | 3.64 + 7.09 + 2.45 + 4.26 + 8.99 + 1.88 + 9.99 = 38.30; 3.64 + 7.09 + 2.78 + 4.26 + 8.99 + 3.98 + 9.99 = 40.73 | 38.30 | 40.73 |

Air-vehicle total: $11,744.22 - $19,201.45

Check: low 19.7575 + 191.5725 + 9322.50 + 2172.0925 + 38.30 = 11744.2225; high 26.7275 + 419.2875 + 15537.50 + 3177.2075 +
40.73 = 19201.4525. The total excludes the airframe (no CAD in this run). Every total the tool shows reads
"$11,744 – $19,201 + 5 lines not priced (excl. airframe)" (ruling F-2).

Ground kit: $1,316.42 - $2,194.04 (the datalink ground unit; the RC transmitter is not priced).

Lines not priced: 5 (cruise ESC, JST-GH, servo-plug, and the two builder-supplied regulators). The airframe line is the "no kit"
label, not a not-priced count.

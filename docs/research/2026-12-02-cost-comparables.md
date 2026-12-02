# Cost comparables research (Task 2)

All pages read 2026-12-02 (`retrieved` in every row). Rows are in `data/prices/{motors,propellers,escs,cells,pack_assembly,generators,electrical,materials}.csv`.
`pack_assembly.csv` and `generators.csv` are header-only: no readable price was found. Prices are USD retailer snapshots; a row's `notes` says
what was and was not on the page (for example "stator taken from the model designation"). No figure comes from memory. A search-result snippet
was not used as a price unless the page was then read.

**FX / VAT.** Non-USD rows use the ECB euro reference rates published 2026-12-01 (<https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml>:
USD 1.0907, GBP 0.83543, CAD 1.5550 per EUR), so 1 GBP = 1.30557 USD and 1 EUR = 1.0907 USD; the rate is in each row's `notes`, the date in `fx_date`.
Non-USD rows: 3DXR CAM 11x7 (GBP, taken as ex-VAT, not confirmed), RS Anderson SB350 (GBP, ex-VAT), R&G carbon cloth (EUR, **inc. VAT assumed**).

**Kit stock source.** Docker `--spec` runs of the worktree code (`PYTHONPATH=/app`, image `isr-forge`, 2026-12-02) for `g1_vtail` and `g1_epp_hand`:
- g1_vtail kit: Birch ply 3 mm (3 sheets), Birch ply 1.5 mm (1); tubes 14x12, 12x10, 10x8, 8x6, 6x4 (spars), 16x14 (sockets), 40x36 (tail boom); rods 4 (pins), 5 (tail spars); strips stringer 3x3, LE 6x6, TE 5x15; film 0.911 m2, fuselage cover 0.419 m2.
- g1_epp_hand kit: tubes 16x14, 14x12, 12x10, 10x8, 8x6 (spars), 18x16 (sockets), 36x32 (tail boom); rods 4 (pins); tail spars 6x4; stringer 3x3; EPP foam 45 kg/m3 (wing and tail panels) and 60 kg/m3 (nose and belly blocks), 4-layer overwrap.
- Result: the 22 brief keys plus two further tube sizes, 18x16 and 36x32. Foam keys are assumed `foam:epp-panel` (45) and `foam:epp-block` (60); Task 6 owns the final key names.

## 2. Comparables per target

Counts are distinct products at the exact stated size or rating; the matching rule (stator class, KV band, D x P +-10 %) runs in Task 5.

### Motors
| Target | Comparables (row key suffix, price, retailer) |
|---|---|
| Outrunner 2212-966KV | sunnysky-x2212-980kv $15.99 (ReadyMadeRC); sunnysky-x2212-v3-980kv $20.99 (ReadyMadeRC); emax-xa2212-980kv $14.50 (Aloft Hobbies) |
| Outrunner 2814-1009KV | tmotor-at2814-kv1050 $49.99 (T-Motor store); same product KV900 $49.99 (Altitude Hobbies). One product, two retailers. The AT2814 stator is not on either page (taken from the designation). |
| Outrunner 5025-203KV | scorpion-a-5025-215kv $319.99 and scorpion-a-5025-310kv $319.99 (Scorpion; 50 x 25 mm stator on the page) |
| Axial-flux AX-40-25KV (by power, 30 kW cont.) | none found. Pages tried: searches for axial-flux and heavy-lift motors; the OZ Robotics VTOL list gives MAD AM30 $799, AM40 $999, AM60 $1,320 and T-Motor U15II $689 but no power or stator on that page, so none was entered. |
| Lift 6215-111KV | hobbywing-xrotor-v6215-210kv $144.99 (Hobbywing North America; 12S, 3733 W max; KV 210 is outside any 111 KV band) |
| Lift 18050-16KV | none found (no retail motor with a 180 mm stator and about 16 KV; pages tried: OZ Robotics VTOL list, MAD and T-Motor search results; no stator or power data readable). |

### Propellers
| Target | Comparables |
|---|---|
| carbon cruise 10x8 | apc-10x8-thin-electric $3.69 (Adrenaline RC; carbon-reinforced nylon); master-airscrew-gf-10x8 $4.59 (glass-fibre composite). Neither is full carbon. |
| 10x7 folding | aeronaut-cam-carbon-z-10x7 $12.20 blade set (Aloft Hobbies); the 11x7 CAM is within 10 % on diameter |
| 11x7 folding | aeronaut-cam-carbon-11x7 GBP 6.67 = $8.71 (3DXR UK; ex-VAT assumed) |
| 18x12.6 | tmotor-auz18x12 $78.90 (carbon; pitch from the name, a T-Motor table elsewhere says 10 in); xoar-pjd-18x12-pusher $62.99 (wood, not carbon) |
| 50x35 | none found (paramotor and big-drone props seen at 60-72 in: MAD Fluxer 60x20, 63x22; none at 50x35; search snippets only, not entered) |
| lift 28x9 | tiger-28x9.2 $371.99 pair (GetFPV, out of stock); tmotor-fa28.2x9.2-foldable $287.98 pair (GetFPV, out of stock) |
| lift 28x11.2 | none (the only 28 in products found are pitch 9.2, 18 % below 11.2) |
| lift 62x31 | none found (Hobbywing MFC 63x24 has no price on its page; MAD Fluxer 63x22 only from a search snippet) |

### ESCs
| Target | Comparables |
|---|---|
| 30 A 4S | hobbywing-skywalker-30a-v2 $13.99 (ChinaHobbyLine; 3-4S, rating from the title) |
| 40 A 4S | hobbywing-skywalker-40a-v2 $19.99 (Pyrodrone page: 40 A cont., 60 A peak, 3-4S; same price at Amain Hobbies) |
| 80 A 4S | hobbywing-skywalker-80a-v2 $31.99 (ChinaHobbyLine, 3-6S; the hobbywingdirect.com collection shows $44.99) |
| 60 A 12S | tmotor-alpha-60a-12s-v1.2 $109.99 (T-Motor store); tmotor-alpha-80a-12s $129.99 is the next size up |
| 30 A 12S | none at 30 A; tmotor-v40a-14s $99.90 (40 A, 14S, rating from the title, page text garbled) is the nearest |
| 40 A 12S | tmotor-v40a-14s $99.90 |
| 200 A 250 V, 120 A 250 V | none found: no retail ESC rated 250 V. The highest-voltage 200 A units found are Hobbywing XRotor Pro H200A (24S, about 100 V) and Platinum HV 200A (14S); not entered because the voltage does not match. |

### Cells
| Target | Comparables (18650BatteryStore unless noted) |
|---|---|
| Li-ion 21700 4.2 Ah | molicel-p42a $6.99; molicel-p45b $7.99 (out of stock); samsung-40t $7.99 (out of stock) |
| Li-ion 18650 3.0 Ah | molicel-p30b $6.99 (same price at IMR Batteries, $7.15 at Battery Junction, both read); samsung-30q $4.99; sony-vtc6 $6.99 |
| Li-ion 18650 2.5 Ah high drain | samsung-25r $3.49 (20 A); molicel-p26a $5.99 (sold out; price read on the Molicel collection page) |
| Li-ion 4680 22 Ah | none found: only unbranded marketplace listings (not read) and cost-model articles; Tesla does not sell 4680 at retail |
| LiPo pouch 1.3 Ah 50C | none found at 50C 1.3 Ah in a size the key matches; Tattu 4S 1300 mAh packs are 75-150 C; the 50C hits are 3S packs (Ovonic, Powerhobby) and no readable single-cell price |

### Pack assembly (BMS / balance lead / wrap)
Li-ion 4S, Li-ion 12S, LiPo 49S: none found with a readable price. Pages tried via search: Daly and JBD smart BMS listings (Newegg, eBay); none was read, and 49S has no hobby product.

### Generator
About 15 kW gasoline UAV genset: none found. NEX Power 15 kW GenSet is a turbine, runs on Jet A, diesel or gas, and shows only a projected price target; Alibaba piston units were not read.

### Payloads and datalinks (not written to CSV: `payloads.csv` and `avionics.csv` belong to Task 1)
- LiDAR mapping unit (1.2 kg): one comparable, DJI Zenmuse L2, $12,430 USD, ROCK Robotic <https://www.rockrobotic.com/pages/DJI-L2/>, retrieved 2026-12-02; the page read did not state its mass. Proposed `payloads.csv` row for the merge: `cmp:payload:dji-zenmuse-l2,ROCK Robotic,DJI Zenmuse L2,12430.00,USD,12430.00,,https://www.rockrobotic.com/pages/DJI-L2/,2026-12-02,mass not on the page read,each,1,lidar,`. Other pages tried: YellowScan Mapper (Duncan Parnell, no price shown, 1.5 kg with battery), Geosun GS-130X (Alibaba listing, not read).
- Hyperspectral imager (3.0 kg): none found. Resonon Pika and Headwall Nano show no price; Specim and Cubert returned nothing.
- Long-range MWIR EO/IR turret (28 kg): not researched beyond the above (quote-only class).
- NextVision Raptor class: quote-only, no row.
- Datalinks (Mini Mesh Rider, BluSDR-200 class): not researched; the brief makes them conditional on Task 1 finding no exact price.

### Wire, connectors, builder-supplied
| Item | Result |
|---|---|
| wire silicone 12 AWG, 10 AWG | Powerwerx 100 ft red spool $65.82 and $97.02 (30.48 m each) |
| wire silicone 26, 22, 18, 8, 6, 2 AWG | none found: Powerwerx lists only 12 and 10 AWG at the URLs tried; BNTECHGO, Newegg and VXB prices were unreadable or inconsistent |
| connector XT60, XT30, AS150 | GetFPV XT60H 5 pairs $8.99; GetFPV XT30-U 5 pairs $9.99; Pyrodrone AS150 pair $8.99 |
| connector XT90, AS300, JST-GH, servo-plug | none found with a readable price (XT90 only as single or snippet pack prices; no AS300 listing) |
| 12 V regulator (8-300 W, inputs to 50.4 V) | none entered: the nearest hits (Holybro PM02, PM03D, UBEC; ARK 12S payload module 12 V 6 A) are below 300 W or not 12 V; a 12 V 25 A 20-60 V module on Newegg was blocked |
| HV DC-DC >= 205.8 V in, >= 600 W | none found |
| HV connector >= 205.8 V, >= 232 A | cmp:hv_connector:anderson-sb350-6322g1 GBP 45.61 = $59.55 (RS UK, ex-VAT); SB350 is 600 V / 350 A |

### Airframe materials (`materials.csv`; retail size in the attribute columns)
| Key | Result |
|---|---|
| sheet:birch-ply-3-mm | Aloft 6x12 in 3-ply $2.37; Aloft 12x24 in 6-ply $22.00 (1/8 in = 3.175 mm) |
| sheet:birch-ply-1-5-mm | Aloft 1/16 x 6 x 12 in $3.25 |
| balsa-sheet:1.5mm | Aloft 1/16 x 4 x 36 in $6.57 |
| tube:carbon:6x4, 8x6, 10x8, 12x10 | ReadyMadeRC, 1 m each; two product lines per size (3k matte and plain), e.g. 8x6 $13.98 / $8.50 |
| tube:carbon:14x12, 16x14 | ReadyMadeRC plain: $15.36, $27.46 |
| tube:carbon:18x16, 36x32, 40x36 | none found (not on ReadyMadeRC; no other readable listing) |
| rod:carbon:4 | Aloft 4 mm x 1000 mm $4.31 |
| rod:carbon:3, rod:carbon:5 | none entered: the Aloft listing shows two 5 mm entries at different prices and a 3 mm square rod only, so the round 3 and 5 mm rods could not be told apart |
| strip:balsa:3x3 | Aloft 1/8 x 1/8 x 36 in $0.62 |
| strip:balsa:6x6, strip:balsa:5x15 | none entered: 1/4 x 1/4 and 3/16 x 5/8 stick were not in the Aloft listing read |
| film:covering | Aloft Flying Film 2 m x 635 mm $7.99 (1.27 m2) |
| cloth:carbon:200gsm | R&G 200 g/m2 plain weave, 1 m roll (1.25 m2) EUR 40.04 = $43.67, **inc. VAT assumed**. Easy Composites sells 210 g/m2; its price was not readable. |
| foam:epp-panel, foam:epp-block | none found (only EPS, EPE and polyurethane foams at Uline and Foam Factory; Aloft sells EPP kits, not blocks) |
| allowance:glue | Aloft Mid-Cure 15 min epoxy 9 oz $22.99 + CA Medium 1/2 oz $4.79 = $27.78 |
| allowance:fasteners | none: no M5 nylon bolt found (Aloft has M4 nylon screws and M5 nylon-insert nuts only) |

## Gaps to carry to the review
No row was entered for AX-40, Lift 18050, the 50x35, 28x11.2 and 62x31 props, 250 V ESCs, 4680 and LiPo pouch cells, pack assembly, the generator, the 12 V regulator, HV DC-DC, XT90, AS300, JST-GH, servo-plug, the thin wire gauges, 18x16, 36x32 and 40x36 tubes, 3 and 5 mm rods, 6x6 and 5x15 balsa strips, EPP foam and fasteners; each shows "no estimate" until researched. Fewer than two products, or one retailer, back most entered keys; Task 5 widens those ranges.

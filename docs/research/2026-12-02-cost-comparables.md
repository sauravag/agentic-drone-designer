# Cost comparables research (Task 2)

All pages read 2026-12-02 (`retrieved` in every row). Rows are in `data/prices/{motors,propellers,escs,cells,pack_assembly,generators,electrical,materials}.csv`.
`pack_assembly.csv` and `generators.csv` are header-only: no readable price was found. Prices are USD retailer snapshots; a row's `notes` says
what was and was not on the page (for example "stator taken from the model designation"). No figure comes from memory. A search-result snippet
was not used as a price unless the page was then read.

**VAT column (fix round 1).** Every CSV has a `vat` column: `excl` (listed price excludes VAT or sales tax: US shops, RS ex-VAT, 3DXR), `incl` (R&G cloth, left as published) or `unknown` (cross-border shops that do not say: T-Motor store, LIGPOWER, OZ Robotics, ChinaHobbyLine). 3DXR's page price of GBP 6.67 against GBP 8.00 in a search result gives exactly the 20 % UK VAT, so the page is ex-VAT.

**FX / VAT.** Non-USD rows use the ECB euro reference rates published 2026-12-01 (<https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml>:
USD 1.0907, GBP 0.83543, CAD 1.5550 per EUR), so 1 GBP = 1.30557 USD and 1 EUR = 1.0907 USD; the rate is in each row's `notes`, the date in `fx_date`.
Non-USD rows: 3DXR CAM 11x7 (GBP, ex-VAT), RS Anderson SB350 and RS Mean Well RSD-300C-12 (GBP, ex-VAT), R&G carbon cloth (EUR, vat=incl, not de-VATted).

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
| Lift 6215-111KV | none entered. Context only: Hobbywing XRotor V6215 $144.99 (Hobbywing North America, 12S, 3733 W max, rated output 629 W) is a 6215 stator but 210 KV, outside any band around 111 KV, so it is not a comparable (row removed, ruling C-4). |
| Lift 18050-16KV | none found (no retail motor with a 180 mm stator and about 16 KV; pages tried: OZ Robotics VTOL list, MAD and T-Motor search results; no stator or power data readable). |

### Propellers
| Target | Comparables |
|---|---|
| carbon cruise 10x8 | apc-10x8-thin-electric $3.69 (Adrenaline RC; carbon-reinforced nylon); master-airscrew-gf-10x8 $4.59 (glass-fibre composite). Neither is full carbon. |
| 10x7 folding | aeronaut-cam-carbon-z-10x7 $12.20 blade set (Aloft Hobbies); the 11x7 CAM is within 10 % on diameter |
| 11x7 folding | aeronaut-cam-carbon-11x7 GBP 6.67 = $8.71 (3DXR UK; ex-VAT assumed) |
| 18x12.6 | tmotor-auz18x12 $78.90, taken as one prop: the page says 36 g/unit, LIGPOWER lists the same price, and T-Motor marks its pair items -2PCS/PAIR while this one has no such suffix (pack count not stated outright; pitch from the name, a T-Motor table elsewhere says 10 in); xoar-pjd-18x12-pusher $62.99 (wood, not carbon) |
| 50x35 | none found (paramotor and big-drone props seen at 60-72 in: MAD Fluxer 60x20, 63x22; none at 50x35; search snippets only, not entered) |
| lift 28x9 | tiger-28x9.2 $371.99 pair (GetFPV, out of stock); tmotor-fa28.2x9.2-foldable $287.98 pair (GetFPV, out of stock); mad-cb2-pro-28x9.2 $125.00 pair (OZ Robotics) |
| lift 28x11.2 | tmotor-vz28x10.8 $259.90 pair (LIGPOWER); mad-fluxer-vtol-29.1x11.6 $179.00 pair (OZ Robotics) |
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
| wire silicone 12 AWG, 10 AWG | Powerwerx 100 ft red spool $65.82 and $97.02 (30.48 m each); HobbyKing 12 AWG 1 m $2.40, 10 AWG 10 m $27.71; ReadyMadeRC 12 AWG 1 m $4.29 (backorder), 10 AWG 1 m $7.09 |
| wire silicone 26, 18, 8 AWG | 26: HobbyKing 5 m $1.42; 18: HobbyKing 5 m $2.45 and ReadyMadeRC 1 m $1.39; 8: HobbyKing 1 m $3.64 (HobbyKing pages show the price but 'no warehouse for your location') |
| wire silicone 22, 6, 2 AWG | none: HobbyKing 22 AWG 5 m page shows no price; 6 and 2 AWG silicone not found; ReadyMadeRC 22 AWG is servo wire and its 26 AWG is PVC |
| connector XT60, XT30, AS150 | GetFPV XT60H 5 pairs $8.99; GetFPV XT30-U 5 pairs $9.99; Pyrodrone AS150 pair $8.99 |
| connector XT90, AS300, JST-GH, servo-plug | still none: XT90 pack pages read were blocked or 404 (Maplin, GetFPV); no AS300 listing; JST-GH only as male pigtails without the mating socket (UnmannedTechShop GBP 3.82 per 5, not a pair); servo-plug sets at HobbyKing show no price (Pololu JR housing pack $3.95 is one housing type of three, not a pair) |
| 12 V regulator (8-300 W, inputs to 50.4 V) | cmp:regulator:meanwell-rsd-300c-12 GBP 119.73 ex-VAT (RS UK; 12 V 25 A 300 W, 33.6-62.4 V in). Lower-power hits (Matek 12S Pro BEC 5 A, Holybro UBEC, Mauch 090 3 A) are far below 300 W and were not entered. |
| HV DC-DC >= 205.8 V in, >= 600 W | none found |
| HV connector >= 205.8 V, >= 232 A | cmp:hv_connector:anderson-sb350-6322g1 GBP 45.61 = $59.55 (RS UK, ex-VAT); SB350 is 600 V / 350 A |

### Airframe materials (`materials.csv`; retail size in the attribute columns)
| Key | Result |
|---|---|
| sheet:birch-ply-3-mm | Aloft 6x12 in 3-ply $2.37; Aloft 12x24 in 6-ply $22.00 (1/8 in = 3.175 mm) |
| sheet:birch-ply-1-5-mm | Aloft 1/16 x 6 x 12 in $3.25 (out of stock at the second read) |
| balsa-sheet:1.5mm | Aloft 1/16 x 4 x 36 in $6.57 |
| tube:carbon:6x4, 8x6, 10x8, 12x10 | ReadyMadeRC, 1 m each; two product lines per size (3k matte and plain), e.g. 8x6 $13.98 / $8.50 |
| tube:carbon:14x12, 16x14 | ReadyMadeRC plain: $15.36, $27.46 |
| tube:carbon:18x16, 36x32, 40x36 | none: ReadyMadeRC stops at 16x14; Easy Composites roll-wrapped tubes are 18x15, 35x32 and 40x37, not the sizes needed; eBay 40x36 is a marketplace listing, not entered |
| rod:carbon:4 | Aloft 4 mm x 1000 mm $4.31 |
| rod:carbon:3, rod:carbon:5 | none: Aloft sells 4 mm round rod (and 3 and 4 mm square rod) but no round 3 or 5 mm rod; ReadyMadeRC rods page returned 404 |
| strip:balsa:3x3 | Aloft 1/8 x 1/8 x 36 in $0.62 |
| strip:balsa:6x6, strip:balsa:5x15 | none: Aloft has no 1/4 x 1/4 stick (search returned no hit) and no 3/16 x 5/8; 3/16 x 3/4 stick ($1.37) is a different section |
| film:covering | Aloft Flying Film 2 m x 635 mm $7.99 (1.27 m2) |
| cloth:carbon:200gsm | R&G 200 g/m2 plain weave, 1 m roll (1.25 m2) EUR 40.04 = $43.67, **inc. VAT assumed**. Easy Composites sells 210 g/m2; its price was not readable. |
| (context only, rows removed in round 2: 30 kg/m3 is not a comparable for the kit 45/60 kg/m3 foam) foam:epp-panel, foam:epp-block | ReadyMadeRC STRIX flat EPP sheets, 10 pack of 1 m x 0.6 m: 10 mm $99.99 (60 L), 8 mm $84.99 (48 L); 1.9 lb/ft3 (about 30 kg/m3, below the kit's 45 and 60 kg/m3) and thin sheets, not blocks; both rows listed under each key |
| allowance:glue | Aloft Mid-Cure 15 min epoxy 9 oz $22.99 + CA Medium 1/2 oz $4.79 = $27.78 |
| allowance:fasteners | Aloft nylon flat head screws M5x40 mm 50 pcs $5.25 + stainless nylon-insert lock nut M5 20 pcs $3.00 = $8.25 (one pack of each; the nuts are stainless, not nylon) |

## Gaps to carry to the review
No row for: AX-40, Lift 18050, Lift 6215 at 111 KV, the 50x35 and 62x31 props, 250 V ESCs, 30 A 12S ESC, 4680 and LiPo 1.3 Ah 50C cells (the 50C hits are complete packs, not cells), pack assembly (BMS pages not readable), the generator, HV DC-DC (Mean Well DDR-480 inputs top out at 154 V), XT90, AS300, JST-GH, servo-plug, silicone wire 22, 6 and 2 AWG, tubes 18x16, 36x32 and 40x36, rods 3 and 5 mm, balsa strips 6x6 and 5x15. Each shows "no estimate" until researched. The review's M3 (3DR pitot set $29.90 against $26) concerns `avionics.csv`, which Task 1 owns, so it is not changed here.

## Task 5 fix round 1 (2026-12-02)

Pages read on 2026-12-02; every figure below is in its CSV row with the URL.
- **Pack assembly (ruling C-9)** in `pack_assembly.csv`. These are retail BMS/PCM boards only; the balance lead and wrap are not included.
  - 4S Li-ion:
    - Batteryspace #6221 PCM-L04S30-566, $57.50 (30 A, balancing).
    - Batteryspace #9008 CU-J962, $20.70 (12 A, balancing).
    - Tenergy 32176, $23.99 (10 A, 40 A cut-off).
  - 12S Li-ion:
    - Tenergy 32040, $71.99 (15 A, balancing).
    - Batteryspace #594 PCM-LI12S20A, $57.50 (20 A, balancing).
  - 49S LiPo: none. Searches returned boards up to 24S and quote-only high-voltage BMS, so g3's pack assembly stays "no estimate".
  - Not used: the Batteryspace PCM-SM24 (6-12S, $80.44) has a 5-piece minimum order, and the eBay and Newegg listings were not readable.
- **Payload masses (ruling C-8)** in `payloads.csv` `sensor_type`/`mass_kg`, source in `notes`:
  - DJI L2: 905 ± 5 g (enterprise.dji.com specs).
  - DJI H30T: 920 ± 5 g (the H30 series specs page; replaces the search-snippet figure).
  - SIYI ZT30: 854 g including the claw.
  - SIYI ZR30: 668 g including the board.
  - SIYI ZR10: 381 g. The three above are from siyi.biz spec pages.
  - SIYI MT11: 533.5 g with the board and dock (405 g without), from rc-innovations.es.
  - SIYI ZT6: 197 g with the board, from worldronemarket.
  - SIYI A8 mini: 95 g, from the shop page title.
  - SIYI NV10: 498 g, from the shop page title. What it covers is not stated; the catalogue's figure is 628 g.
  - Gremsy Vio F1: unchanged at 854 g.
- **Pitot (review M5)**: both 3DR sensor pages were re-read on 2026-12-02 and still offer "Add pitot tube set: Yes, +$26" (a pitot plus 2 ft PVC tubing). There is now one row per page, so each sensor's bundle cites only its own page.

## Airframe material gap pass (Task 11, ruling C-21; pages read 2026-12-02 UTC, local 2026-12-03 IST)
Rows added to `materials.csv` (EUR converted at 1.0907 USD per EUR, ECB 2026-12-01; all `vat=incl`, not de-VATted):
- tube:carbon:40x36: Carbonwebshop Industrial Performance Tube 40x36x1000mm, EUR 71.46 incl VAT = $77.94.
- tube:carbon:18x16: Carbonwebshop 18x16x1000mm, EUR 29.67 incl VAT = $32.36.
- rod:carbon:3: Planet-Hobby 3 mm x 1 m at Lindinger, EUR 3.99 incl VAT = $4.35 (BenchCraft 3 mm at motionrc.com read at $379: implausible, not entered).
- strip:balsa:6x6: Robbe 6x6x1000 mm at Lindinger, EUR 0.69 incl VAT = $0.75 (Hobbycraft UK GBP 2.00 read, VAT not stated, not entered).
- strip:balsa:5x15: Planet-Hobby 5x15x1000 mm at Lindinger, EUR 1.30 incl VAT = $1.42 (special order).
No row: tube:carbon:36x32 (Carbonwebshop has 35x32 EUR 53.78 and 34x32, 404 on 36x32; Easy Composites 35x32 is a different size; not matchable). EPP foam stays "no estimate" (ruling C-5). Not readable: School Specialty and Walmart (403/bot check), Do it Best (price cut off).

## 2S cruise ESC (2026-12-10): no sourced row
The g1 design is the only 2S reference case; its cruise ESC key is 60-90 A continuous and a row maximum voltage of 8.4-16.8 V. Pages read 2026-12-10:
- Hobbywing SkyWalker V2 60A and 80A: 3-6S, 60 / 80 A continuous (https://www.hobbywing.com/en/products/skywalker-v2-series, read 2026-12-10). The key rejects them (25.2 V maximum).
- Hobbywing SkyWalker 60A UBEC (30216100): 3-6S, 60 A (https://www.hobbywing.com/en/products/skywalker-series22, read 2026-12-10). Same rejection. Hobbywing's SkyWalker page lists no 60-90 A model limited to 4S. A rcdrone.top listing that calls the V2 60A "3-4S" contradicts Hobbywing and is not used.
- The only 2-4S 60 A units found are RC-car ESCs: XC-ESC C12 60A 2-4S, $55.00 (https://www.xc-esc.com/product/brushless-sensorless-c12-60a-2-4s-esc/, read 2026-12-10; the page says it is for 1/12 scale cars and gives no burst figure), and HobbyKing Brushless Car ESC 2S-4S 60A / 2-4S 60A ESC 4A SBEC (HobbyKing returned HTTP 403; the listings were seen only in search results, out of stock, no price read).
- Ruling: keep "no estimate". A car ESC has no reverse-safe airplane rating, so it is not a credible comparable for a cruise ESC, and widening ESC_VOLTAGE_HEADROOM to admit the 3-6S airplane ESCs (Hobbywing SkyWalker V2 60A $25.99 at https://chinahobbyline.com/products/hobbywing-skywalker-60a-v2-esc, read 2026-12-10, VAT unknown) would be a code change, not a price row. The ESC line stays unpriced and counted in "lines not priced".

Rows added the same day (2026-12-10) for the other g1 2S lines: three 22 x 12 mm motors in motors.csv (ReadyMadeRC SunnySky X2212 1400KV and X2212 V3 1400KV, same family, and EMAX GTII-2212T 1800KV), two XT90 pairs in electrical.csv (ReadyMadeRC $1.88, Pyrodrone $3.98; Electropeak $1.26 not entered, its currency is not proven USD), and one BMS in pack_assembly.csv (Batteryspace PCM-LI14.8V100A, a 4S 100 A board, the only in-key board with a stated 60 A or more continuous rating and a page price, so the estimate widens x0.75 / x1.25; its page header shows a part-number mismatch to confirm with the seller).

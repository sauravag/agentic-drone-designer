# FPV references: practice defaults, commercial frames and builds (Task 5)

Retrieved 2026-12-04 from maker product pages (GEPRC, iFlight, FlyFishRC) and one guide by a named author
(Oscar Liang). Every row is in `src/schemas/fpv_catalog/references.py`; each source's `note` holds the quoted text.

Rules applied:
- **Prop size class.** A frame's or build's prop size is its class by the propeller rule in
  `fpv_components.SIZE_CLASS_HALF_WIDTH_IN` (class c holds [c - 0.5, c + 0.5) in). So a 3.5-inch frame is class 4,
  and a 7.5-inch frame is class 8, which is outside 3–7.
- **Prop range** (ruling FR-12). A frame that states a prop range belongs to the class of the smallest prop it
  states, because it is built to fit that prop. GEPRC MOZ7's "Propeller: 7-7.5 inches" is therefore class 7.
- **Build selection** (ruling FR-11). Every build on the cited maker freestyle listing (iFlight "Freestyle Series",
  https://shop.iflight.com/FPV-Products--cat424/drones/freestyle-quads-cat29, 12 items) whose props fall in a
  class from 3 to 7 is included. Sold-out pages are included too, because their product data is still published.
- **Product page overrides the grid** (ruling FR-13). A build counts only if its own maker page does not describe
  it as cinematic or long-range. Being on the Freestyle grid is not enough when the product page says otherwise.
  Each excluded build is listed under "Builds checked and excluded" with its reason.
- **Frame mass** is the maker's published frame weight. Where the page says the weight includes TPU or printed
  parts, that is noted. A published range (136~138 g) is taken at its upper end.
- **Build all-up weight.** Every build below gives its all-up weight directly ("Takeoff Weight ... with/incl. <pack>").
  No row needed the dry weight plus pack mass method. Builds that publish only a dry weight, or a weight that does
  not say whether the battery is included, are left out (see Not found).
- **Upper median** (plan Global Constraints): sort the values and take the element at index n // 2. Task 11 computes
  it. The values below show what it will yield.

## Practice defaults

| Row (profile, field) | Value | Quoted text | URL | Retrieved |
|---|---|---|---|---|
| freestyle, thrust_to_weight_min | 5.0 | "For freestyle flying, I recommend having at least a 5:1 ratio." | https://oscarliang.com/motors/ | 2026-12-04 |
| scout, thrust_to_weight_min | 3.0 | "Even if you only plan to fly a slow and stable aerial photography rig, aim for a thrust-to-weight ratio higher than 3:1 or even 4:1." | https://oscarliang.com/motors/ | 2026-12-04 |

Source: "How to Choose FPV Drone Motors – Considerations and Best Motor Recommendations" on oscarliang.com, by
Oscar Liang. The page's JSON-LD names the author "Oscar" and gives datePublished 2026-08-13 and dateModified
2026-11-22. The full name "Oscar Liang" appears elsewhere on the page. The same section also
states the general floor: "the maximum thrust produced by all motors should be at least double the total weight of
the quadcopter."

The scout value maps the scout, a slow camera-carrying quad, onto the guide's "slow and stable aerial photography
rig". That mapping is a judgement. The alternative reading is the general 2:1 floor.

## Commercial frames

| Row | Size (in) | Mass (g) | Wheelbase (mm) | Arm (mm) | Quoted text | URL | Retrieved |
|---|---|---|---|---|---|---|---|
| FlyFishRC Volador VX3 O4 Pro | 3 | 68.3 | 144 | 3.5 | "Propeller size: 3 inch", "VX3 Weight: 68.3g(with TPU parts)", "Wheelbase:144mm", "Arm Thickness: 3.5mm" | https://www.flyfishrc.com/en/product/Store/Frames/Volador-Frame/Volador-VX3-O4-Pro-Freestyle-Frame-Kit | 2026-12-04 |
| GEPRC GEP-CL30 V3 | 3 | 78.0 | 128 | — (not published) | "Compatible propellers: 3-inch", "Frame Weight: 78g±2", "Wheelbase Dimension: 128mm" | https://geprc.com/product/gep-cl30-v3-frame/ | 2026-12-04 |
| FlyFishRC Atlas 4 LR O4 Pro | 4 | 55.6 | 173 | 3.5 | "Propeller size: 4inch", "Weight: 55.6g(with TPU parts)", "Wheelbase: 173mm", "Arm thickness: 3.5mm" | https://www.flyfishrc.com/en/product/Atlas-4-LR-O4-Pro-FPV-Frame-Kit | 2026-12-04 |
| FlyFishRC Volador VD4 O4 Pro | 4 | 127.0 | 183 | 4 | "Propeller Size: 4 inch", "Weight: Approx. 127g (including printed parts)", "Wheelbase: 183mm", "Arm Thickness: 4mm" | https://www.flyfishrc.com/en/product/Volador-VD4-O4-Pro-Deadcat-FPV-T700-Frame-Kit | 2026-12-04 |
| iFlight TITAN X3 | 4 (3.5 in) | 122.0 | 167 | 4 | "a compact 3.5-inch Deadcat layout", "Weight: 122g±5g", "Frame wheelbase: 167mm", "Arm Thickness: 4mm" | https://shop.iflight.com/TITAN-X3-Frame-Kit-Pro4101 | 2026-12-04 |
| GEPRC GEP-MK5 O4 Pro Wide X | 5 | 165.1 | 225 | 5 | "Recommended Prop：5-inch", "Weight: 165.1g ± 10g", "Wheelbase: 225mm", "Arm Thickness: 5.0mm" | https://geprc.com/product/gep-mk5-o4-pro-wide-x-frame/ | 2026-12-04 |
| FlyFishRC Volador II VX5 O4 | 5 | 177.4 | 225 | 6 | "Propeller size: 5~5.1 inch", "Weight: 177.4g(with TPU parts)", "Wheelbase:225mm", "Arm Thickness: 6mm" | https://www.flyfishrc.com/en/product/Volador-II-VX5-O4-FPV-Freestyle-T700-Frame-Kit | 2026-12-04 |
| iFlight TITAN X5 | 5 | 238.0 | 220 | 6 | "a 5-inch Squashed X freestyle frame", "Weight: 238g±5g", "Frame wheelbase: 220mm", "Arm Thickness: 6mm" | https://shop.iflight.com/TITAN-X5-Frame-Pro4102 | 2026-12-04 |
| FlyFishRC Volador II VX6 O4 Pro | 6 | 188.2 | 268 | 6 | "Propeller size: 6~6.1 inch", "Weight: 188.2g(with TPU parts)", "Wheelbase:268mm", "Arm Thickness: 6mm" | https://www.flyfishrc.com/en/product/Volador-II-VX6-O4-Pro-FPV-Freestyle-T700-Frame-Kit | 2026-12-04 |
| GEPRC GEP-Vapor-D6 | 6 | 203.8 | 274.6 | 5 | "Recommended Propeller: 6-inch", "Weight: 203.8g ±2g", "Wheelbase: 274.6mm", "Arm Thickness: 5.0mm" | https://geprc.com/product/gep-vapor-d6-frame/ | 2026-12-04 |
| GEPRC GEP-Mark2-7 | 7 | 138.0 | 300 | 4 | "Props Size: 7inch", "Weight：136~138g" (upper end), "Wheelbase：300mm", "Arms board:4mm" | https://geprc.com/product/geprc-gep-mark2-7-frame/ | 2026-12-04 |
| GEPRC GEP-MOZ7 | 7 | 310.0 | 320 | 6 | "Propeller: 7-7.5 inches", "Weight: 310.0g (without battery)", "Wheelbase: 320mm", "Arm plate: 6.0mm" | https://geprc.com/product/gep-moz7-frame/ | 2026-12-04 |

Frames checked and left out: GEPRC GEP-MOZ7 V2 ("a 7.5-inch long-range frame", class 8), iFlight TITAN X7 ("a
7.5-inch Deadcat long-range frame", class 8), and iFlight Nazgul Evoque F5 V3, F6 V2 and F7 frame kits (their pages
state no propeller size). GEPRC CL35 V3 and CT35 are 3.5-inch cinewhoop frames; they were not needed at class 4.

## Commercial builds (freestyle)

| Row | Size (in) | All-up weight (g) | Pack | Quoted text | URL | Retrieved |
|---|---|---|---|---|---|---|
| iFlight TITAN X3 O4 6S HD | 4 (3.5 in) | 493 | 6S 1050mAh | "Freestyle Series", "Prop: HQProp T3.5x3.5x3 propellers", "Takeoff Weight: Approx. 493g±5g (incl. 6S 1050mAh)" | https://shop.iflight.com/TITAN-X3-O4-6S-HD-Pro4043 | 2026-12-04 |
| iFlight Nazgul ECO XL5 V1.1 6S | 5 | 652 | 6S 1400mAh | "the 5-inch standard Freestyle drone", "Takeoff Weight: Approx. 652g (With 6S 1400mAh battery)" | https://shop.iflight.com/Nazgul-XL5-ECO-6S-Pro2193 | 2026-12-04 |
| iFlight Nazgul ECO DC5 O4 6S HD | 5 | 675 | 6S 1480mAh | "a 5-inch freestyle drone", "Takeoff Weight: Approx. 675g±5g (With 6S 1480mAh battery)" | https://shop.iflight.com/Nazgul-DC5-ECO-6S-O4-HD-Pro2263 | 2026-12-04 |
| iFlight Nazgul Evoque F5 V3 O4 6S HD | 5 | 736 | 1480mAh | "5 inch Propeller(Pairs)", "Takeoff Weight: Approx. 736±5g (With 1480mAh Battery)"; category from the Freestyle Series listing | https://shop.iflight.com/Nazgul-Evoque-F5-V3-O4-6S-HD-Pro2397 and https://shop.iflight.com/FPV-Products--cat424/drones/freestyle-quads-cat29 | 2026-12-04 |
| iFlight TITAN X5 O4 6S HD | 5 | 786 | 6S 1550mAh | "Freestyle Series", "agile Freestyle handling", "Takeoff Weight: Approx. 786g±5g (incl. 6S 1550mAh)"; size from the frame page, "a 5-inch Squashed X freestyle frame" | https://shop.iflight.com/TITAN-X5-O4-6S-HD-Pro4045 and https://shop.iflight.com/TITAN-X5-Frame-Pro4102 | 2026-12-04 |
| iFlight Nazgul ECO DC5 6S WTFPV | 5 | 643 | 6S 1480mAh | "a 5-inch freestyle drone", "Takeoff Weight: Approx. 643±5g (With 6S 1480mAh battery)"; category from the Freestyle Series listing | https://shop.iflight.com/Nazgul-DC5-ECO-WTFPV-Pro2328 | 2026-12-04 |
| iFlight Nazgul Evoque F5 V2 O4 6S HD | 5 | 695 | 1480mAh | "5 inch Propeller", "Takeoff Weight: Approx. 695±10g (With 1480mAh Battery)" (page shows "Sold Out"); category from the Freestyle Series listing | https://shop.iflight.com/Nazgul-Evoque-F5-V2-6S-O4-HD-Pro2260 | 2026-12-04 |
| iFlight Nazgul Evoque F6 V2 O4 6S HD | 6 | 710 | 6S 1480mAh | "Our premier 6-inch pre-built drone", "Prop: HQ 6x2.5x3 propellers", "Takeoff Weight: Approx.710±5g (With 6S 1480mAh)"; category from the Freestyle Series listing | https://shop.iflight.com/Nazgul-Evoque-F6-V2-6S-O4-HD-Pro2261 and https://shop.iflight.com/FPV-Products--cat424/drones/freestyle-quads-cat29 | 2026-12-04 |

No derivations were needed, because every build publishes its take-off (all-up) weight together with the pack it
names. The ±5 g tolerance and "Approx." are the maker's wording; the central value is recorded. Every product page
shows "Freestyle Series" in its site menu, so that text on a product page is not evidence of category. The category
comes from the product's own text or from its entry on the listing.

### Builds checked and excluded

| Build | Reason | URL |
|---|---|---|
| iFlight BOB46 O4 6S HD (on the Freestyle listing, class 5, 731 g) | FR-13: its page describes it as cinematic. The URL slug and listing name are "BOB46-O4-Cinematic-6S-HD", and it is "Targeted at content creators". | https://shop.iflight.com/BOB46-O4-Cinematic-6S-HD-Pro2276 |
| iFlight BOB57 O4 Cinematic 6S HD (on the Freestyle listing, class 6, 795 g) | FR-13: "The iFlight BOB57 is a long-range HD drone", "this cinematic 6-inch drone" | https://shop.iflight.com/BOB57-Cinematic-6S-HD- (this is the full URL: the page's canonical link and og:url both end in "-", and it returns HTTP 200) |
| iFlight SH CineFlow 5 O4 6S HD (on the Freestyle listing, class 5, 741 g, sold out) | FR-13: "the 5-inch cinematic freestyle CineFlow 5". The page describes it as cinematic, so it is excluded under the literal reading. The 5-inch cap is 695 g whether it is in or out. | https://shop.iflight.com/CineFlow5-6S-HD-Pro2264 |
| iFlight TITAN X2 O4 2S HD (on the Freestyle listing) | 2-inch: "Compact 2-Inch Design", "Prop: Gemfan 2023 propellers", which is outside 3–7 | https://shop.iflight.com/TITAN-X2-O4-2S-HD-Pro4041 |
| iFlight/2RAW Specter 7 O4 6S HD | Class 7 ("Prop: GEMFAN 7043*3 propellers", "Takeoff Weight: Approx. 1278±10g（incl. 6S 3300mAh）"), but it is not on the maker's Freestyle listing and its page does not call it freestyle. Some retailers sell it as freestyle, but they are not the maker. | https://shop.iflight.com/Specter-7-6S-HD-Pro2248 |
| iFlight TITAN X7 O4 6S HD | "7.5-inch" (class 8), described as long range with "light freestyle"; not on the Freestyle listing | https://shop.iflight.com/TITAN-X7-O4-6S-HD-Pro4050 |
| iFlight Nazgul Evoque F7 O4 6S HD, Chimera7 Pro V2 | Long-range builds on 7.5-inch props (class 8); not on the Freestyle listing | https://shop.iflight.com/Nazgul-Evoque-F7-Longrange-Pro2410 |
| GEPRC Vapor-X5 / Vapor-D5 O4 Pro WTFPV, ELEGANT50 V2 O4 Pro | Their pages give a weight that does not say whether the battery is included ("Weight: 399g±5g", "405g±5g", "530g±5g"), so they have no all-up weight | https://geprc.com/product/geprc-vapor-x5-o4-pro-wtfpv-drone/ |

## Per size: frame stand-in and freestyle cap (upper median, computed in Task 11)

| Size | Frames (g, sorted) | Frame stand-in | Freestyle AUWs (g, sorted) | Freestyle cap |
|---|---|---|---|---|
| 3 | 68.3, 78.0 | GEPRC GEP-CL30 V3, 78.0 g | — | none (declared missing) |
| 4 | 55.6, 122.0, 127.0 | iFlight TITAN X3, 122.0 g | 493 | 493 g |
| 5 | 165.1, 177.4, 238.0 | FlyFishRC Volador II VX5 O4, 177.4 g | 643, 652, 675, 695, 736, 786 | 695 g |
| 6 | 188.2, 203.8 | GEPRC GEP-Vapor-D6, 203.8 g | 710 | 710 g |

The 4-inch listing check found only the TITAN X3, because BOB46 flies 5.1-inch props. FR-13 excludes BOB46,
BOB57 and CineFlow 5. That gives 5-inch = 695 g (six builds, index 3) and 6-inch = 710 g (one build). The Evoque
F5 V3 stays in: its page offers "the DC geometry for cinematic shots" as one mode of a switchable frame, beside
"the agile X geometry for dynamic freestyle maneuvers", and does not call the build cinematic. The 5-inch cap depends on keeping it. Without the Evoque F5 V3 the set is 643, 652, 675, 695, 786, and the
upper median (index 2) would be 675 g instead of 695 g. It is kept because FR-13 tests how the product page
describes the build, and this page describes it as switchable between a cinematic DC mode and a freestyle X mode,
not as a cinematic or long-range build.

## Not found

- **3-inch freestyle build** (`SIZES_WITHOUT_FREESTYLE_BUILDS`). No 3-inch freestyle BNF had a primary page giving
  an all-up weight, or a dry weight plus the mass of a named pack:
  - darwinfpv.com (BabyApe III) refused automated fetches: HTTP 429 and a Cloudflare verification page.
  - betafpv.com returned HTTP 429.
  - GEPRC's 3/3.5-inch pages give weights that do not say whether the battery is included.
  - The retailer copies found are not primary sources.
- **7-inch freestyle build** (`SIZES_WITHOUT_FREESTYLE_BUILDS`). No maker page sells a 7-inch-class build as
  freestyle:
  - iFlight TITAN X7 is "7.5-inch" (class 8) and is described as long range with "light freestyle".
  - GEPRC MOZ7 V2 and iFlight Chimera7 Pro V2 are long-range builds on 7.5-inch frames.
  - The one class-7 build found, the 2RAW Specter 7, is not on the maker's Freestyle listing and is not called
    freestyle by the maker (see "Builds checked and excluded").
- **scout flight_time_min** (`MISSING_PRACTICE_DEFAULTS`). No manufacturer spec or named-author guide states a
  recommended minimum flight time:
  - Oscar Liang's long-range guide (https://oscarliang.com/long-range-fpv-flying-mini-quad/, updated July 2025)
    reports measured flight times for single builds ("nearly 9 minutes ... on a $189 7″ BNF"), not a default.
  - The guides that give minute ranges are unnamed vendor blogs.
  - The scout's flight time must therefore be stated by the user (spec §9).
- No prop size lacks a frame (`SIZES_WITHOUT_FRAME` is empty).

# FPV quad step 1: gate notes

Gate run 2026-12-05 on branch `feat/fpv-quad`. Spec (binding §10): `docs/superpowers/specs/2026-12-03-fpv-quad-design.md`.
Plan: `docs/superpowers/plans/2026-12-03-fpv-quad-step1.md`.

## Scope

Step 1 is 7-inch only (FR-28, user decision 2026-12-05). The only step-1 reference is `fpv7_scout`. `fpv5_free` was
dropped: no 5-inch propeller has a maker thrust table to calibrate on, so a 5-inch request is refused naming the gap.
Sizes 3 to 6 in are declared gaps until makers publish tables.

## Gate checks

- Rebase: `feat/kit-fix` has not merged into master. The branch is checked against master b401505, which is already an
  ancestor of HEAD, so no merge was needed. The kit-fix rebase happens at merge time: `CATALOG_VERSION` (18 here, 11 on
  master, 13 on kit-fix) then takes a number of at least 19, above every version either branch seeded (FR-35), and the
  golden digest is recomputed from merged master in the rebase commit.
- Fixed-wing goldens: `git diff --quiet b401505 -- tests/data/golden/propulsion_matching tests/data/kit_designs`
  exits 0. `tests/test_fpv_isolation.py` and `tests/test_layout_golden.py` pass.
- Host and Docker suites: see "Suite results" at the end.
- Size check: every new or modified `src/` file is at most 800 lines (largest: `prop_tables.py`, 671). No function in
  those files is 50 lines or more (AST scan).

## Reference fpv7_scout

### Requirements and their basis

| Field | Value | Basis |
|---|---|---|
| prop size | 7 in | step-1 scope (FR-28, user decision) |
| profile | scout | the request |
| thrust-to-weight minimum | 3.0 | sourced scout default: https://oscarliang.com/motors/ (2026-12-04), the source's figure for slow aerial photography rigs (>3:1), applied as a floor of 3.0 (FR-9, FR-36) |
| flight time required | 5.0 min | the controller's input (2026-12-05), not a user statement and not sourced; a real scout states its own |
| weight cap | none | a scout has no cap (a scout with a cap is refused); freestyle at 7 in needs a user-stated cap |
| take-off site | 0 m, ISA +0 C | default site |
| payload | 0 kg, 0 W | none stated |

The golden's `flight_time_basis` reads "user-stated" because the app treats a request-supplied value as the user's. For
this reference that wording overstates; the value is the controller's input (`FPV_REFERENCE_BASIS`).

### Result (`size_fpv(FPV7_SCOUT)`, goldens in `tests/data/golden/fpv/fpv7_scout`)

| Item | Value |
|---|---|
| MTOW | 0.77809 kg |
| Mass breakdown (kg) | frame 0.310, motors 0.236, pack 0.152, propellers 0.03104, ESC 0.012, GPS 0.014, camera 0.0086, VTX 0.007, FC 0.0055, antenna 0.0014, receiver 0.00055, payload 0 |
| Thrust-to-weight | 6.004 (sagged pack) against minimum 3.0 |
| Flight time | 6.187 min against 5.0 min required |
| Hover | 141.5 W, throttle 0.390, 10.7 A on the sagged pack |
| Full throttle | 27.4 A per motor; pack 115.8 A against 156.0 A continuous (120C); the site is sea-level ISA, so the I-1 two-air check is the same air |
| Weight cap | none (scout) |

### Chosen parts (all retrieved 2026-12-04)

| Part | Name | Source |
|---|---|---|
| frame (stand-in, not priced) | GEPRC GEP-MOZ7, 310 g, upper median of 2 sourced 7-in frames | https://geprc.com/product/gep-moz7-frame/ |
| motor | Hobbywing XRotor 2807 1300KV, 59 g | https://hobbywing.com/en/products/-xrotor2807 |
| propeller | HQProp 7X3.5X3V1S, 7.76 g | https://www.hqprop.com/hq-durable-prop-7x35x3v1s-2cw2ccw-poly-carbonate-p0132.html |
| pack | CNHL MiniStar 1300mAh 4S 120C, 152 g | https://chinahobbyline.com/products/cnhl-ministar-series-1300mah-14-8v-4s-120c-lipo-battery-with-xt60-plug |
| ESC | Hobbywing XRotor FPV G2 45A 4in1, 12 g | https://hobbywing.com/en/products/xrotor-fpv-g2-45a-4in1-esc |
| flight controller | Holybro Kakute H7 Mini v1.5, 5.5 g | https://docs.holybro.com/fpv-flight-controller/kakute-h7-mini/overview |
| GPS | Holybro Micro M10 GPS (w/o case), 14 g | https://holybro.com/products/micro-m10-gps |
| receiver | RadioMaster RP2 V2 ExpressLRS 2.4GHz Nano, 0.55 g | https://radiomasterrc.com/products/rp2-expresslrs-2-4ghz-nano-receiver |
| camera | RunCam Phoenix 2 Special Edition, 8.6 g | https://runcam.com/products/runcam-phoenix-2-special-edition |
| VTX | SpeedyBee TX ULTRA, 7 g | https://www.speedybee.com/speedybee-tx-ultra/ |
| antenna | HGLRC 80mm 5.8G MMCX Linear 2dBi, 1.4 g | https://www.hglrc.com/products/80mm-5-8g-mmcx-j-linear-2dbi-fpv-omni-directional-antenna-for-rc-drone |
| goggles (ground kit, not in air mass) | Skyzone SKY04L, 267 g | https://www.skyzonefpv.com/products/sky04l |

Pack choice: the 4S 1300 mAh set is the only kind that passes at 7 in (see "No 6S").

Buy quantities (`FpvBOM.buy_quantities`, review M-11): 4 x motor and 4 x propeller (one per rotor; spares not counted),
every other part x 1. The step-4 cost estimate must use these quantities.

Final-review fix wave (2026-12-05): the fpv7_scout goldens were regenerated with `scripts/regenerate_fpv_golden.py`.
No figure moved (MTOW, T/W, flight time, currents and parts are unchanged); only text changed: the T/W basis carries
the source's reading (M-9), three notes were added or extended (the calibration applied (M-2), the T/W sag basis (M-7),
and the two-air current check (I-1)), and `bom.json` gained the quantities note (M-11).

### Current limits in two airs (user decision 2026-12-05, final review I-1)

The motor max current, the ESC per-channel current and the pack limits (burst/continuous at full throttle, continuous in
hover) are checked in the worst of the stated site air and sea-level ISA air, and both must pass. Thin air unloads the
propeller, so a hot-and-high site is the best case for current. Hover, T/W and flight time stay at the stated site.

Hot-and-high check, 7-in scout at 3000 m ISA+30 (`size_fpv`, stored calibration):

| Requirement | Before the fix | After the fix |
|---|---|---|
| 5.0 min | sized: Hobbywing 2807 1300KV + HQProp 7X3.5X3V1S + CNHL MiniStar 1500mAh 6S 120C, 0.858 kg, T/W 8.28, 7.67 min, 173.0 A against 180 A at the site | refused: every 6S set fails pack C in sea-level air (220.8 A for the 1300KV + 7X3.5X3V1S drive); the 4S sets fly at most 4.88 min, short of 5.0 |
| 4.0 min (fixture) | Hobbywing 2807 1500KV, T/W 5.20 | the sea-level part set (1300KV + 7X3.5X3V1S + 1300 mAh 4S): T/W 4.089, 4.884 min, hover 181.4 W, 115.8 A full-throttle pack current (sea-level air governs) |

The 1500KV + 4S set is now refused at 157.1 A against 156.0 A in sea-level air, as at a sea-level site.

### Gate result per propeller (15 % held-out gate on maker thrust tables, FR-25)

| Propeller | Result | Worst held-out miss (thrust / power / rpm) |
|---|---|---|
| HQProp 7X3.5X3V1S | pass | 8.0 % / 6.0 % / 6.8 % (21 rows, 3 motors) |
| HQProp 7X4X3 | pass | 12.5 % / 5.0 % / 7.4 % (21 rows, 3 motors) |
| HQProp 4X4.3X3V1S | fail | 24.7 % / 24.8 % / 12.6 % (6 rows, 2 motors); fits its own rows, fails held-out by KV |
| every other catalogued 3 to 7 in HQProp | fail | no maker thrust table, so nothing to calibrate |

### Not modelled

- Wiring mass: not modelled (spec §10 plan call).
- Motor lead mass: Hobbywing "Motor Weight" (59 g / 58.7 g / 58.4 g by KV) does not say whether leads are included.
- Unpublished draws, left out of hotel power and never estimated: Holybro Kakute H7 Mini v1.5, Holybro Micro M10 GPS,
  RadioMaster RP2 V2. Hotel power is 7.72 W without them.
- ESC efficiency 0.95: the existing small-ESC class value `ESC_EFFICIENCY_SMALL` (an estimate in `catalog_variants`),
  applied to the 4-in-1 ESC. No maker publishes an efficiency curve.
- The gate compares tables at ISA sea-level air, the air the maker tables state; a hot or high site is not gated.
- Burst C (240C) is unused: no published duration, so the continuous 120C limit is the one applied.
- T/W is full throttle on the pack sagged to 3.5 V per cell (the end-of-reserve floor shared with fixed-wing), not the
  sag at the full-throttle draw; the pack limit rests on the maker's published C rating (M-7).
- Current limits use the two airs the user decision names (the stated site and sea-level ISA); colder or denser air than
  both (for example a sea-level field on a day colder than ISA, unless that day is the stated site) is not checked.
- Frame fit: the stand-in is a 7-in-class frame for a 7-in prop; prop clearance is not checked.
- Stand-in frame mass: phase 1 only. Both references are re-baselined in step 2 when the designed frame replaces the
  stand-in (§10.5).

## Declared research gaps

- Sizes 3, 4, 5, 6 in: no calibrated propeller (no maker thrust table for any catalogued prop, or held-out failure at
  4 in). Details per size in `PROPULSION_GAPS`, `src/schemas/fpv_catalog/motors.py`.
- The 4-in propeller HQProp 4X4.3X3V1S fails held-out (24.7 % thrust, 24.8 % power).
- 3-in propeller coverage is 1 compatible pair (only HQProp 3X3X4 fits the M5 motors).
- No 6S at 7 in: no 6S pack and motor set passes the continuous-C check (1800 mAh 6S: 220.8 A against 216 A).
- Unpublished draws for FC, GPS and receiver (above).
- GPS: 2 options only (`ELECTRONICS_GAPS`); HGLRC M100 PRO not counted (FR-18).
- Scout flight time has no sourced default (`MISSING_PRACTICE_DEFAULTS`).
- Freestyle at 7 in: no maker sells a 7-in freestyle build, so there is no sourced cap; a user-stated cap is required.
- Hover pack current and burst C rest on 2026-12-04 pack quotes; pack pages were not re-read (HTTP 429).
- No test-bench data: calibration uses maker data only (user decision).

`CATALOG_VERSION` used: 18. At the kit-fix merge it must be at least 19 (FR-35, final review I-2).

## User decisions

1. 2026-12-04: FPV propeller model is "Calibrate on maker data" (amends spec §10.3). Cost if wrong: calibration terms
   fitted to few tables may not hold on other props.
2. 2026-12-05: FPV step 1 is "7-inch only for now", maker data only. Cost if wrong: no 3 to 6 in quad is sizeable.
3. 2026-12-05: SKY04X PRO goggles listed at the maker's stated 267 g. Cost if wrong: ground-kit mass only, none in air mass.
4. 2026-12-05 check: EMAX E3 1507 shows $23.99 USD, matching the CSV. Cost if wrong: price text only.
5. 2026-12-05 (final review I-1): current limits are checked at the worst of the stated site and sea-level ISA standard
   air; both must pass. Cost if wrong: hot-high designs are refused or sized more heavily than a site-only check needs.

## Pre-flight rulings (controller)

- PF-1: golden digest keys on the root-qualified path. Cost if wrong: none.
- PF-2: reuse `MAX_CELL_V`, no `FPV_MAX_CELL_V`. Cost if wrong: a Li-ion cell cap would be missing.
- PF-3: use `src/units.INCH_TO_M`. Cost if wrong: a duplicate constant.
- PF-4: `fpv_components` imports no `packs`; voltage constants live in the leaf `cell_voltages.py`. Cost if wrong: an import cycle.
- PF-5: Task 4 asserts `CATALOG_VERSION > 11`, not `== 12`. Cost if wrong: the test breaks at the rebase renumber.
- PF-6: every tuple field is stored as JSON; `CommercialFrame` gains `id`. Cost if wrong: a bad table round trip.
- PF-7: catalogue tests run on fixture rows, with real-catalogue checks added in Task 7. Cost if wrong: vacuous guards.
- PF-8: branch `feat/fpv-quad` replaces `feat/fpv-quad-step1`. Cost if wrong: a branch rename.
- PF-9: `frame_stand_in` raises `FpvSizeUnavailable` for a size with no frame. Cost if wrong: a size skipped without a reason.
- PF-10: reuse `Propulsor.point_for_thrust` / `thrust_n`, not `hover_power_w` / `_hover_points` (spec §10.1 wording illustrative). Cost if wrong: hover physics duplicated against the spec's naming.
- PF-11: the 15 % gate checks thrust always and power where the maker gives current and voltage. Cost if wrong: power unchecked on thrust-only tables.
- PF-12: unproduced test helpers are local to their test files. Cost if wrong: duplicated helpers.
- PF-13: call `thrust_n` with the site fields by name. Cost if wrong: none.

## Controller rulings

- FR-1: `SIZE_CLASS_HALF_WIDTH_IN` = 0.5, a labelled definition. Cost if wrong: a prop on a class boundary lands in the wrong class.
- FR-2: Li-ion `MAX_CELL_V` 4.2 V. Cost if wrong: HV cells would be capped too low.
- FR-3: `ComponentNotFoundError` moved to a leaf, `fpv_seed` imported at top level. Cost if wrong: a seed import cycle.
- FR-4: `load_fpv_part` reads price text from the live price list like `load_catalog`. Cost if wrong: stale price text.
- FR-5: `PROPULSION_GAPS` lives in `fpv_catalog/motors.py`. Cost if wrong: gaps recorded in the wrong place.
- FR-6: reuse `schemas/assumptions.Chemistry`, drop `FpvChemistry`. Cost if wrong: two chemistry types drift.
- FR-7: every commit adding catalogue rows bumps `CATALOG_VERSION`. Cost if wrong: a stale `catalog.db` has empty `fpv_*` tables.
- FR-8: `CellPriceRow.chemistry` is validated against `Chemistry`. Cost if wrong: a bad chemistry string loads silently.
- FR-9: scout T/W 3.0 stands. Cost if wrong: a scout may carry heavier motors than needed; the user can state a lower value.
- FR-10: a 3.5-in quad is class 4. Cost if wrong: a 3.5-in frame is counted in the wrong size.
- FR-11: every build on the cited maker freestyle listing in the class counts toward the cap, sold-out included. Cost if wrong: a cap set from the wrong build set.
- FR-12: a frame stating a prop range belongs to the smallest prop stated (MOZ7 is class 7). Cost if wrong: a frame counted in the wrong class.
- FR-13: a build counts toward the freestyle cap only if its maker page does not call it cinematic or long-range. Cost if wrong: caps loosen or tighten with the wrong builds.
- FR-14: a prop family is maker + material + series. Superseded for the gate unit by FR-25. Cost if wrong: none now.
- FR-15: hub/shaft fit is a hard pairing rule (T-mount on T-mount, M5 on M5). Cost if wrong: an unflyable pairing is offered.
- FR-16: Hobbywing "HQ7x3.5x3" maps to HQProp 7X3.5X3V1S, with interpretation rules in the research doc. Cost if wrong: the wrong prop mass or table is used.
- FR-17: EMAX and CNHL prices kept, USD evidenced per row. Cost if wrong: prices off by a currency factor.
- FR-18: HGLRC M100 PRO not counted as M10 class; a gps gap is declared. Cost if wrong: gps option count off by one.
- FR-19: TX ULTRA max-level draw is 12 V x 560 mA; unpublished draws stay unknown and are reported. Cost if wrong: hotel power slightly low.
- FR-20: SKY04X PRO stays 267 g bare from the maker figure. Cost if wrong: ground-kit mass only.
- FR-21: superseded by FR-22 (its premise was wrong). Cost if wrong: none.
- FR-22: a per-table top tip-Mach ceiling only for tables that fail at the polar top; fixed-wing tables stay byte-identical. Limited to FPV tables by FR-36. Cost if wrong: that prop's table covers a smaller rpm range.
- FR-23: BEMT table pins at 6 significant digits. Cost if wrong: a real drift below 1e-6 goes unseen.
- FR-24: calibrate on maker data: drive terms, per-family correction held out within 15 %, a separate FPV density axis, FPV families only. Cost if wrong: calibration fitted on thin data.
- FR-25: calibrate per propeller, held out by motor/KV, offered only with maker tables from at least 2 motors (`MIN_MOTORS_FOR_HOLD_OUT`) and held-out within 15 %. Cost if wrong: a good prop is withheld or a poor one offered.
- FR-26: separate FPV density axis to 5000 m ISA; fixed-wing tables unchanged. Cost if wrong: low-Re hover lies outside the table.
- FR-27: sourced rpm on thrust rows and a log-rpm fit; fit bounds 0.5 to 2.5. Cost if wrong: tip-Mach checks use a wrong rpm.
- FR-28: step-1 scope is 7 in; `fpv5_free` dropped. Cost if wrong: no 5-in reference exists in step 1.
- FR-29: the 59.5 A row at the motor's rated max is gated; gamma 0.956 accepted; the 180 s re-fit test accepted. Cost if wrong: a slow test or a loose fit.
- FR-30: pack current is the true battery current (motor power over ESC efficiency plus hotel, over pack voltage); burst C used only with a published duration. Cost if wrong: pack limits wrongly pass or fail.
- FR-31: hub, calibration and table checks run before the air rule. Cost if wrong: a less informative refusal reason.
- FR-32: hover pack current uses the sagged voltage. Cost if wrong: hover current slightly low.
- FR-33: under auto, freestyle compares sizes by the same objective as within a size. Cost if wrong: a different size is picked.
- FR-34: the fixed-wing identity test compares sizing/BOM to the existing goldens, excluding `cost.json`. Cost if wrong: a price move fails the test, or a real change slips through.
- FR-35 (final review I-2): the merged `CATALOG_VERSION` is at least 19. Cost if wrong: a stale v14 `catalog.db` skips the reseed.
- FR-36 (final review M-1, M-9, M-10): the FR-22 ceiling is FPV-only (a capped table off the FPV grid is stale); the scout T/W basis states "slow aerial photography rigs, >3:1"; FR-25 reads "tables from at least 2 motors". Cost if wrong: none for current fixed-wing props (all 132 build uncapped).

## Suite results (2026-12-05, HEAD dab87dd plus this notes file)

- Host: 3103 passed, 32 skipped (Docker-marked tests skip on the host), 39 min 41 s.
- Docker (`isr-forge:latest`, `/app` mounted): 3135 passed, 1 skipped, 1 h 19 min 42 s.
- Docker pipeline run of `fpv7_scout` (`PYTHONPATH=/app`, the image's own `src` copy is stale): writes `bom.json`,
  `requirements.json`, `run_summary.json`, `sizing.json`; MTOW 0.77809 kg, T/W 6.004, 6.187 min, HQProp 7X3.5X3V1S and
  CNHL MiniStar 1300mAh 4S, equal to the goldens.

## Suite results after the final-review fix wave (2026-12-05, HEAD a2c7db2)

- Host: 3113 passed, 32 skipped, 0 failed, 39 min 37 s.
- Docker (`isr-forge:latest`, `/app` mounted): 3145 passed, 1 skipped, 0 failed, 1 h 19 min 17 s.

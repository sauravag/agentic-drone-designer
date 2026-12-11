# Later-queue re-baseline notes

One line per golden, pinned value or reference figure that moves, with the reason.

- G3: sizing goldens gain `power_module_gap` (structured field, no value moved). Files: `tests/data/golden/propulsion_matching/{g1,g2,g3}/sizing.json` (g1, g2: null; g3: "hv_bus", because g3's avionics notes hold the HV bus note "no COTS power module covers the 210 V bus", which is exactly what the legacy derivation from note text gives). `FIXED_WING_GOLDEN_DIGEST` updated.
- F (Task 5): g1 worked example (`docs/research/2026-12-02-g1-cost-worked-example.md`) moves from $11,617.54 - $18,996.80 with 8 lines not priced to $11,744.22 - $19,201.45 with 5: new sourced price rows for the 2S motor, BMS and XT90 (retrieved 2026-12-10). The ESC stays "no estimate" (no sourced 60-90 A airplane ESC at 2S).
- D (Task 7, K-36, ruling L-2): `g1/sizing.json` + `g1/layout.json`. The live matched G1's kit/mass closure now settles as a plain kit ("kit") in 4 passes, where before it was "kit (cycle-resolved; model breakdown)" in 3. In a pass where the first root in OD order was refused at the pin/bolt station, the selector now builds the next, lighter-valid root. MTOW goes from 4.278 to 4.055 kg, empty mass from 1.837 to 1.614 kg, span from 2.029 to 1.976 m, wing area from 0.3432 to 0.3253 m2 and the built pod from 163.8 x 893 to 162.6 x 877 mm. The pack changes from 2S16P to 4S8P (1.441 kg, 288 Wh either way), and with it the matched powertrain: the cruise motor goes from Outrunner 2212-1713KV to 2212-966KV and the cruise ESC from ESC 60A 2S to ESC 30A 4S.
- D (Task 7, K-36, ruling L-2): `g1_kit/kit.json` changes from `no_kit` (the OD-first 12x10 root was refused at WR-01, pin/bolt edge distance e/d 2.43 < 2.5) to a full kit on the 14x12 root, which passes the whole chain (no D-box).
- D (Task 7): `test_fpv_isolation::test_fixed_wing_run_outputs_match_the_goldens` now pins the run's battery, cruise motor and ESC against the g1 sizing golden's propulsion match, and the other BOM lines against the saved flight-control G1 design (which keeps its 2S set). `FIXED_WING_GOLDEN_DIGEST` is updated.
- D (Tasks 7-8 fix round 1, ruling L-6, accepted by L-8): `g1/sizing.json` and `g1/layout.json` move again. The pod search now takes the kit's strict root (14x12 with a 16 mm socket and its overwrap) for the wing-box floor, not the lenient 12x10, so the built pod widens from 162.6 to 163.8 mm (its pre-K-36 width) and the pod length goes from 877.3 to 877.6 mm. MTOW goes from 4.0554 to 4.0614 kg (+6 g), span from 1.9759 to 1.9774 m and empty mass from 1.6144 to 1.6204 kg. The pack and powertrain are unchanged (4S8P, 2212-966KV, ESC 30A 4S). `FIXED_WING_GOLDEN_DIGEST` is updated.
- C (Task 10, ruling L-9): catalogue 19 -> 20 with the sourced QX-MOTOR QAA2814-430KV / -600KV cruise motors, which compete in every design (user decision). No reference re-matched onto them: every golden (propulsion_matching g1/g1_kit/g2/g3, kit designs) and `FIXED_WING_GOLDEN_DIGEST` are unchanged, and a fresh `size_aircraft` of each reference keeps its motor (g1 2212, g2/g2_vtail 5025, g3 AX-40, g1_vtail/g1_epp_hand 2212, g1_hand 2814). The Task 9 reproduction (g1 at 4 h, auto) now closes as series hybrid on the QAA2814-430KV, MTOW 2.936 kg (genset still at 700 W/kg until Task 11).
- C (Task 11): g3: genset booked from the catalogue rows instead of the unsourced 700 W/kg; MTOW 298.145 -> 289.251 kg. `g3/sizing.json` + `g3/layout.json` and `tests/data/avionics_baseline.json` (G3 row) move: generator 19.968 -> 18.070 kg (interpolant at 1.15 x 11.89 kW between the 10 kW / 15.5 kg and 15 kW / 19 kg rows; 700 W/kg booked 1.15 x 12.15 kW), empty mass 148.162 -> 143.221 kg, fuel 76.27 -> 74.56 kg, generator power 12154 -> 11888 W, the booked buffer pack moves from LiPo pouch 5Ah 25C 50S9P (53.71 kg; matched cell 1.3Ah 50C) to LiPo pouch 2.2Ah 25C 49S20P (51.47 kg; matched cell 2.2Ah 25C), lighter at the lower MTOW, and the lift ESC from ESC 160A 250V (1.01 kg) to ESC 120A 250V (0.76 kg), so vtol_system goes from 37.84 to 36.84 kg and the matched propulsion_mass_kg from 47.2 to 46.2 kg. Cruise motor unchanged (AX-40-25KV). Hotel-load genset cost: the interpolant's local slope at the booked genset power (ruling L-11, Task 11 fix round; the rows' least-squares slope, 0.990 g/W, only on sizing pass 0, which has no operating point) where 700 W/kg was; the fix round moved no golden (g3 MTOW 289.251 kg either way). `FIXED_WING_GOLDEN_DIGEST` is updated. G1/G2 (electric) do not move.
- C (Task 11): the g1 4 h auto hybrid (Task 10) still closes with the genset booked from the rows: the genset is floored at the smallest row (0.35 kW, 1.6 kg) instead of 0.132 kg, so MTOW goes from 2.936 to 5.207 kg and the cruise motor re-matches from QAA2814-430KV to QAA2814-600KV (ESC 20A -> 30A 6S, 10x10 -> 10x8 in prop). Not a pinned reference. Caveat: this closure rests on the ESTIMATED "2-stroke genset 0.35 kW" catalogue row (its 6S regulated variant); Task 9 found no real genset of 1 kW or less, so it has no real counterpart. The motor side is sourced.
- C (Tasks 9-11 review spot-check): g1_vtail, g1_epp_hand and g1_hand keep their motors and MTOW across Tasks 10-11. A fresh `size_aircraft` at 148b189 (before the QAA2814 rows) and at the Task 11 fix round gives the same: g1_vtail Outrunner 2212-966KV 5.0439 kg, g1_epp_hand Outrunner 2212-966KV 3.5632 kg, g1_hand Outrunner 2814-1342KV 6.9318 kg (also g1 2212-1713KV 4.2779 kg, g2 and g2_vtail 5025-203KV unchanged; standalone sizing, not the kit-closed golden run).
- F (Task 5, ruling L-12): `tests/test_cost_rules.py::test_repo_prices_reference_pack_assemblies` pin for the 30 A 4S Li-ion pack moves from comparables [30.0] to [30.0, 100.0] and range 43.125 - 143.75 x 1.25 = 179.6875: the new Batteryspace 100 A BMS row legitimately meets the existing key. The 40 A 4S case (g1_vtail) moves from no match to that one row, for the same reason.
- A (Task 12, rulings L-13, L-14): the kit-structure sizing model (`sizing.kit_structure`) re-sizes the closure's
  first pass for EPP (foam) kit designs only. It books:
  - the kit's pod floor;
  - the plywood pod at 1.45 kg/m2, derived by `scripts/derive_kit_pod_density.py` (master 7cea206: mean 1.4480);
  - the R13 stock tail boom;
  - glue on the EPP structure.
  Built-up kits keep the generic model and do not move. Their closures (g1, g1_vtail, g1_hand: sizing, BOM, built
  ledger, pod, passes) are identical to 505f7d6, except that the budget note now reads "12 closure passes + 1 CAD
  re-size ... = 2028 sizings" (was "8 ... = 1404", L-14). Their goldens are unchanged. `closure.MAX_BUILT_PASSES`
  goes from 8 to 12 (L-14: a monotone, shrinking sequence still settling).
- A (Task 13, user decision 2026-12-10): the g1_epp_hand example flies the NextVision NightHawk2-UZ (0.32 kg, 6 W,
  payload_catalog) instead of the Raptor (0.64 kg, 7 W).

  | g1_epp_hand | Before (Raptor, generic model) | After (NightHawk2-UZ, kit model) |
  |---|---|---|
  | Sized | 3.5632 kg | 3.8613 kg |
  | As built | 3.9700 kg | 3.8613 kg |
  | Gap | +11.4 % | +0.0 % |
  | Passes | 5 (cycle-resolved) | 11 (settled on its kit) |
  | Pod | 165.6 mm | 166.7 mm |
  | Stall at as-built mass | 8.80 m/s | 8.33 m/s |
  | Reserve at as-built mass | 16.1 % (gate FAIL) | 20.3 % (gate PASS) |

  After the change, the first pass is 3.460 kg on a 132.5 mm kit-model pod.
- A (Tasks 12-13), test moves:
  - `test_as_built_closure::test_epp_hand_resolves_to_the_state_closest_to_its_as_built_mass` is replaced by
    `test_epp_hand_settles_on_its_kit` (3.8613 kg, 11 passes, pod 166.7 mm).
  - In `test_reference_agreement`, g1_epp_hand moves from CYCLE_RESOLVED_CASES to SETTLED_KIT_CASES.
  - These keep their Raptor pins, unchanged, on the test input `tests.reference_designs.RAPTOR_EPP_HAND`:
    `test_as_built_gate`'s gearless row (now "raptor_epp_hand", +14.3 %, stall-cap FAIL), the `test_epp_performance`
    speed pins, and the Raptor datasheet-booking tests in `test_payload_booking`.
  - `test_as_built_limits` keeps 3.563 / 4.072 kg as synthetic inputs.
  - `test_built_payload` books the NightHawk2-UZ row (0.32 kg).
- A (Task 13b, ruling L-16, Tasks 12-13 review M1): `kit_structure.KIT_POD_AREAL_DENSITY_KG_M2` goes from 1.45 to
  1.50 kg/m2. The model books EPP pods only (L-13), so `scripts/derive_kit_pod_density.py` now derives the constant
  from the EPP kit pod alone (g1_epp_hand) rather than the mean of g1, g1_vtail, g1_hand and g1_epp_hand. It measures
  1.5042 at 1.45 and 1.5042 again at 1.50, so 1.50 is self-consistent. g1_epp_hand's first pass moves from 3.460 to
  3.486 kg (kit-model pod 132.5 mm, unchanged). Its settled MTOW moves from 3.861328 to 3.861356 kg (+0.03 g;
  `test_epp_hand_settles_on_its_kit` re-pinned to 3.86136), with 11 passes, pod 166.7 mm, sized = as built. No golden
  moves. Built-up designs do not use the constant.
- A (Task 13b, Tasks 12-13 review I1): an EPP kit design's structure note states its whole budget, "(12 closure
  passes + 1 kit-model re-size + 1 CAD re-size) x 156 sizings each = 2184 sizings". Built-up designs keep 2028.
- A (Task 13b, Tasks 12-13 review M6): the NightHawk reference (g1_epp_hand) has two settled pack/match states of
  the matched loop, depending on where sizing starts. Both are older than Task 12 and unchanged since 505f7d6:
  - sized on the model: 3S4P Li-ion 18650 at 2.3238 kg;
  - sized on frozen EPP kit items: 2S4P Li-ion 21700 at 2.3574 kg (cruise propulsion 0.100 against 0.060 kg,
    wiring 0.237 against 0.204 kg; wing, tail and blocks identical).
  The reference's 11-pass result may depend on its path. Later queue: find why the matched loop has two settled
  pack states for one mission, and whether the closure should pick between them.
- Tasks 12-13 review failures 1-7 (Task 13b), stale pins with their reasons:
  - Task 7 (K-36, L-2/L-8): g1 settles on its kit in 4 passes (4.0614 kg), so
    `test_g1_resolves_its_kit_cycle_to_the_kit` becomes `test_g1_settles_on_its_kit`.
    `test_entry_points_agree_on_mtow` pins the "kit" label, and g1 moves to the settled cases of
    `test_reference_agreement`. `CYCLE_RESOLVED_CASES` and its live test are removed: no reference is cycle-resolved
    any more, and resolve_cycle's closest-to-as-built rule is pinned on synthetic states (review I2).
  - Task 7: g1_kit builds a full kit, so `test_kit_refusal_is_no_kit_not_an_exception` and the evaluate cache test run
    on a new input, `tests.reference_designs.G1_KIT_REFUSED` (G1 at 1 h, 3.238 kg; its WR-01 wing bolt gives e/d
    2.38 < 2.5).
  - Task 7: `test_an_agent_run_of_g1_converges_with_the_agreement_warning` labels g1's closure cycle-resolved, to keep
    the K-64 warning path under test (a settled kit at -3.1 % fails the ±3 % gate, as it should).
  - Task 5 (5e8be54): `test_g1_wire_metres_and_connectors` pins the XT90 as priced.
  - Task 11 (bec8198, L-10): `test_g3_hv_connectors_grouped_by_rating` pins the 49S20P classes, with the battery
    feed at 230 A (priced, SB350) and the lift feeds at 74 A (were 237 / 76 A on 50S9P).
- Three more Task 7 stale pins (K-36, L-2/L-8), outside the review's 8 and failing at d9f3a60 too, found in Task 13b's
  verification run:
  - `test_cad_rerun::test_size_from_cad_keeps_a_cycle_resolved_label` and `::test_cycle_resolved_designs_skip_the_rerun`
    needed a cycle-resolved g1. They now run on g1's closure labelled cycle-resolved (`_cycle_resolved`).
  - `test_fabrication_kit::test_tractor_kit_unchanged_after_generalisation` pins g1_kit's golden kit as
    {"parts", "tubes"} (was {"no_kit"}). The golden itself was regenerated at L-2.
- C (Task 11, found at Task 13b, Tasks 12-13 review failure 8): the 6 h Group 2 VTOL ISR mission (`SRS_PROMPT`, 3.5 kg
  EO/IR, series hybrid) no longer fits Group 2. Its genset is booked at 1.15 x 705 W = 811 W: 2.716 kg from the rows,
  against 1.040 kg at 700 W/kg. The design spirals from 21.06 to 25.96 kg (battery 3.04 -> 4.10 kg, wing
  2.60 -> 3.21 kg), past the 24.95 kg Group 2 line, so the agent run goes from converged (6.4 s) to not converged.
  The closure explorer then spends its 55 s `CLOSURE_BUDGET_S`, about 67 s in all. A sizing costs the same as before
  (~3.3 s each); the time is the explorer's budget.
  `test_ui::test_assumptions_panel_shows_defaults_and_applies_to_description_runs` (AppTest 60 s) now runs a 4 h variant that still closes (23.98 kg, 7.3 s), and
  `test_app_designs_from_a_description_when_claude_is_configured` keeps the 6 h prompt (67 s, within its 180 s; it
  accepts "Does not pass").
- Task 13c (real small gensets; catalogue 20 -> 21). Real gensets of 3 kW or less replace the estimate rows: LaunchPoint
  HPS015 (1250 W, 3.26 kg, 28 V and 50 V rows), Foxtech NOVA-2000 (1800 W, 4.0 kg, 49 V) and Gimbaluav FD-2000W
  (1800 W, 4.5 kg, 48 V), plus three mass-only anchors (Loweheiser HYBGEN 32, Foxtech NOVA-2400, Foxtech Halo-2000;
  the Halo-2000 was dropped at the final review, M8: its "Rated Power KW 1.8" is not stated as continuous).
  The estimate rows of 0.35-3 kW are retired; the curve is the lightest genset delivering at least each power
  (docs/research/2026-12-10-hybrid-small-parts.md, section (c)). No real genset under 1250 W was found, so every
  smaller need books 3.26 kg. Moves (size_as_built, before -> after):
  - 6 h SRS VTOL hybrid (`SRS_DRAFT`): 25.271 -> 26.537 kg, Group 3 both; genset 2.698 -> 3.260 kg (BOM: estimated
    1.0 kW 12S -> HPS015 50V). Still past the 24.95 kg Group 2 line, so the assumptions-panel UI test stays at 4 h.
  - 4 h SRS variant (that UI test): 23.817 -> 24.671 kg, Group 2 (0.28 kg under the line); the test still passes.
  - g1 at 4 h, auto: 5.207 -> 7.939 kg, still closes as series hybrid; cruise motor QAA2814-600KV -> Outrunner
    3520-376KV (the cruise point outgrows 433 W). `test_g1_class_hybrid_fallback_matches_a_powertrain` re-pinned.
    Its BOM genset is the 4 kW 6S ESTIMATE row (7.0 kg) against a sized 3.26 kg: no real genset's voltage sits in a
    6S window (see the Task 13c report's concern).
  - g2 at 8 h, auto: 13.664 -> 16.681 kg (same 6S BOM-genset gap: 4 kW 6S estimate, 7.0 kg).
  - g3: 289.251 kg unchanged (its 11.9 kW genset lies on the estimate rows above 3 kW). The pass-0 marginal slope
    moves 0.99 -> 0.975 g/W and the settled design does not move. No golden moved (propulsion_matching snapshots,
    layout goldens and FIXED_WING_GOLDEN_DIGEST all unchanged).
  - `test_database::test_generator_pick_without_window_is_the_base_row` becomes `..._is_the_lightest_row`: without
    a bus window the lightest genset can now be a sourced row with its stated voltage (HPS015 at 300-800 W).
- Task 13c round 2 (ruling L-17): matched sizing passes book the genset the BOM picks for the matched bus
  (`genset_mass.matched_genset`: the lightest catalogue row with SAFETY_MARGIN x the generator power and its output in
  the bus window, the matcher's own rule). The curve books only pass 0. An estimate genset in the BOM is named in the
  run's warnings. Moves (size_as_built, Task 13c round 1 -> round 2):
  - g3: 289.251 -> 296.689 kg (genset 18.070 curve -> 19.000, the Rotary 15 kW 48S estimate the BOM already carried;
    battery 51.466 -> 53.710 kg, fuel 74.564 -> 76.138 kg, generator power 11888 -> 12112 W). The g3 sizing and layout
    goldens were regenerated (`scripts/regenerate_layout_golden.py`; only these two files moved) and
    FIXED_WING_GOLDEN_DIGEST recomputed.
  - g1 at 4 h, auto: 7.939 -> 13.971 kg, Group 1 -> 2. It still closes, on the 6S bus with the 4 kW 6S ESTIMATE genset
    (7.0 kg, was booked at 3.26 kg). `test_g1_class_hybrid_fallback_matches_a_powertrain` re-pinned (6S, 7.0 kg).
  - g2 at 8 h, auto: 16.681 -> 18.846 kg, Group 2. It now books and carries the LaunchPoint HPS015 28V (3.26 kg).
  - 6 h SRS: 26.537 kg, Group 3, unchanged (its BOM genset, the HPS015 50V, already matched the curve floor).
  - 4 h SRS: 24.671 kg, Group 2, unchanged.
  - The 3 agent tests that need the SRS mission to converge (`test_agent::test_hybrid_reserve_gate_forces_one_critic_iteration`,
    `test_agent::test_critic_and_report_outages_fall_back_to_rules_and_template`,
    `test_agent_service::test_description_with_an_llm_parses_iterates_and_reports`) have failed since Task 11
    because the 6 h mission sizes past Group 2. They now run `agent_fakes.SRS_CLOSING_DRAFT`, the SRS mission at 3 h:
    24.077 kg, and 24.263 kg at the critic's 15 % reserve, Group 2 both times.
  - `test_agent_propulsion::test_run_design_threads_custom_assumptions`: its size_aircraft spy had a stale 4-argument
    signature; the closure passes 5 since Task 12 added the kit structure. The spy now forwards the trailing
    arguments.
  - `tests/data/avionics_baseline.json` G3 entry regenerated (`scripts/regenerate_avionics_baseline.py`): MTOW
    289.251 -> 296.689 kg, same reason as the g3 golden. G1 and G2 are unchanged.
  - Hotel-load pricing in matched passes (L-17, superseding L-11 there): the booked genset is the BOM's catalogue
    part, which one more watt does not grow, so a matched pass prices a watt's fuel side only. Pass 0 keeps the
    curve's least-squares slope. `genset_slope_kg_per_w` is removed; no reference moved for this.
- Task 13c round 3 (ruling L-19): the hybrid bus choice weighs the genset each bus carries. Every feasible bus's set
  is ranked with the in-window genset the BOM would pick for it, at the set's own generator power
  (GENERATOR_MARGIN x (cruise-speed power + hotel)). At equal total mass a sourced genset ranks before an estimate.
  A bus whose window holds no genset for its set is left out, and when every bus is left out the match says so. One
  preference (lightest, then sourced before estimate; `matcher.genset_preference`) now drives the BOM pick, sizing's
  `matched_genset` and the bus ranking, so the sized genset stays equal to the BOM's. Moves (size_as_built, round 2 ->
  round 3):
  - g1 at 4 h, auto: 13.971 -> 8.010 kg, Group 2 -> 1. The bus moves from 6S (EFI 4 kW 6S ESTIMATE, 7.0 kg) to 7S
    (LaunchPoint HPS015 28V, sourced, 3.26 kg). `test_g1_class_hybrid_fallback_matches_a_powertrain` re-pinned (7S,
    3.26 kg).
  - g2 at 8 h, auto: 18.846 -> 16.750 kg, Group 2 (HPS015 28V on a lighter bus/set).
  - 6 h SRS 26.537 kg (Group 3), 4 h SRS 24.671 kg, 3 h SRS 24.077 / 24.263 kg and g3 296.689 kg: unchanged.
  - No golden, digest or avionics baseline moved (both regeneration scripts re-run; no file changed).
- Task 13c fix round 1 (review tasks-13b-13c-review.md):
  - I1: `test_agent_e2e::test_agent_designs_the_srs_example_end_to_end` (Docker only) asserted that the 6 h SRS
    mission converges as Group 2. That has been false since Task 11 (26.537 kg, Group 3). The test now runs the
    closing 3 h variant: `SRS_CLOSING_PROMPT` for a live LLM, `SRS_CLOSING_DRAFT` when scripted. It pins endurance
    3.0 h and keeps Group 2 and the reserve-gate iteration.
  - M1: the assumptions-panel UI test runs `SRS_CLOSING_DRAFT`. Its own 4 h variant sat 39 g under the Group 2 line
    at the critic's 15 % reserve (24.911 kg), not 0.28 kg as the old comment said (that was the 10 % figure).
  - M5: `test_genset_mass::test_the_6_h_srs_mission_honestly_sizes_as_group_3` pins 26.537 kg, Group 3.
  - No reference moved in this round.

## Tasks 14-15: final re-baseline (2026-12-11)

How the numbers were produced: the Docker image was rebuilt from this branch first (`docker build -t isr-forge:latest
.`, build cache). Every reference ran through `python -m src.main --spec` with SITL on (`isr-forge:latest`,
`-e PYTHONPATH=/app`); the specs are `CASES[name].model_dump_json()`, plus g1_vtail at 2.5 h, g1 at 4 h on auto
propulsion and the SRS mission at 3 h (`to_requirements(SRS_CLOSING_DRAFT)`). Specs, logs and run folders sit in the
gitignored `outputs/t15/` (logs `outputs/t15/logs/<name>.log`). g1_epp_hand ran at 98191d5; the others ran at
1947fb7. Neither commit changes an electric reference's sizing, and 98191d5 moves no hybrid reference (checked).

As-built gap = as-built / sized MTOW − 1. Pods are D × L in mm. "Before" is the kit-fix Step 3 Docker table
(docs/superpowers/plans/2026-12-02-kit-fix-rebaseline-notes.md).

| Design | MTOW kg (group), before → after | Pack | Pod sized → built | Kit | As-built kg (gap; gate) | Closure passes | SM | Run / SITL roll, pitch: overshoot / settling (attempts) |
|---|---|---|---|---|---|---|---|---|
| g1 | 4.278 → **4.061** (G1) | 18650 high-drain 2.5Ah 4S8P | 137.1 → 163.8 × 877.5 | built 0.871 kg | 4.081 (+0.5 %; pass) | 4 (kit) | 0.111 | converged; pass, 7.9 % / 2.72 s, 7.3 % / 2.52 s (2) |
| g1_vtail | 5.044 → **4.857** (G1) | 18650 power 3.0Ah 4S8P | 145.1 → 170.4 × 931.4 | built 1.071 kg | 4.868 (+0.4 %; pass) | 4 (kit) | 0.095 | converged; pass, 8.5 % / 2.84 s, 9.2 % / 2.56 s (2) |
| g1_hand | 6.932 → **7.001** (G1) | 21700 power 4.2Ah 3S9P | 152.3 → 191.7 × 1052.1 | built 3.055 kg | 7.001 (+0.0 %; pass) | 6 (kit) | 0.110 | converged; pass, 5.9 % / 2.36 s, 6.9 % / 2.32 s (1) |
| g1_epp_hand | 3.563 (Raptor) → **3.861** (NightHawk2-UZ, G1) | 21700 power 4.2Ah 4S3P | 107.6 → 166.7 × 862.9 | built 2.097 kg | 4.017 (**+4.0 %; gate FAILS**, first CAD kept) | 11 (kit) | 0.091 | **not converged (accepted known result, L-20)**; no SITL (needs a converged design); exit 1 |
| g2 | 25.107 → 25.107 (G3) | 18650 high-drain 2.5Ah 12S20P | — → 266.8 × 1610.5 | none (Group 3) | 25.070 (−0.1 %; not gated) | 1 (model) | 0.110 | converged; pass, 10.8 % / 2.72 s, 8.5 % / 2.88 s (1) |
| g2_vtail | 27.619 → 27.619 (G3) | 18650 power 3.0Ah 12S19P | — → 277.9 × 1662.5 | none (Group 3) | 27.579 (−0.1 %; not gated) | 1 (model) | 0.104 | converged; pass, 9.6 % / 2.88 s, 8.3 % / 2.76 s (1) |
| g3 | 298.145 → **296.689** sized at defaults; 334.867 at the last critic iteration (G3) | LiPo pouch 16Ah 15C 48S3P (last iteration), genset Heavy-fuel 20 kW 48S (estimate) | — → 574.0 × 4192.1 | none (Group 3) | 334.883 (not gated) | 1 | 0.122 | **not converged (known T7-1 L/D stop)**: VSPAERO L/D 19.6 vs sizing 15.8 (+24 %), then 19.7 vs 15.3 (+29 %) after 1 critic iteration; no SITL; exit 1 |
| g1_vtail 2.5 h (item E) | **5.788** (G1) | 21700 power 4.2Ah 3S10P | 157.8 → 182.1 × 987.5 | built 1.257 kg (1 CAD re-run) | 5.824 (+0.8 %; pass) | 5 (kit) | 0.110 | converged; pass, 8.9 % / 2.88 s, 8.4 % / 2.40 s (2) |
| g1 4 h, auto | **8.241** at the last iteration (G1), series hybrid | LiPo pouch 1.3Ah 50C 7S1P, LaunchPoint HPS015 28V (sourced) | — → 326.0 × 1277.6 | none (F-05U: fuel-tank opening leaves a sliver of former) | 8.269 (not gated) | 1 (model) | 0.110 | **not converged**: iteration 0 the CAD could not pack the pod (critic: fuselage length ×1.15); then L/D −22 % (VSPAERO 15.6 vs sizing 20.1; CD0 0.0266 vs 0.0165, parasite drag of the 326 mm genset pod); no SITL; exit 1 |
| SRS 3 h | **24.263** (G2) after 1 critic iteration (reserve 15 %) | LiPo pouch 1.3Ah 50C 12S10P, LaunchPoint HPS015 50V (sourced) | — → 456.4 × 1592.3 | none (WR-01 wing bolt) | 24.283 (not gated) | 1 (model) | 0.096 | converged; pass, 10.7 % / 3.00 s, 8.9 % / 2.84 s (1) |

Known results, accepted:
- g1_epp_hand (user decision, ruling L-20; the ±3 % tolerance unchanged): the host closure books the kit at
  DEFAULT_WING_STATION 0.30, but the tail-heavy NightHawk EPP design balances in CAD only at 0.50 (SM −0.249 at
  0.30). At 0.50 the boom is 66 g heavier (the tail follows the wing), and the routed wiring is 35 g heavier (the
  pusher pair and the tail signal runs are 0.17 m longer; the estimate puts the battery node at sizing's CG). The
  CAD re-size then wanted 0.55, where the 88 mm spar overwrap does not fit between wing-box plates 58 mm apart, so
  the first CAD (4.017 kg) is kept (K-60). A scratch prototype that builds the host kit at 0.50 still fails (+4.3 %):
  the host kit refuses at the aft station on some passes and the closure turns cycle-resolved. Later queue: let the
  kit build at aft stations (plate spacing/overwrap, B), then a host balance-station estimate (A), or balance with
  the pack (D). The gate reports the gap honestly; `test_as_built_gate` pins the measured row (3.861 → 4.017 kg).
- g3: the known T7-1 L/D stop, as at every earlier re-baseline.
- g1 at 4 h on auto: before this branch it did not close at sizing at all (Task 9 reproduction). It now sizes as a
  series hybrid on the real HPS015 genset (L-19), then stops at the L/D gate: sizing's parasite drag does not see
  the 326 mm pod the genset and fuel tank need. Reported, not fixed (a sizing drag-model item for the later queue).
  The kit refuses (F-05U, fuel-tank former sliver).

Before → after reasons: g1 (K-36, L-2/L-8: 4S8P, 2212-966KV); g1_vtail and g1_hand (K-36 lighter roots); g1_epp_hand
(Tasks 12-13: NightHawk2-UZ, EPP kit model); g3 (Task 11 / L-17: genset from the catalogue, the BOM's 19.0 kg
estimate genset). g2 and g2_vtail do not move. Item E: g1_vtail at 2.5 h passes SITL (trim 51 %).

### Explorer budgets (rulings L-8, L-14; cold process, idle host, three runs each)

- REQ_FAILED closure search, up to the chosen option's kit closure: 37.4 / 37.0 / 37.6 s, 8 levers, none cut (the
  closure adds 8.8-8.9 s outside the budget).
- The kit-eligible failing G1 design (`test_explorer_budget`'s input, G1 electric 5 h held to Group 1; G1 at 4 h closes
  since the QAA2814 rows): 54.1 / 54.4 / 54.2 s on the host, 59.0 s in Docker, where 55 s cut `liion_max_c_rate`. Its
  levers' G1 sizings run the K-36 pod search (the slowdown L-8 carried), so `CLOSURE_BUDGET_S` went from 55 to 72 s
  (1.32x the host figure; 95a931a), then to 77 s under ruling L-21, which holds the K-22 >= 1.3x rule against the worst
  environment measured, Docker (1.31x 59.0 s; d3e6707, final review I1).
- g1 improvement ranking: 6.6 / 6.6 / 6.6 s (16.7-16.9 s with the kit closure).
- g1_epp_hand improvement ranking (the EPP case): 13.0 / 13.1 / 13.1 s with no budget. Under 10 s it stopped at 10.3 s
  and cut `liion_max_c_rate`, so `IMPROVEMENT_BUDGET_S` goes from 10 to 18 s (1.37x, the K-22 ≥1.3x rule; 1947fb7).
  Its two tried kit closures run outside the budget, ~140 s each (291-294 s in all).
- EPP worst case, a kit-closed lever search (RAPTOR_EPP_HAND fails only as built): the search ran 63.6 s against its
  55 s budget (one kit closure in flight), cut 2 of 7 levers, 74.5 s in all (measured at 55 s; at 72 s the search may
  run 17 s longer).

### Moves in Tasks 14-15 (with reasons)

- 98191d5: `matching._set_generator_w` takes `context.generator_w` when the pass gives it (the power the BOM and
  sizing's `matched_genset` pick at); the ranking had used the set's own estimate (g3: 11902 against 12112 W), so it
  could pick a bus whose window holds no genset at the booked power. No reference moved.
- e2f3a8d (L-5): the g1 cost worked example prices the closed g1 (4.0614 kg, 4S8P), excl. airframe: $11,677.33 -
  $19,216.02, 4 lines not priced (was the standalone 2S16P g1, $11,744.22 - $19,201.45, 5). The ESC 30A 4S is priced
  from comparables; no part is newly unpriced.
- 1947fb7: `IMPROVEMENT_BUDGET_S` 10 -> 18 s (above).
- 4c2ca49: an auto-propulsion failure names both powertrains' reasons (the hybrid can now fail on a mass limit; the
  message had dropped the electric design's own mass). The 7.5 m/s hand-launch cap test input moves to 8.0 m/s.
- 1ebc123, stale pins found by the Task 15 full suite (each failing since a branch commit; all pass at master
  7cea206):
  - g3 HV classes 230/74 -> 235/75 A (L-17);
  - g3 matched passes 8 -> 9 (bec8198);
  - motor sizes keyed without rated power (L-9);
  - FPV price rows may name fixed-wing cruise motors (cb90fda);
  - g1_epp_hand pin 65 -> 55 % chord, 37.73 N (NightHawk);
  - the pipeline warning text for a settled kit (K-36);
  - the 10 km ceiling refuses at the genset, not a propeller (L-17);
  - the explorer's kit-eligible failing input (G1 electric 5 h, Group 1), since G1 at 4 h closes;
  - the measured g1_epp_hand gate row.
- 95a931a: `CLOSURE_BUDGET_S` 55 -> 72 s (above).
- 5a04826 (Docker full suite):
  - `g1/vsp_geometry.json` regenerated in Docker (Step 2). It follows g1's layout, which moved at K-36/L-8 (span
    2.029 -> 1.977 m) but had been regenerated only on the host. `FIXED_WING_GOLDEN_DIGEST` is updated.
  - `test_cad_rerun_docker`: the keep-first path (K-60) now runs on g1_epp_hand, whose real re-run loses the kit at
    station 0.55; the over-the-cap path (K-71) forces g1's trigger. g1 settles on its kit and its CAD agrees within
    CAD_RERUN_TOL.
- No other golden, digest or avionics baseline moved in Tasks 14-15.

### Gates

- Host full suite at 5a04826: 3923 passed, 34 skipped, 0 failed (2:37:49, idle host). The first host run (1947fb7,
  while Docker and the spec runs shared the machine) had 10 failures. All 10 also failed at dc12721 and passed at
  master 7cea206: one real bug (4c2ca49) and nine stale pins or inputs (1ebc123); none came from Tasks 14-15.
- Docker full suite: the single-process run was too slow to finish inside its cap, so it ran as three file shards in
  parallel (nothing else running), each capped at 7 h: 1437 + 1266 + 1252 = 3955 passed, 1 skipped, 4 failed.
  - The 4 failures: the g1 `vsp_geometry` Docker golden (`test_layout_golden`) and `test_cad_rerun_docker` x2, all
    stale since K-36; plus the kit-eligible explorer test (budget).
  - All are fixed in 95a931a and 5a04826. Their files re-ran in Docker and pass: `test_cad_rerun_docker.py`,
    `test_explorer_budget.py`, `test_fpv_isolation.py`, `test_layout_golden.py`, 22 + 10 tests.
  - The first Docker attempt ended with exit 137: I stopped it with `docker kill` when it could not finish inside
    its cap while sharing the machine. It was not an out-of-memory kill.
- Docker `--spec`, SITL on: the table above. g1, g1_vtail, g1_hand, g2, g2_vtail, g1_vtail at 2.5 h and the 3 h SRS
  converge with SITL passing. g1_epp_hand stops at the as-built gate (accepted, L-20), g3 at its known L/D gate,
  and g1 at 4 h on auto at the L/D gate (reported).

### Final review fixes (final-review.md, one wave)

- I1 / L-21 (d3e6707): `CLOSURE_BUDGET_S` 72 -> 77 s against the Docker figure (59.0 s); a Docker headroom test.
- M9 (d3e6707): the explorer's worst-case comment covers the EPP paths (closure ~6 min, improvement up to ~7.3 min).
- M3 (88030e4): a matched pass whose generator power has grown past every genset in the bus window books the curve
  instead of refusing; the next re-match moves the bus. The seam was reproduced at unit level: 10.1 kW in the 12S
  LiPo window refused while larger gensets exist. No reference design was found that crosses it end to end, and
  none moved (the closed-hybrid booking tests pass).
- M1, M7 (41e9146): a lock around the spar-choice memo; the L-6 parity test asserts that a station builds.
- M2, M4 (813b143): `GensetBookingMismatchError` is a design error (a cots stage error in the agent); the
  estimate-genset warning states the pick's rule.
- M5 (14eff7d): the test-only `select_power_module` wrapper is gone.
- M6, M8 (4b0babb): the MAX_BUILT_PASSES comment is corrected; the Halo-2000 anchor is dropped ("Rated Power", not
  continuous), and no curve point moves.

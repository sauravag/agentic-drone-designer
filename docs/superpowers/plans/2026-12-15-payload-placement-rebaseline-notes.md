# Payload placement Phase A re-baseline notes

One line per golden, pinned value or reference figure that moves, with the reason. Every reference (g1, g2, g3,
g1_vtail, g2_vtail, g1_hand) carries an untyped Custom payload. Under Decision 2 an untyped Custom is internal with a
window (g1's 1 kg matches the LiDAR class). Phase A therefore:

- places it inside the pod, in the constant section (Decision 1-2, Tasks 3-4);
- sizes the pod for it (Decision 4, Task 3);
- wires it from the constant section, not the nose bay (Task 5);
- cuts the kit's belly window under it (Task 6).

The `params` and `jsbsim` goldens are built from the saved flight-control fixtures and did not move, and neither did
`g2/kit.json` (g2 is Group 3, so its kit is refused). Every failure listed here passes at master d1f3c9a, so none is
pre-existing. The values are what the code computes at the Task 11 base, d861c07.

## Goldens (`tests/data/golden/propulsion_matching/`)

- `g1/sizing.json`, `g1/layout.json`, `g1/vsp_geometry.json` (Docker). MTOW 4.0614 -> 4.0686 kg (+7.2 g); 4 passes,
  "kit" both times; pack and powertrain unchanged (4S8P, 2212-966KV, ESC 30A 4S, 10x8 in).
  - Sized pod D x L 125.4 x 877.5 -> 125.4 x 878.0 mm.
  - Built pod 163.8 x 877.6 -> 163.9 x 882.7 mm.
  - Kit pod anchor (the pod search start) 137.1 -> 157.1 mm: the payload now sets the required diameter.
  - Fuselage 0.4539 -> 0.4670 kg (the longer pod and the window's frame). Wiring 0.1764 -> 0.1692 kg (feed from the
    constant section). Span 1.9774 -> 1.9791 m.
- `g1/kit.json`. Parts gain the window frame `P-payload` (the internal payload's tray, with the aperture). The crutch
  used to stop behind the chin turret; with no chin turret it now starts at the firewall (x 117 -> 95 mm). That makes
  it 607 mm long, more than the 600 mm bed, so the existing bed split cuts it into `C-1a`/`C-1b` with rail splice
  doublers `C-1-D1a`/`C-1-D1b`. The view column under the payload splits the lower half-former `F-05L` into
  `F-05La`/`F-05Lb`. Tube positions shift with the 0.5 mm longer sized pod (TS-V 224.2 -> 223.9 mm).
- `g1_kit/kit.json` (G1 at 1.75 h). The payload now sets the required pod length (Task 4: 0.8723 -> 1.0077 m), so
  the wing and tail move aft (spar root x 316 -> 357 mm, TB-1 start 785 -> 907 mm).
  - The crutch grows 582 -> 727 mm and is bed-split into `C-1a`/`C-1b` with splice doublers `C-1-D1a`/`C-1-D1b`.
  - It gains `P-payload` and `F-05La`/`F-05Lb`, plus `F-06La`/`F-06Lb` (the window spans two formers).
  - A new former pair `F-08U`/`F-08L` sits on the longer pod.
  - The tail is smaller: TB-1 shortens 220.2 -> 138.3 mm, TS-V 214.8 -> 191.2 mm, TS-HL/HR 175.0 -> 150.9 mm, and
    the fin's second rib pair `V-02`/`V-02A` drops out.
- `g2/sizing.json`, `g2/layout.json`, `g2/vsp_geometry.json` (Docker). MTOW 25.1065 -> 25.0892 kg (model estimate,
  Group 3). Wiring 1.0342 -> 1.0210 kg: the 3 kg Custom's feed runs from the constant section. Pod 230.1 x 1610.5 ->
  230.0 x 1610.1 mm. Same pack (12S20P) and powertrain, but the pack now settles in 2 passes, not 1 (`pack_passes`
  and the sizing note).
- `g3/sizing.json`, `g3/layout.json`. MTOW 296.689 -> 290.065 kg (model estimate). The 20 kg untyped Custom's feed
  runs from the constant section: wiring 7.100 -> 6.495 kg. The spiral then takes the buffer pack from 50S9P 5Ah
  (53.71 kg) to 49S20P 2.2Ah (51.47 kg), the lift ESC from 160 A to 120 A, fuel 76.14 -> 74.74 kg, and the pod
  524.0 x 3668.3 -> 520.1 x 3640.8 mm. `pack_passes` goes from 2 to 1. Cruise motor, cruise ESC and genset are
  unchanged.
- `tests/test_fpv_isolation.py` `FIXED_WING_GOLDEN_DIGEST` follows the files above.
- `tests/data/avionics_baseline.json`: the standalone `size_aircraft` (no closure) of the same three missions moves
  for the same wiring reason. G1 4.2779 -> 4.2670 kg, G2 25.1065 -> 25.0892 kg, G3 296.689 -> 290.065 kg.

## Existing test pins (Tasks 1-10)

- Task 1 (634b294), `test_fpv_catalog::FIXED_WING_DDL_SHA256`: `payloads` gains `mount TEXT` (`Payload.mount`).
  That column is the whole DDL diff against d1f3c9a; the fpv_* tables are unchanged.
- Tasks 1-2 (634b294, fa53290), `test_fpv_isolation::test_fixed_wing_run_outputs_match_the_goldens`: the run's
  payload records carry `mount`, which the saved G1 design (`tests/data/flight_control/g1/bom.json`) predates. The
  test now pins it (catalogue LiDAR row None, derived from its sensor type; booked untyped Custom "internal_window")
  and compares the rest with the saved design.
- Tasks 3-6, `test_as_built_closure::test_g1_settles_on_its_kit`: 4.0614 -> 4.06861 kg, pod 163.8 -> 163.9 mm; still
  "kit" in 4 passes. The Task 6 ledger figure 4.06861 is confirmed.
- Tasks 3-6, `test_ui_requirements::G1_VTAIL_REFERENCE_MTOW_KG`: 4.857 -> 4.844 kg (size_as_built). The internal LiDAR
  sizes the pod; its feed is shorter and the window takes the tray, cover and stringer span.
- Tasks 3-4, `test_fabrication_export::test_g1_three_mm_parts_fit_two_sheets` (renamed `..._three_sheets`) and
  `test_kit_quantities::test_g1_kit_quantities_match_its_nesting`: 2 -> 3 sheets of 3 mm ply. The saved g1 kit
  design's pod grows 0.884 -> 1.040 m for the internal LiDAR.
- Tasks 3-4, `test_kit_quantities::test_g1_kit_lines_with_the_default_price_list`: the 4 mm rod goes from 0.2643 to
  0.2394 m. On the longer pod the fin spar TS-V shortens 0.2189 -> 0.1941 m (TB-1 0.2254 -> 0.1318 m).
- Task 5 (4197bd1): the internal payload's feed runs from the constant section. These pins move for that reason:
  - `test_cost_wiring::test_wire_and_connectors_are_bought_in_whole_units`: g1_vtail's 12 AWG need 2.061 -> 2.059 m
    (still 3 x 1 m bought).
  - `test_cost_wiring::test_zero_length_runs_and_module_cable_add_no_lines`: g3's payload regulator -> payload feed
    (25 A, 0.576 m) is now 12 AWG beside the 0 m DC-DC run. The 12 AWG line is that feed alone; the 0 m run still
    adds nothing.
  - `test_cost_wiring::test_g3_hv_connectors_grouped_by_rating`: at 290.065 kg on 49S20P, the battery feed goes
    235 -> 231 A and the lift feeds 75 -> 74 A.
  - `test_epp_requirements` legacy G1 record: 4.2779 -> 4.2670 kg, empty 1.8369 -> 1.8260 kg; pack and BOM unchanged.
  - `test_sizing::test_c_rate_drives_electric_vtol_battery_mass`: 23.724 -> 23.701 kg and 20.822 -> 20.801 kg, same
    packs.
  - `test_pin_holes::G1_PIN`: the root torque follows the standalone g1 MTOW, 4.2779 -> 4.2670 kg, so the force goes
    11.2525 -> 11.2246 N (pin load 67.515 -> 67.348 N).
  - `test_matched_at_own_mass::G3_MATCHED_PASSES`: 9 -> 6 (g3 settles at 290.065 kg on 49S20P).
- Task 6 (b5726ac), `test_aero_cad::test_packed_kit_notes_the_folding_prop_when_the_clearance_needs_one`: the g1_vtail
  kit's notes gain the belly-window note `Belly window BW-1: ...` between the tail-cone note and the folding-prop note.
- Not a re-baseline. `test_pin_holes::test_fuselage_parts_stays_under_800_lines` failed: Task 5's crutch notch took
  `fuselage_parts.py` to 819 lines. Fixed in code (3263dfd): `through_rim` moves to `rib_outline`, and two imports
  join onto one line.

## Reference designs (README table)

The README rows come from `run_design` (aero/CAD on, SITL off) in Docker. At d1f3c9a this method reproduces the
README's figures exactly: G1 V-tail 4.857 sized, 4.868 built, +0.4 %; G1 hand-launched 7.001, 7.001, +0.0 %; G2 25.107,
25.070; G2 V-tail 27.619, 27.579. After the change (logs: `.superpowers/sdd/2026-12-15-payload-placement-phase-a/
task11-logs/readme/`):

| Example | Before: sized, built | After: sized, built | Note |
|---|---|---|---|
| G1 V-tail pusher | 4.857, 4.868 (+0.4 %) | 5.022, 5.041 (+0.4 %) after Task 11b (4.954, 4.963 before it) | The closure gives 4.844 kg. Before Task 11b the balance search (9 evaluations) ended unbalanced at station 0.50, SM 0.066, and the CAD re-run gave 4.954 kg at SM 0.071. After it (scan to 0.65) both searches balance at station 0.60, and the CAD re-run (pod 170.5 x 930.6 mm) gives 5.022 kg at SM 0.122. |
| G1 hand-launched | 7.001, 7.001 (+0.0 %) | 7.331, 7.480 (+2.0 %) | The closure gives 7.010 kg, then the CAD re-run (pod 191.5 x 1052.6 mm) raises it to 7.331 kg. Final static margin 0.088 at station 0.469 (Task 11b's logged run: the 0.080 and the routed-wiring 3-pass cap belong to evaluations the search discarded). Unchanged by Task 11b. |
| G2 electric quadplane | 25.107, 25.070 | 25.089, 25.097 | Wiring only (model estimate, not gated). |
| G2 V-tail pusher | 27.619, 27.579 | 27.601, 27.623 | Wiring only (model estimate, not gated). |

The G1 electric, G1 EPP and G3 rows were already off master's figures before this change. They come from the kit-fix
review run, and the later-queue work moved them: master's closure gives g1 4.0614 kg, not 4.278. They were not
re-run, so they are left as they were.

## Task 11b: the G1 V-tail and G1 hand-launched regressions

Root causes, evidence and the options are in `.superpowers/sdd/2026-12-15-payload-placement-phase-a/task-11b-report.md`.

- G1 V-tail pusher: the LiDAR (1.0 kg) moved from the chin, 0.04-0.19 m from the nose, to the constant section. The
  100 mm box on the axis cannot pass beneath the wing box in the 170.5 mm pod, and the section has about 70 mm of
  slack, so the payload sits ahead of or behind the wing box. The CG moves aft by about 0.09 m (station 0.30:
  SM -0.094 on master, -0.583 on the branch), and the margin first reaches the band near station 0.59. The scan
  stopped at 0.55. `WING_STATION_SCAN` now runs to 0.65 (inside `WING_STATION_BOUNDS`), and `MAX_BALANCE_ITERATIONS`
  is 1 + the scan + 3 = 14 (12 before, with 8 scan stations). The pod is unchanged (930.6 vs 931.4 mm on master). The
  kitless stations 0.15, 0.20 and 0.25 refuse with no payload at all, so Phase A does not cause them.
- G1 hand-launched: the payload sits aft of the wing box, so the wing balances at 0.45-0.475 (0.35 on master). The kit
  there is 0.24 kg heavier than the host closure's kit at the default station (tail, boom, fuselage, wiring), so the
  CAD re-run takes the design over a spar step and the pod grows from 191 to 214 mm. Not fixed: the fix needs a
  design decision (see the report).
- Re-pinned for Task 11b: the README's G1 V-tail row and its as-built caption.

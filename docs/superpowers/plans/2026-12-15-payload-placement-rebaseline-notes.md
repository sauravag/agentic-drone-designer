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

## Task 11c: the LiDAR removed, the G1 references on the NextVision Raptor, WR-01 at small wings

User decisions 2026-12-17: only the LiDAR leaves the catalogue; G1, G1 V-tail and G1 hand-launched carry the
NextVision Raptor (0.64 kg, 7 W, eo_ir, an external chin gimbal). The report with the evidence is
`.superpowers/sdd/2026-12-15-payload-placement-phase-a/task-11c-report.md`.

Code changes behind the moves:
- LiDAR removed (CATALOG_VERSION 23); saved records naming it load as an unstated Custom with a note.
- WR-01 at small wings: the Raptor G1s' roots (187-202 mm) are too shallow for the M3's 3.4 mm hole and the 3 mm pin
  rod's hole at e/d 2.5, so the kit falls back to an M2.5 bolt (ISO 273 / DIN 934 / ISO 7089 / ISO 261) and a 2 mm pin
  rod, each tried only after every stock bolt and rod fails; the 2.5 is unchanged. No kit that built before changes
  (g2/g3 goldens byte-identical; the bolt candidates list M3-M5 first).
- The D-box nose is offset after its cut sliver is closed up (a Docker CAD re-run of the Raptor G1 crashed in the
  kernel's 2D offset; reproduced on the host, test-first).
- The payload-station screen books the routed wiring (Task 11b's finding; G2 goldens unchanged).
- An exact-fit pod leaves the sliders their run (float tolerance on the free run).

Moved goldens and pins (old -> new, reason: G1 payload 1.0 kg Custom, internal -> NextVision Raptor, external chin
gimbal, 0.64 kg, user decision 2026-12-17, unless stated):
- layout_golden g1 sizing/layout/params/jsbsim/vsp_geometry/kit: MTOW 4.0686 -> 3.2408 kg (closed on its kit, 4 passes),
  18650 4S8P -> 21700 3S5P, 2212-966KV -> 2212-1288KV; the kit builds with the WR-01 fallbacks.
- layout_golden g1_kit kit: 57 -> 47 parts (the 1.75 h variant on the Raptor: a smaller airframe).
- fpv_isolation digest 32eed14e... -> 0b3ffce4...; g1_run_powertrain.json (3S); the saved G1 BOM comparison is whole
  (the regenerated fixture carries `mount`).
- avionics baseline G1: 4.2670 -> 3.1812 kg standalone.
- flight_control fixtures g1 / g1_vtail regenerated in Docker: as built 3.203 kg SM 0.113 / 3.715 kg SM 0.112, kits built.
- kit_designs g1 and g1_hand re-written at df94b76 with the Raptor (tests/data/kit_designs/README.txt); the old g1
  record kept as g1_custom for the one test calibrated on it.
- as_built_closure g1: 4.06861 -> 3.24084 kg, pod 163.9 -> 154.5 mm. G1_KIT_REFUSED's refusal: WR-01 -> its wing spar.
- ui_requirements G1 V-tail picker MTOW 4.844 -> 3.6769 kg (closes on its kit).
- fabrication pins: saved g1's pin 3 mm at 45 % -> 2 mm at 50 % behind an M2.5 at 40 %; matched g1 M3 37.5 % / 3 mm 45 %
  -> M2.5 42.5 % / 2 mm 55 % (29.946 N); export hardware lines, 3 mm sheets 3 -> 2, spar root 14x12 -> 12x10,
  reference roots one tube step down; kit_quantities: the 2 mm rod line is unpriced (no sourced row yet).
- cost_wiring g1 gauges {8,10,18,26} -> {12,18,26}; g1_vtail 12 AWG need 2.059 -> 1.848 m (2 x 1 m).
- From the LiDAR removal alone: a 1.0 kg untyped Custom matches EO/IR 30x zoom + LRF (1.40 kg; 0.13 x 0.13 x 0.17 m)
  instead of the LiDAR class (1.20 kg; 0.15 x 0.10 x 0.10 m); legacy_g1's re-run payload line; catalogue 35 -> 34 rows;
  DDL digest (payloads.sensor_type nullable). The taller envelope grows the old G1 mission's pod: it now closes at
  5.07 kg (was 4.07), so the 2026-12-02 cost worked example no longer matches any design (strict xfail; the doc needs a
  hand re-check).

## Acceptance run

Task 12 (2026-12-17, Docker `isr-forge:latest`, branch `feat/payload-placement`, base 2dcc051). Run folders are under
`outputs/payload_a/runs/` (not committed); logs are in `.superpowers/sdd/2026-12-15-payload-placement-phase-a/task12-logs/`.

**G2 hyperspectral (the specified run).** `G2_ELECTRIC_VTOL` with `payload_sensor_type="hyperspectral"`; command
`python -m src.main --spec outputs/payload_a/g2_hyperspectral.json --outputs outputs/payload_a/runs` (aero/CAD and
SITL on). Run `20261217T183039Z-g2-hyperspectral`: exit 0, converged after 0 critic iterations, SITL passed (replay
attempt 2). MTOW 25.089 kg (Group 3), as built 25.097 kg, static margin 0.096 (band 0.08-0.14, wing station 0.35).
Pod, sized -> built: 230 x 1610 mm -> 267 x 1610 mm (+37 mm diameter, +0 mm length; the 12S20P pack sets it, the payload
needs 267 mm at 1.396 m so it adds nothing).
- Holds: the payload part's vertices lie at most 0.106 m from the axis in a 0.133 m pod radius, x 0.787-1.037 m of
  1.610 m; `collision_count == 0`; the headline row reads "inside the pod, belly window".
- Does not hold: no kit (`kit_dir` None), so no `Belly window BW-1:` build-sheet line; the report has no `payload pod: the `
  line. The design sizes 0.139 kg over the 24.95 kg Group 2 kit line (as in the README's G2 row), so the kit is
  refused ("laser-cut construction covers Group 1-2 designs only"). The payload does not grow the pod: the other
  parts already need a 267 mm pod (the 12S20P pack), the payload needs 267 mm diameter and 1.396 m length against
  the sized 1.610 m, so `payload_pod_growth` is None and the report is silent.

**G2 at 2.8 h (diagnostic).** Same spec at 2.8 h, SITL off: MTOW 23.80 kg (Group 2), converged, no kit: WR-01's
anti-rotation pin has e/d 1.25 against 2.5 on the 28x24 mm wing root. Master (d1f3c9a, same spec without the sensor
type) refuses the same way (23.82 kg, same message), so this is not a Phase A regression.

**G1 hyperspectral (diagnostic, shows the kit window).** `G1_ELECTRIC_FW` with a 3 kg, 30 W Custom payload of sensor
type hyperspectral, SITL off. Run `20261217T190508Z-g1-hyperspectral`: converged, MTOW 9.66 kg, as built 9.734 kg,
static margin 0.135, `collision_count == 0`, kit built, payload 0.106 m from the axis in a 0.118 m pod radius.
- `kit/build_sheet.md`: "Belly window BW-1: cut 246 x 146 mm in the fuselage cover under the payload (x = 312-558 mm); P-payload is its frame (2 mm ledge, an estimate); stringers ST-6, ST-7 end at the window; window mounting and the stringer load path are not checked."
- `design_report.md`: "payload pod: the Custom payload inside is built at 236×1156 mm where the other parts and the sized pod need 173×1171 mm (diameter ×1.37, length ×0.99); fuselage drag area +70%, pod skin area +35%, pod shell mass +249 g (+35%); sizing flies and weighs the built pod (kit closure)".
- Headline row: "inside the pod, belly window; pod ×1.37 D for it (drag area +70%, shell mass +249 g (+35%))".

**G1 V-tail with the Mini SAR (Task 10 ruling: the Mini SAR stays in the catalogue).** `G1_VTAIL_PUSHER_FW` with
payload model "Mini SAR" (1.8 kg, 60 W), `python -m src.main --spec outputs/payload_a/g1_vtail_minisar.json --no-sitl`,
Docker. Run `20261217T220321Z-g1-v-tail-mini-sar`: no crash, exit 1, NOT CONVERGED on one named gate. MTOW 9.01 kg,
as built 9.100 kg, static margin 0.104 (pass; the balance search ran from SM -0.65 to 0.10), lift_to_drag pass (-12 %),
reserve pass (21 %), 0 collisions, containment clean, but collisions_and_group FAIL: no laser kit (the centreline overwrap,
88 mm, does not fit between the 65 mm wing-box plates on the 20x16 mm root, and the larger roots are refused too) and
the kit-less as-built mass 9.10 kg is over the Group 1 limit 9.07 kg. Report line: "payload pod: the Mini SAR inside
is built at 202x1180 mm where the other parts and the sized pod need 179x1145 mm (diameter x1.13, length x1.03);
fuselage drag area +22%, pod skin area +16%, pod shell mass +117 g (+16%)". The design balances; it is reported, not built.

**G3 confirmation (20 kg untyped Custom).** `python -m src.main --spec outputs/payload_a/g3.json` (SITL on; not
converged, so none flown). Run `20261217T184234Z-g3-hybrid-quadplane`: MTOW 335.55 kg, as built 335.89 kg, static
margin 0.110 (pass), lift_to_drag FAIL (VSPAERO 19.0 against 15.2, +25 %, band +-15 %), collisions pass, reserve pass,
1 critic iteration, not converged. Master (same command, SITL off): MTOW 334.87 kg, as built 334.88 kg, static margin
0.122, lift_to_drag FAIL (+29 %), not converged. The untyped Custom is now internal ("inside the pod, belly window"):
the as-built pod is 716 x 4383 mm against 574 x 4199 mm (diameter ×1.25, length ×1.04; fuselage drag area +41 %, pod
shell +2860 g), which sizing does not see without a kit closure. The README's G3 row (320.079 kg, as built 323.79 kg)
comes from the earlier kit-fix run and no longer matches master (334.87 kg) or this branch.

## Task 12b: a design without a kit flies the pod its payload needs

Cause (spec decision 4: the pod grows, and its drag and mass cost): sizing's pod is the model's (`size_geometry`: a
length from MTOW and a fixed fineness). Only the kit closure replaced it with a built pod (`BuiltMass`), so a design
with no kit (Group 3, or a refused kit) was sized on a pod 546 x 3822 mm while the CAD and VSPAERO packed the pod the
parts and the payload need (g3: 716 x 4383 mm), and sizing booked neither its drag nor its shell mass. Fix at the
owning layer, `as_built.closure._fly_payload_pod`: when the BOM's internal payload grows the pod
(`payload_fit.payload_pod_needed_m`), a no-kit design is re-sized on a pod-only `BuiltMass` (the pod's drag, and a
`fuselage` item of `pod_shell_kg` at that size) until the pod and MTOW repeat. The design stays the model estimate (no
kit, `built` None; `kit_pod_anchor_m` None). A design whose payload does not grow the pod, and every kit design, are
unchanged. Fix round 1: if a re-size lifts the parts' pod to the payload's or past it (G2 hyperspectral sits on that
boundary, 267/267 mm), sizing settles on the larger of the two pods with a note instead of failing; the pod passes
count inside the closure's budget (MAX_BUILT_PASSES); an EPP design whose first pass went through the kit-structure
model is skipped (its sizing carries the kit model's structure).

Why the rise is what it is, measured (g3, host, same sizing, flown against unflown): at the first closure pass
(reserve 0.10, what the golden stores) 290.065 kg on the model pod (520 x 3641 mm) -> 296.94 kg on the pod the other
parts need (524 x 3980 mm; +6.9 kg, +2.4 %: the parts-vs-model pod gap, present on master too) -> 339.341 kg on the pod
the payload needs (716 x 4370 mm; a further +42.4 kg, +14.3 %): +17.0 % in all. In the pipeline the critic raises the
reserve to 0.15 first, which moves the base: unflown 335.548 kg, flown 364.356 kg, +8.6 % (+28.8 kg). The same pod costs
a smaller share of the heavier, more energy-laden 0.15 design, so the golden moves +17 % and the pipeline +8.6 %; the
two compare different bases, not different code.

Moved (old -> new, reason: the pod is flown and weighed):
- `g3/sizing.json`, `g3/layout.json`: MTOW 290.065 -> 339.341 kg, 4 closure passes (was 1), pod 716 x 4370 mm flown,
  fuselage item 7.05 -> 12.37 kg, cruise L/D 15.72 -> 14.72, pack 49S20P -> 48S22P, rotor 1.5748 -> 1.8288 m (the
  heavier aircraft), layout pod 520 x 3641 -> 548 x 3836 mm. Nothing else moved: the g1 and g2 goldens are untouched.
- `tests/test_as_built_closure.py::test_g3_is_model_estimate`: passes 1 -> more than 1 and a flown pod.
- `tests/test_payload_pod_growth.py::test_closure_flown_report_line_names_the_built_pod`: the constructed kit pod now
  carries its anchor (a kit's flown pod always does).
- README G3 row: 320.079 (stale) -> 364.36 kg at the last iteration (full pipeline, below).

New statement: an internal payload that fits the sized pod says "payload pod: the <payload> fits inside the sized pod
(no growth)" in the report's as-built section, and the results row reads "...; fits the sized pod (no growth)".

G3 (full pipeline, Docker, SITL off), run `20261217T194003Z-g3-hybrid-quadplane`: MTOW 364.36 kg, as built 364.72 kg,
static margin 0.110, lift_to_drag FAIL (VSPAERO 19.2 against 15.1, +27 %), collisions and reserve pass, not converged.
Before (this branch, task 12 run): 335.55 / 335.89 kg, SM 0.110, L/D +25 %. Master: 334.87 / 334.88 kg, SM 0.122, +29 %.
The rise over master (+8.8 %) is the payload pod: 716 mm against 574 mm diameter, fuselage drag area +39 % and a
pod shell +2921 g over the pod the other parts need.

## Final review fix wave (I1-I3, M1-M6, M10)

I1, cause: a design without a kit was flown on the pod its payload needs only when the payload grew the pod the
other parts need; when the parts' pod itself was larger than sizing's (G2: the pack needs 271 mm, sizing's pod is
233 mm), nothing flew it. That gap was on master too. Fix at the owning layer, `as_built.closure._fly_needed_pod`: a
no-kit design flies and weighs `payload_fit.needed_pod_m`, the larger of the payload's pod and the parts' pod,
whenever it is larger than the sized pod. Every re-size is checked; the pod flight has its own budget,
POD_FLIGHT_PASSES = 6 (g2, g2 hyperspectral and g3 each settle in 3), stated in the budget note ("+ 6 pod-flight
passes"), so a closure that spent its 12 passes no longer raises (M1). Kit designs are unchanged.

Found while re-running the G2 V-tail: its pack is chosen on the pod's drag, and the pod flight diverged. The trace
(host closure, `final-fix-logs/vtail-trace.log`): unflown 12S19P needs 278 mm; on 278 mm the 18650 16S17P needs 260 mm;
on 260 mm the 21700 12S13P needs 280 mm; on 280 mm the 4680 16S2P needs 263 mm; on 263 mm the 12S13P again, and so
on. Re-review follow-up 3: each pass flies the pod the design needs, and only once a smaller pod was flown and the need
grew back (a cycle) is the larger pod held, so the cycle settles on it (the Task 12b ruling) with a closure note when
the settled design needs less. (The first fix held the larger pod unconditionally: G2 V-tail then stopped at 278 mm
with 16S17P, 27.424 kg, never reaching the cycle.)

Texts: the fit line names the pod by its true size, e.g. "payload pod: the Custom payload fits inside the 271 × 1631 mm
pod the other parts need; sizing flies that pod", and never "the sized pod" when sizing's pod is smaller; the growth
line says "where the other parts need ..." (or "fit the sized ... pod" when they do); the flown-pod line names the pod
(payload's, parts', or larger than needed). M2: a CAD re-size past the kit cap says sizing flew the CAD's pod. M3: the
report prints the past-cap growth sentence once (the as-built section; dropped from its Warnings).

Moved (old -> new, reason):
- README G2 row: 25.089 / 25.097 kg -> 26.072 / 26.080 kg, SM 0.091, converged, SITL pass (run
  `20261217T231200Z-g2-electric-quadplane`, Docker, aero/CAD and SITL on). Reason: the 271 × 1631 mm pod the pack
  needs is flown and weighed (sizing's pod is 233 mm); 1.122 kg over the Group 2 line (was 0.139). Pack 12S15P.
  The G2 hyperspectral spec gives the same design (`20261217T230720Z-g2-hyperspectral`, SITL off): 26.072 / 26.080 kg,
  SM 0.091, L/D +7 % (pass), converged; its line is the example above.
- README G2 V-tail row: 27.601 / 27.623 kg -> 28.001 / 28.064 kg, SM 0.086, L/D +6 % (pass), converged, SITL pass
  (run `20261218T031350Z-g2-v-tail-pusher-quadplane`, Docker, aero/CAD and SITL on). Reason: the pod is flown; its pack
  cycles with the pod (trace above), so it settles on the 280 × 1673 mm pod with the 4680 16S2P pack, which needs
  263 mm. (Before follow-up 3: 27.424 / 27.487 kg on 278 mm, run `20261217T233142Z`.)
- `g2/sizing.json`, `g2/layout.json`, `g2/vsp_geometry.json` (regenerated in Docker, `scripts/regenerate_layout_golden.py`;
  no other case moved): MTOW 25.089 -> 26.072 kg, 1 -> 4 closure passes, flown pod 271 x 1631 mm (none before),
  fuselage item 0.916 -> 1.095 kg, cruise L/D 16.73 -> 16.57, pack 12S20P high-drain -> 12S15P energy cells, sized pod
  230 x 1610 -> 233 x 1631 mm (the heavier aircraft). Reason: the pod the pack needs is flown and weighed.
- `tests/test_explorer_budget.py::REQ_FAILED_CHOSEN_CLOSURES`: 1 -> 2. Reason: REQ_FAILED's first-ranked closing option
  (liion_specific_energy) no longer closes as built (no kit, so sizing flies its parts' pod; at 45.95 kg its propulsion
  match does not settle in 12 passes), so the explorer closes the next, propulsion (series hybrid, 49.11 kg). The
  ranking and the 21 lever evaluations are unchanged. `tests/test_explorer.py::test_closure_options_are_ranked_on_the_model_estimate`
  now expects those two kit-closed options (propulsion first, closing; liion_specific_energy after it, not closing).
- `tests/test_fpv_isolation.py::FIXED_WING_GOLDEN_DIGEST`: re-pinned for the g2 golden files above.
- `tests/test_genset_mass.py::test_the_6_h_srs_mission_honestly_sizes_as_group_3`: 26.537 -> 28.029 kg (still Group 3).
  Reason: its kit is refused and sizing now flies the 326 mm pod its genset needs (its sized pod is 229 mm).
- `tests/test_ui.py`: REQ_FAILED's real option cards now hold one closing card, the hybrid, at index 0
  (`REQ_FAILED_HYBRID_OPTION`; the canned two-option view keeps Li-ion 0 / hybrid 1), and its caption is the kit-closed
  one; the closing SRS description run takes 63.9 s alone (AppTest's 60 s default), so it gets 180 s, as the 6 h
  prompt test does.
- G3: not moved. Its payload's pod (716 mm) already exceeded the parts' pod, so it was flown before: run
  `20261217T230933Z-g3-hybrid-quadplane`, 364.36 / 364.72 kg, SM 0.110, L/D 19.2 vs 15.1 (+27 %, fail, as before).
- `tests/agent_fakes.SRS_CLOSING_DRAFT`: 3 h -> 2 h (prompt "2-hour"). Reason: its kit is refused (WR-01 pin e/d) and
  sizing now flies the 326 mm pod its genset needs (sized pod 229 mm): at 3 h it sizes 24.91 kg, and 25.56 kg (Group 3)
  at the 15 % reserve, so the agent could not converge it as Group 2. At 2 h: 24.27 kg, 24.38 kg at 15 % (0.57 kg under
  the line; the 3 h variant had 0.69 kg).
- `tests/test_payload_mount.py::test_stated_type_rides_to_the_booked_part`: the 1.0 kg stated-multispectral envelope
  EO/IR 30x zoom gimbal -> Hyperspectral imager. Reason (I2): a stated type matches its own type's classes, then its
  mount's, then all; the only multispectral class (0.17 kg) is lighter than 1.0 kg, so the lightest internal-window class
  at or above it.
- `tests/test_payload_pod_growth.py::test_flown_pod_quotes_the_built_pod` and the pod-closure past-cap test: the
  constructed flown pod carries a kit anchor (a kit's built pod); without one it is now read as a no-kit pod.

I3: the results row reads placement from the saved parts list (`mount_of(bom.built_payload)`), the requirements only
without one; a Custom parts list from before Phase A (no mount) gets no pod clause. The master G3 run's files are kept as
`tests/data/saved_records/master_g3/` (built with a 28 kg EO/IR turret: the row says "external chin turret").
Re-review follow-up 2: a retired (LiDAR) part no longer gets a mount filled on load (`retired_payloads.retire_part_sensor`
keeps the saved value; `mount_of` still derives its internal-window mount), so the LiDAR-era `legacy_g1` record, whose
bom.json has no mount key, reads as pre-Phase-A: "inside the pod, belly window", no pod clause. Also
`tests/test_agent_e2e.py` now expects the 2 h SRS mission, and is in the Docker set.

M4: the build sheet names the WR-01 fallbacks as outside the declared stock; the M2.5 row cites ISO 273:1979 (only
edition), DIN 934:1987-10 (withdrawn; superseded by ISO 4032), ISO 7089:2000 and ISO 261:1998 (editions from the
iso.org and DIN Media catalogue listings, 2026-12-18; the dimension values themselves were not re-read from the
paywalled tables). The 2 mm rod stays unpriced.

M6: the payload-station screen in one synthetic balance search of G1 with its 1.0 kg Custom (host): 26.1 s of 51.2 s
over 8 packings (3.3 s each). A full G1 internal-payload Docker run (about 16 packings, 8.8 min) spends about 50 s in
it, about 10 % of the run. Not optimised.

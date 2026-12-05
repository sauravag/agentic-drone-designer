# EPP foam wing: reference design results (2026-11-27)

The reference example `G1_EPP_HAND` (`src/ui/examples.py`, `tests.reference_designs.CASES["g1_epp_hand"]`) is the
G1 hand launch on the single-boom V-tail pusher with `wing_material="epp"`. Payload 0.5 kg, 15 W, endurance 1 h,
the other fields as `G1_HAND_LAUNCH`. These are user decisions: the pusher, because a tractor's chin bumper cannot
pass the nose-in check, and the lighter mission, because 1 kg / 2 h does not close with an honest spar.

The payload is `payload_model="NextVision Raptor"` (EO/IR, 0.64 kg datasheet, 85 x 85 x 129 mm). The BOM line
carries the designer's 0.5 kg. A Custom 0.5 kg payload would be matched up to the 0.8 kg generic class.

Every number below comes from the full `python -m src.main --spec` pipeline in Docker (`isr-forge:latest`, current
code mounted). The foam check values were printed from the same pipeline run by wrapping
`foam_checks.check_foam`, and they match the build sheet. Nothing was tuned.

## Pipeline result

| | |
|---|---|
| Host `--spec` | converged, 0 critic iterations (no aero/CAD/SITL toolchain on the host) |
| Docker `--spec` | converged, 0 critic iterations; every critic gate passes |
| Kit | built: `kit/build_sheet.md`, `kit/foam/*.step` (12 parts), root and tip `*.dxf` (10 profiled parts) |
| SITL | **passed** (`sitl_passed: true`; bridge errors none) |
| Propulsion | 4S Outrunner 2212-966KV on a 10x7 in folding carbon prop, settled after 1 matched pass |

During its placement passes the CAD packer tried and refused two intermediate fits. One had the V-tail root off the
boom, the other had the overwrap 1 mm longer than the gap between the wing-box plates. The final pass builds the kit
(`kit_warning: null`).

## Masses

| | Sized | As built |
|---|---|---|
| MTOW | 3.080 kg | 3.619 kg (packed CAD mass, +18 %) |
| Wing (foam panels and surfaces + spar, sockets, pins, root rib) | 0.577 kg | in the EPP total below |
| Tail (V-tail foam + tail spars + root block) | 0.247 kg | in the EPP total below |
| Foam blocks (nose + belly) | 0.072 kg | 0.111 kg (67.5 + 43.7 g) |
| EPP items together (wing + tail + foam blocks) | 0.897 kg | 0.912 kg (built exceeds sized by 0.015 kg = 0.49 % of MTOW; spec 6.4 gate holds) |
| Foam parts in total | | 0.643 kg |
| Kit (sheet, tubes, foam, cover, glue) | | 1.624 kg |
| Battery | 0.827 kg | |

The EPP-parts figure is from the test helper's build of the same example (`tests/cad_helpers.epp_case`). Per the
ruling, the full as-built mass is +18 % over sizing (3.62 vs 3.08 kg) and was not tuned. That gap comes from parts
outside EPP: the kit's ply pod and fuselage cover, the tail boom and the matched BOM parts against the sizing
fractions. The pod was also widened for the components. The report flags it as outside the ±3 % band, but the
critic's mass gate (collisions_and_group, Group 1 limit 9.07 kg) passes.

## Spar (telescoping, carbon; the foam is given no bending or torsion credit)

Per wing half, from the root joint at y = 69.4 mm (the kit pod's joint; sizing's is 49.5 mm, +3 g):

| Segment | OD x ID (mm) | y (mm) | Cut length (mm) |
|---|---|---|---|
| SP-x1 | 16 x 14 | 69 - 704 | 705.0 |
| SP-x2 | 14 x 12 | 704 - 900 | 238.8 |
| SP-x3 | 12 x 10 | 900 - 1097 | 232.8 |
| SP-x4 | 10 x 8 | 1097 - 1293 | 226.8 |
| SP-x5 | 8 x 6 | 1293 - 1344 | 74.9 |

The cut lengths include the overlaps. Socket 18 x 16 mm, 69 mm long. Pin 4 mm rod, 50 mm. Tail spars 6 x 4 mm, 503 mm
each. Centre moment 34.5 N·m, no D-box. Stiffness: tip deflection at 1 g is 31.2 mm against a 67.2 mm limit
(R43). Aileron reversal speed is 29.6 m/s against the required 29.0 m/s = 1.15 x V_NE (R44, 2 % margin; the binding
stiffness check).

## Foam parts

| Label | Kind | Density | Mass (g) | Span (mm) | Root / tip chord (mm) | Channel (mm) |
|---|---|---|---|---|---|---|
| FP-WR1 / FP-WL1 | wing panel | 45 | 107.8 each | 635.8 | 290.6 / 220.0 | 16.2 |
| FP-WR2 / FP-WL2 | wing panel | 45 | 52.0 each | 635.8 | 220.0 / 149.3 | 14.2 |
| FC-WR2 / FC-WL2 | aileron | 45 | 3.6 each | 537.6 | 216.5 / 156.8 | - |
| FP-VR1 / FP-VL1 | V-tail panel | 45 | 86.0 each | 502.6 | 322.4 / 196.8 | 6.2 |
| FC-VR1 / FC-VL1 | ruddervator | 45 | 16.4 each | 472.3 | 321.4 / 203.3 | - |
| FB-NOSE | nose block | 60 | 67.5 | 40.0 long | 190.3 wide | - |
| FB-BELLY | belly pad | 60 | 43.7 | 581.8 long | 80.1 wide | - |

Each wing half is two panels (`epp_max_panel_length_m` 1.0 m), and the ailerons sit on the outer panel.

## Foam checks (limit loads: n = 4, safety factor 1.5; value vs allowable)

| Part | Check | Value | Allowable | Ratio |
|---|---|---|---|---|
| FP-WR1 | crush at the spar channel (y = 0.07 m) | 0.0054 MPa | 0.21 MPa | 0.026 |
| FP-WR2 | crush at the spar channel (y = 0.90 m) | 0.0053 MPa | 0.21 MPa | 0.025 |
| FP-VR1 | crush at the spar channel (s = 0.02 m) | 0.0142 MPa | 0.21 MPa | 0.068 |
| FP-WR1 | bond shear over 0.64 m of channel | 0.0049 MPa | 0.30 MPa | 0.016 |
| FP-WR2 | bond shear over 0.64 m of channel | 0.0121 MPa | 0.30 MPa | 0.040 |
| FP-VR1 | bond shear over 0.50 m of channel | 0.0635 MPa | 0.30 MPa | 0.212 |
| FB-BELLY | belly-landing crush (1.5 m/s sink, 7.5 mm stroke, 17 cm³) | 0.199 MPa | 0.30 MPa | 0.664 |
| FB-NOSE | nose-in crush at the stall speed (20 mm stroke, 568 cm³) | 0.188 MPa | 0.30 MPa | 0.627 |

The left-hand parts mirror the right. The checks bind only on the impact blocks. The panel checks sit at 7 % or less
of the crush allowable and 21 % or less of the bond allowable.

## Belly and nose blocks; crushed clearances

- Belly pad 15.0 mm thick (the `epp_belly_pad_thickness_m` minimum passed, no step-up). Nose block 40.0 mm long (the
  `epp_nose_block_length_m` default). Sizing books a 20 mm pad (its analytic pod: the pad estimate ends at the wing
  root's trailing edge and runs forward half the pod). The kit's pod as built, widened for the components, passes
  at 15 mm, and the build sheet notes this ("EPP foam blocks sized with the kit pod's own geometry: belly pad
  15.0 mm ... against 20.0 mm ... sizing booked"; re-checked in Docker on 2026-11-27 after the review fixes). The test
  fixture `tests/cad_helpers.epp_case` is a different packing (a test battery, its own fitted pod). Its kit builds a
  20 mm pad equal to sizing's, so it carries no block note, and its pod skin clears by only 1.1 mm.
- Clearances with the pad crushed by its 7.5 mm stroke at 5° nose-up: gimbal turret 53.0 mm, tail 38.5 mm,
  **tail boom 16.4 mm (the tightest)**, pod skin aft of the pad 36.9 mm. Folding propeller required and carried by the
  BOM.

## L/D vs the built-up equivalent

| | EPP (this example) | Built-up equivalent (same mission, `wing_material="built_up"`) |
|---|---|---|
| Sizing cruise L/D | 9.76 | 11.00 |
| Sizing CD0 | 0.0245 | 0.0215 |
| MTOW (sized) | 3.080 kg | 3.340 kg |
| Wing mass (sized) | 0.577 kg | 0.875 kg |
| Span / area | 2.688 m / 0.602 m² | 2.800 m / 0.653 m² |
| VSPAERO cruise L/D | 9.38 (-4 % vs sizing, inside the ±15 % band; loiter 16.5 vs 16.5) | not run |

The bare-foam drag factor (1.15 on wing and tail profile drag) costs about 11 % of cruise L/D. The lighter wing pays
for it: the EPP aircraft sizes 0.26 kg lighter for the same mission.

## SITL

The ArduPilot SITL throw take-off and doublet test passed in Docker (throw speed 10.0 m/s = 1.2 x the 8.33 m/s
hand-launch stall cap). The record is the Docker run's `sitl_report.json`.

## Flagged estimates and their sensitivities

- **Foam wall around the spar channel 2 mm** (estimate). At 3 mm (rechecked on this example with the constant
  patched) the largest tube that fits the foam is too flexible: aileron reversal 25.7 m/s against the required
  29.0 m/s. Sizing then refuses the mission ("EPP foam wing does not close"). Today's margin is 29.6 vs 29.0 m/s.
- **Payload mass under-booked on real hardware (flagged).** The Raptor's datasheet mass is 0.64 kg; the design
  carries the designer's 0.5 kg, so a real Raptor is ~0.14 kg heavier than booked. Re-sized with 0.64 kg (same
  mission otherwise; host sizing, kit not rebuilt): MTOW 3.08 -> 3.68 kg (+0.60 kg, +19 %), span 2.69 -> 2.94 m,
  battery 0.83 -> 0.95 kg, still Group 1. The wing spar steps one stock size up along its length: root 16 x 14 ->
  18 x 16 mm, tip member 8 x 6 -> 10 x 8 mm, socket 18 -> 20 mm; spar 0.197 -> 0.247 kg, wing 0.577 -> 0.742 kg.
  The hand-launch stall cap makes the design grow fast with payload: fly the real Raptor only on a re-sized design.
- **Crushed pod clearance.** With the Custom 0.5 kg payload (matched to the 0.8 kg generic gimbal) used before this
  task, the pod skin aft of the pad cleared by only ~1 mm crushed, with a 20 mm pad. On the Raptor reference
  (pipeline run) the kit's pad is 15 mm and the pod skin clears by 36.9 mm. Sizing books 20 mm, and the test-fixture
  packing still builds 20 mm with 1.1 mm clearance. The tightest margin is now the tail boom at 16.4 mm. The clearance
  depends strongly on the payload and its pod.
- Foam densities 45 / 60 kg/m³, crush 0.21 / 0.30 MPa, bond 0.30 MPa: typical EPP values, not a supplier datasheet.
- Belly landing at 1.5 m/s sink, 5° nose-up, 50 % pad stroke. Nose-in at the stall speed with 50 % block stroke. These
  are the controller's calls.
- Bare-foam drag factor 1.15 (unverified).

## Payload note: SIYI UniPod MT11 refused by a pre-existing kit check

**Correction (kit-fix Task 12, 2026-12-05):** the MT11 now builds a kit in the EPP pod at the cap, 176.37 mm (1.5x the
117.58 mm sized pod). Kit-fix Task 8 measures the crutch rails exactly along the outline and trims free rail slivers
(ruling K-51), and the pod search also tries the cap pod itself (K-52); the pod scan already met K8 (K-49). Pinned in
`tests/test_pod_search_mt11.py`. The Raptor stays the reference payload at its datasheet mass; the MT11 is a supported
option. The original note follows, as written on 2026-11-25.

The SIYI UniPod MT11 (EO/IR, 0.5335 kg) is the named gimbal closest in mass to 0.5 kg and was tried first. With it
the pipeline converges and SITL passes, but the kit is refused: "C-1: a side rail beside the payload is 0.7 mm
wide, under the 8 mm crutch rail minimum". The 141.5 mm-wide MT11 does not leave the crutch side rails in a pod sized
at 114 mm. That check (R28) dates from 2026-11-20 (79ce889), and this branch does not change it. It is a candidate for
the kit-fix branch. The SIYI UniPod NV10 (same 141.5 mm body) is refused the same way. SIYI ZR10 and NextVision Raptor
fit.

## Other EPP outcomes pinned by tests

- An EPP tractor (`pod_boom_tractor`) stays allowed and gets a readable no-kit at the nose-in check (the chin bumper).
- The 1 kg / 2 h G1 hand-launch mission with an EPP wing gets a readable refusal (it does not close with an honest
  spar).
- The built-up golden snapshots are unchanged. The golden machinery uses explicit case lists, so it does not cover the
  new example.

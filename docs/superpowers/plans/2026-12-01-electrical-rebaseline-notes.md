# Electrical and avionics phase 2: re-baseline notes (2026-12-02)

These notes cover what moved when named avionics, the wiring model and individually placed parts replaced the
avionics allowance (plan `2026-12-01-electrical-avionics.md`, Tasks 1-7), and why. "Before" is master `a4cbc86` (the
branch base). "After" is `feat/electrical-avionics`. Every number was regenerated from the code, not edited by hand:

- sizing: `size_aircraft` on both checkouts (host);
- pipeline, kit and SITL: the reference designs through the full `python -m src.main --spec <case>.json` pipeline
  (OpenVSP/VSPAERO, CAD packing, kit, ArduPilot SITL + JSBSim) in Docker, on both checkouts. The image was rebuilt on
  2026-12-02 with the `lupa` dev dependency. All seven designs ran on the branch; on master six did, and g3's "before"
  comes from the phase-1 notes (it takes about an hour and stopped at the L/D gate there);
- golden snapshots: `scripts/regenerate_layout_golden.py`, host then Docker (adds `vsp_geometry`); the host test
  passes on the Docker-written texts;
- avionics baseline: `scripts/regenerate_avionics_baseline.py`;
- flight-control fixtures: `scripts/generate_flight_control_fixtures.py` (Docker; g1, g2, g1_vtail).

## Why the designs moved (all seven)

1. **Named parts replace the allowance.** The allowance (0.227 kg + 1 % of MTOW, 10 W + 0.4 W/kg) is gone.
   - Each design now carries:
     - a Cube Orange+;
     - a CubePilot Here3;
     - a 3DR CAN Airspeed DLVR with its pitot and tubing (fitted by default, user decision);
     - a power module;
     - a TBS Crossfire Nano RX;
     - the datalink's air unit.
   - Parts with no published draw count at named estimates (rulings R3, T3-4): flight controller 2.5 W, GPS 1 W,
     receiver 0.5 W, airspeed 0.1 W, module 0 W.
   - On every Group 1-2 design this is lighter than the allowance. Mass is 0.186 kg with the ARK PAB module (18 g) or
     0.308 kg with the CSKY 200 A PMU (140 g), against 0.33-0.57 kg before. Energy draw is 9.1 W (12.1 W maximum)
     against 11.2-20.6 W.
   - G3 goes the other way. Its 150 km radius needs the 5 kg / 120 W DTC BluSDR-200 (ruling R1), so its avionics are
     5.27 kg and 124 W (204 W maximum), against 3.04 kg and 119.5 W.
2. **Wiring is booked, systems shrink.** `SYSTEMS_FRACTION` drops from 0.05 to 0.03: servos and miscellaneous only
   (basis in `mass_model.SYSTEMS_FRACTION_BASIS`).
   - The wiring is booked from the geometric estimate. It uses the same runs, gauges and mass per metre as the routed
     wiring (ruling T5-1).
   - The estimate is 0.14-1.06 kg on Group 1-2. On G3 it is 6.3 kg, because the HV peak checks (rulings T5-6, T5-11)
     size the gauges.
3. **Parts placed one by one.** The lumped 124 x 93 x 62 mm tray is gone.
   - The GPS sits on a mast on the pod top.
   - The pitot sits at the nose on a pusher and on the wing on a tractor.
   - The receiver and the datalink sit in the bay.
   - The as-built pod follows from these parts and from the kit pod search (ruling T4-1).
4. **The real-OML interference fix** (this task, commit `a00d1f6`). OpenVSP's STEP imports as wire-edge compounds plus
   the solid. A boolean against the whole compound returned the probe itself.
   - Effect in Docker: the GPS mast and the GPS counted as two interferences at every wing station, so no design
     balanced.
   - The fix: the packer checks parts against the OML's solids only.
   - Host tests use a single-solid synthetic OML, so they never saw it.
   - Regression test on a real OML: `tests/test_oml_solids.py`.

## Per design: before -> after

Sizing figures (MTOW, group, avionics, sized pod, wiring estimate) come from `size_aircraft` with the default
assumptions. As-built figures (pod, routed wiring, static margin, kit, SITL) come from the Docker `--spec` run. A
design converged at iteration 0 unless the table says otherwise. Pods are D x L. Master has no wiring estimate and did
not record the as-built pod.

| Design | MTOW kg (group) | Avionics kg / W (energy) | Link / power module (after) | Wiring est. -> routed kg | Pod: master sized -> sized -> as built | SM | Kit | Pipeline / SITL |
|---|---|---|---|---|---|---|---|---|
| g1 | 4.446 -> 4.114 (G1) | 0.344 / 11.8 -> 0.186 / 9.1 | Doodle Labs Mini Mesh Rider / ARK PAB power module | 0.139 -> 0.167 (1.20x) | 129 x 904 -> 126 x 881 -> 169 x 881 mm | 0.110 -> 0.113 | no (C-1 crutch) -> **built, 0.870 kg** | converged, SITL pass -> converged, SITL pass |
| g2 | 24.824 -> 24.718 (G2) | 0.548 / 19.9 -> 0.308 / 9.1 | Mini Mesh Rider / CSKY GaN DroneCAN PMU (4S-14S) | 0.919 -> 0.956 (1.04x) | 229 x 1604 -> 229 x 1602 -> 269 x 1602 mm | 0.084 -> 0.110 | no (anti-rotation pin 356 -> 355 N) | not converged -> not converged: both stop at the critic, the as-built mass on the shell model 25.28 -> 25.15 kg, over the Group 2 line; the saved-fixture SITL runs in the Docker suite |
| g3 | 273.7 -> 291.0 (G3) | 3.04 / 119.5 -> 5.27 / 124.1 | DTC BluSDR-200 / CSKY PMU on the LV bus; HV 205.8 V sensing builder-supplied (R2) and a DC-DC to the LV bus (T5-5) | 6.28 (default sizing); 6.91 -> 7.00 (1.01x) at the last iteration | 510 x 3571 -> 521 x 3645 -> 574 x 4110 mm (last iteration) | - -> 0.147 (band 0.08-0.14) | no (Group 3) | not converged at L/D -> not converged after 8 iterations: L/D (VSPAERO 19.3 vs sizing 15.0, +29 %) and SM. The critic swings tail_volume_h 0.4 <-> 0.5 and the design balances only next to a packing jump (SM 0.045 / 0.147). The last iteration's sizing is 318.6 kg (critic reserve 0.15). No SITL either side |
| g1_vtail | 5.074 -> 4.700 (G1) | 0.351 / 12.0 -> 0.186 / 9.1 | Mini Mesh Rider / ARK PAB | 0.160 -> 0.216 (1.35x) | 135 x 945 -> 132 x 921 -> 175 x 921 mm | 0.088 -> 0.111 | built 1.129 -> built 1.110 kg | converged, SITL pass -> converged, SITL pass |
| g2_vtail | 26.498 -> 26.584 (G3) | 0.565 / 20.6 -> 0.308 / 9.1 | Mini Mesh Rider / CSKY PMU | 1.061 -> 1.246 (1.17x) | 234 x 1640 -> 235 x 1641 -> 291 x 1641 mm | 0.095 -> 0.099 | no (Group 3) | converged, SITL pass -> converged, SITL pass |
| g1_hand | 7.104 -> 7.084 (G1) | 0.371 / 12.8 -> 0.308 / 9.1 | Mini Mesh Rider / CSKY PMU | 0.255 -> 0.302 (1.19x) | 151 x 1057 -> 151 x 1056 -> 192 x 1056 mm | 0.110 -> 0.110 | no (aileron reversal 26.9 m/s, unchanged) | converged, SITL pass -> converged, SITL pass |
| g1_epp_hand | 3.080 -> 2.894 (G1) | 0.331 / 11.2 -> 0.186 / 9.1 | Mini Mesh Rider / ARK PAB | 0.157 -> 0.217 (1.38x) | 114 x 800 -> 112 x 784 -> 152 x 784 mm | 0.109 -> 0.111 | built 1.624 -> built 1.457 kg | converged, SITL pass -> converged, SITL pass |

Notes the earlier tasks attach, shown in the BOM/report whenever chosen:

- g3: R2's HV note plus the DC-DC line.
- Every design: the R3/T3-4 power estimates.
- No pitot allowance note on any design. Every design picks the 3DR CAN Airspeed DLVR, whose vendor mass includes the
  pitot and tubing (`mass_covers="complete"`), so the allowance is 0.
- None of the references chooses an inferred-range Boost pair, the BluSDR-6 (USB/RNDIS), or a battery current above
  every module's rating (T3-8/T5-12). `tests/test_avionics_report.py` covers each of those notes: the DC-DC and
  USB/RNDIS lines, the T5-12 builder current-sensor line, the "(inferred: see the notes)" link flag in the link budget
  and the report, and the pitot-allowance note when an allowance is booked.

SITL per design. Each figure is the last attempt, worst over the nominal, hot and sluggish plants. Limits: overshoot
< 20 %, settling < 3.0 s.

| Design | Before: roll, pitch (attempts) | After: roll, pitch (attempts) |
|---|---|---|
| g1 | 10.6 % / 2.52 s, 7.2 % / 2.48 s (2) | 8.4 % / 2.92 s, 5.6 % / 2.12 s (1) |
| g1_vtail | 8.8 % / 2.80 s, 9.5 % / 2.52 s (2) | 9.0 % / 2.84 s, 7.2 % / 2.28 s (2, gain scale 1.33) |
| g2_vtail | 9.8 % / 2.88 s, 8.9 % / 2.84 s (1) | 10.5 % / 2.92 s, 8.5 % / 2.80 s (1); transition loss 0.50 m |
| g1_hand | 5.9 % / 2.36 s, 8.0 % / 2.36 s (1) | 6.0 % / 2.40 s, 8.1 % / 2.40 s (1) |
| g1_epp_hand | 7.1 % / 2.76 s, 9.6 % / 2.44 s (1) | 7.1 % / 2.76 s, 10.5 % / 2.48 s (1) |

Every design flies with the airspeed sensor fitted (the default, user decision): `ARSPD_TYPE 8` (DroneCAN) and
`ARSPD_USE 1` in `ardupilot.param`. SITL overrides only the hardware types.

### What else moved each design, beyond the common causes

- **g1**:
  - 0.33 kg lighter, from the avionics and from systems + wiring at 3.0 % + 3.4 % of MTOW against 5 %.
  - The kit builds again: the C-1 / F-07 crutch refusal is gone on the new pod (169 mm as built, with the parts placed
    one by one).
  - With the kit, the as-built roll inertia is the kit's (0.081 kg m^2). The rate D-path cap now binds for G1, as it
    does for the V-tail (`test_kit_built_g1_caps_the_rate_d_path_like_the_vtail`).
  - Roll settling is 2.92 s against the 3.0 s limit.
- **g2**:
  - The lighter avionics are offset by 0.92 kg of booked wiring, so MTOW barely moves.
  - The kit is still refused at the anti-rotation pin. The shell mass model then puts the as-built mass over the
    Group 2 line (25.15 kg), the same stop as in the phase-1 baseline.
  - Accepted until the kit fix (user decision 2026-11-25: "accept, kit fixes later"). g2's non-convergence is a known
    stop, not a regression.
- **g3**: the BluSDR-200, the only link rated for 1.25 x 150 km = 187.5 km, and the HV wiring move MTOW 273.7 ->
  291.0 kg (sized). See the carried items.
- **g1_vtail**:
  - 0.37 kg lighter, as g1.
  - At the fixed station 0.45 the kit now builds where it was refused before (C-1 bed split). `VTAIL_NO_KIT_STATIONS`
    is empty (re-baselined, ruling T4-3 (a)).
- **g2_vtail**: the lighter avionics are offset by 1.06 kg of wiring. It stays Group 3, so no kit by rule. It has
  crossed the 25 kg line back and forth:

  | Point | MTOW kg | Group |
  |---|---|---|
  | master | 26.50 | 3 |
  | Task 3 | 24.77 | 2 |
  | Task 3, fix round 2 | 25.34 | 3 |
  | Task 5, fix round 1 | 27.18 | 3 |
  | now | 26.58 | 3 |
- **g1_hand**: almost unchanged. Its bus current is above the 60 A modules, so it takes the 140 g CSKY 200 A PMU,
  which cancels most of the avionics saving. The no-kit reason is unchanged.
- **g1_epp_hand**: 0.19 kg lighter. The EPP kit builds on the kit-grown pod (152 mm against the 112 mm sized pod,
  ruling T4-1).

## Carried items (ledger)

- **T4-3, EPP tractor pad 22.5 vs 20 mm: now consistent, no code change.**
  - The Task 5 masses moved the EPP tractor variant. The kit's belly pad and sizing's booked pad are both 20.0 mm, and
    `test_pad_thickness_steps_up_...` passes.
  - The variant still refuses its kit, honestly, at the nose block (FB-NOSE crush 0.435 MPa > 0.3 MPa). It is not a
    reference design.
- **T4-4, g1_epp_hand sized vs built pod: reported with the delta, not re-booked in sizing.**
  - Why: sizing runs before the BOM and the kit. The kit pod (`kit_pod.kit_fuselage_diameter_m`) depends on the BOM
    parts and the kit gates, so booking it in sizing needs a sizing <-> kit loop.
  - The built pod is already booked where the gates look:
    - the as-built mass uses the kit's parts and the grown pod, and the critic holds that mass against MTOW;
    - the OML aerodynamics (VSPAERO, the L/D gate) use the grown pod.
  - What this task added:
    - `CADArtifacts.fuselage_diameter_m` and `fuselage_length_m`, the pod as built;
    - the report's "Avionics and electrical" section shows sized vs built: g1_epp_hand 112 -> 152 mm, +40 mm.
  - The build sheet's spar note (`epp_kit.spar_note`) describes the spar at the built pod's joint and gives its mass
    against what sizing booked.
  - The EPP stiffness tests now build on the pod as built (`tests/test_epp_stiffness.py`). At sizing's own pod the
    spar insertion is 47 < 48 mm, and no kit is ever built there.
  - Result for g1_epp_hand: as-built mass 3.417 kg against the 2.894 kg MTOW.
- **g1_vtail station-0.45 pin**: re-baselined (see above).
- **G2 V-tail Group 3 and SM drift**: recorded above. SM after:

  | Design | SM |
  |---|---|
  | g1 | 0.113 |
  | g2 | 0.110 |
  | g1_vtail | 0.111 |
  | g2_vtail | 0.099 |
  | g1_hand | 0.110 |
  | g1_epp_hand | 0.111 |
  | g3 (last iteration) | 0.147 |

  All are inside the 0.08-0.14 band except g3.
- **G3 (experimental)**: balances only next to a packing jump. Recorded, not forced, no constant changed. Phase 1 also
  stopped G3 at the L/D gate.
- **Known pre-existing SITL issue** (G1 V-tail pusher and G1 electric, roll settling 6.0 s against 3.0 s on earlier
  master runs): **not reproduced.**
  - In today's image, fresh master runs pass: g1 roll settling 2.52 s, g1_vtail 2.80 s.
  - The branch runs pass too: g1 2.92 s, g1_vtail 2.84 s.
  - No gains or defaults were touched.

## As-built mass against MTOW (ruling T7-2: report only in this phase)

The critic gates the as-built mass on the group limit only. The as-built figure is shown in the report (the pipeline's
outside-±3 % note), and the gap is a known, pre-existing one. Master's figures come from the same Docker runs as the
"before" columns:

| Design | Master: as-built / MTOW kg | After: as-built / MTOW kg |
|---|---|---|
| g1 | 4.769 / 4.446 (+7.3 %) | 4.250 / 4.114 (+3.3 %) |
| g2 | 25.277 / 24.824 (+1.8 %) | 25.148 / 24.718 (+1.7 %) |
| g3 | not re-run | 330.987 / 318.563 (+3.9 %, last iteration) |
| g1_vtail | 5.234 / 5.074 (+3.2 %) | 4.941 / 4.700 (+5.1 %) |
| g2_vtail | 26.847 / 26.498 (+1.3 %) | 29.165 / 26.584 (+9.7 %) |
| g1_hand | 7.488 / 7.104 (+5.4 %) | 7.387 / 7.084 (+4.3 %) |
| g1_epp_hand | 3.619 / 3.080 (+17.5 %) | 3.417 / 2.894 (+18.1 %) |

- g1_epp_hand's gap was already +17.5 % on master. The kit's EPP blocks, overwrap and grown pod are heavier than
  sizing's analytic booking.
- For a hand-launch design, +18 % mass is about +9 % stall speed (V ~ sqrt(m)).
- g2_vtail's gap grew from +1.3 % to +9.7 %: its shell-model pod is wider as built (291 mm against 235 mm sized).
  - **Correction (kit-fix Task 12, 2026-12-05):** the gap is the battery cell choice, not the pod: 14.26 kg built
    against 11.91 kg sized, with 12.10 kg the lightest pack (kit-fix spec 2026-12-02, section 1; fixed by kit-fix
    Step 1, which books the re-picked rounded pack in sizing).

## RC-loss SITL scenario (Task 6 script, SCR_ENABLE 1)

A scratch harness flew the converged g1 run's records in arduplane + JSBSim:

- the generated `ardupilot.param` (`SCR_ENABLE 1`, `THR_FAILSAFE 2`);
- the SITL overrides with `SCR_ENABLE 1` (the acceptance flight keeps 0);
- `scripts/rc_loss_rtl.lua`.

The flight: an FBWA take-off, 8 s in FBWA, then RC cut (overrides released and `SIM_RC_FAIL 1`).

- **Result:** the script printed `rc_loss_rtl.lua loaded` at boot. 4.3 s (sim) after the cut the mode went FBWA (5) ->
  RTL (11), with `RC lost: returning (mode 11)`.
- **Timing:** the override timeout and RC-failsafe detection, then the 3 s debounce, timed on `millis()` (the real
  uint32 userdata path).

## Final-review fixes (2026-12-02, after `be5717a`)

The final whole-branch review's I1/I2 and M1-M11 (rulings F-1, F-2) moved every design again. "Before" below is the
Task 7 table above; "after" is `size_aircraft` (host) and the Docker `--spec` pipeline on the fix commit. Goldens
(host then Docker), the avionics baseline and the g1/g2/g1_vtail flight-control fixtures were regenerated once with the
project scripts.

Why they moved:
- **Regulated rails (F-1).** No Doodle Labs page and no payload or companion page states an input voltage, so the
  datalink (Mini Mesh Rider on every Group 1-2 design) and the payload now take a builder-supplied regulated rail. Each
  rail books a regulator estimate (10 g + 0.5 g/W) on its input run, in sizing and in the routed wiring. Group 1-2: two
  rails, about 31-39 g. g3: the BluSDR-200 (12-32 V) is fed straight from the 25.2 V LV bus, and the 300 W payload takes
  a 160 g rail.
- **Analog power module on the Cube (F-2).** The Cube's power ports are analog, so the I2C ARK PAB module is no longer
  selectable there. g1, g1_vtail and g1_epp_hand move from the ARK PAB (17.9 g) to the Holybro PM06 V2-14S (24 g,
  `BATT_MONITOR 4` with its divider). g1_hand takes the PM06 too: its matched pack moved from 3S (63.0 A, over every
  60 A module, so the 140 g CSKY) to 4S (49.5 A), and that drops 116 g of module, so the design is 0.23 kg lighter.
  The pack change comes from the propulsion matching's discrete trade on the new masses; it was not forced.
- **One current basis (M5)** and the 24 AWG row (M4) shift a few gauges. The EPP crush check now also samples each
  spar step. This was found by the re-baseline: the peak sits just outboard of a step, and it changes no kit.

| Design | MTOW kg (group): Task 7 -> now | Power module now | Wiring est. -> routed kg | SM | Kit | Pipeline / SITL (roll, pitch; attempts) |
|---|---|---|---|---|---|---|
| g1 | 4.114 -> 4.199 (G1) | PM06 V2-14S | 0.171 -> 0.204 (1.20x) | 0.112 | built | converged; SITL pass 8.4 % / 2.96 s, 5.6 % / 2.08 s (1) |
| g2 | 24.718 -> 24.818 (G2) | CSKY PMU | 0.959 -> 1.004 (1.05x) | 0.110 | no (anti-rotation pin 356 N) | not converged: as-built 25.22 kg on the shell model, over the Group 2 line (the same known stop) |
| g3 | 291.0 -> 292.95 (G3) | CSKY PMU on the LV bus | 7.38 -> 7.98 (1.08x) at the last iteration | 0.137 | no (Group 3) | not converged after 2 iterations at L/D (VSPAERO 19.7 vs sizing 15.0, +31 %, ruling T7-1); last-iteration sizing 315.3 kg; no SITL |
| g1_vtail | 4.700 -> 4.797 (G1) | PM06 V2-14S | 0.193 -> 0.252 (1.31x) | 0.112 | built | converged; SITL pass 8.8 % / 2.84 s, 7.3 % / 2.28 s (2) |
| g2_vtail | 26.584 -> 26.701 (G3) | CSKY PMU | 1.101 -> 1.293 (1.17x) | 0.100 | no (Group 3) | converged; SITL pass 10.5 % / 2.92 s, 8.4 % / 2.80 s (1) |
| g1_hand | 7.084 -> 6.854 (G1) | PM06 V2-14S (was CSKY) | 0.283 -> 0.319 (1.13x) | 0.110 | no (unchanged reason) | converged; SITL pass 6.0 % / 2.40 s, 7.8 % / 2.44 s (1) |
| g1_epp_hand | 2.894 -> 3.015 (G1) | PM06 V2-14S | 0.191 -> 0.253 (1.32x) | 0.110 | built | converged; SITL pass 7.0 % / 2.76 s, 10.1 % / 2.40 s (1) |

Links are unchanged on every design. Parameter changes: `BATT_MONITOR 4` with `BATT_VOLT_MULT` / `BATT_AMP_PERVLT` on
the Cube designs that had `BATT_MONITOR 21`. An ARK design with the ARK PAB module also gets `BATT_I2C_BUS 1` (no
reference design uses the ARK stack).

RC-loss SITL (M7): `tests/test_sitl_rc_loss.py` (Docker only) now commits the scenario. It covers FBWA -> RTL and
QuadPlane QHOVER -> QRTL after an RC cut, AUTO continuing on the RC cut, and, with the GCS heartbeat stopped too, AUTO
held for 45 s then RTL within FS_LONG_TIMEOUT 60 s + 15 s (sim time). The cut is `SIM_RC_FAIL 1` with the overrides
released once. The pilot must then stop sending override messages, because ArduPilot counts each one as fresh RC input.

Pinned tests re-baselined with dated comments: `test_epp_performance` (2.894 -> 3.015 kg, spar), `test_epp_requirements`
(legacy record 4.114 -> 4.199 kg, battery 4S8P -> 4S5P 21700), `test_sizing` (C-rate 28.7 -> 31.3 kg; the 5C case
stays 20.4 kg). `test_reversed_ruddervator_fails_sitl` also accepts a StepAnalysisError: on the new fixture, the
reversed panel leaves the commanded step too small to analyse, which is a flight failure, not a setup problem.

## Tuned constants (spec 6.8)

None: no controller's-call constant changed in Task 7. The one change needed for the designs to close in Docker was
the OML-solids defect fix above, which is a bug fix, not a tuning.

## Test re-baselines (deliberate, this task)

- `tests/data/golden/propulsion_matching/*`: g1 now stores its built kit instead of a refusal.
- `tests/data/avionics_baseline.json` and `tests/data/flight_control/{g1,g2,g1_vtail}`.
- Pinned numbers, each with a dated comment:

  | Test | What is pinned |
  |---|---|
  | `test_epp_performance` | EPP example masses and spar |
  | `test_epp_requirements` | the legacy record re-run |
  | `test_sizing` | C-rate 28.7 / 20.3 kg; specific energy 28.0 kg |
  | `test_fabrication_tubes` | G1 insertion: 3.89 diameters |

  The C-rate fast case rises 16.7 -> 20.3 kg. Its heavier matched lift set (2.31 against 1.31 kg) and 0.98 kg of
  wiring gauged for the 5C hover currents outweigh the lighter avionics.
- `MATCHED_NO_KIT_REASONS` drops g1, with a new `test_g1_builds_its_kit_again`. `VTAIL_NO_KIT_STATIONS` is now empty.

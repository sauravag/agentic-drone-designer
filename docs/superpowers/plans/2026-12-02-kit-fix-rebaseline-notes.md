# Kit fix: re-baseline notes (one section per step)

Plan `2026-12-02-kit-fix.md`, spec `docs/superpowers/specs/2026-12-02-kit-fix-design.md`. "Before" is master
`1b5fc51` (the branch base). Every number was regenerated from the code, not edited by hand.

## Step 1 (2026-12-03): re-picked rounded pack, datasheet payloads (spec §5.1; plan Tasks 1-4)

What Step 1 changed (commits `b4a3e73..409b64d`):
- **Payload booking (ruling K1; user decisions 2026-12-02).** A named payload books its datasheet mass and power: the
  EPP's NextVision Raptor is booked at 0.64 kg / 7 W, not the edited 0.5 kg. A Custom payload books the stated mass
  and power exactly; the generic catalogue class the BOM picks is a size and power reference in the parts list only.
  The SIYI NV10 catalogue mass is 498 g (no reference design carries it).
- **One pack rule (K3).** `packs.lightest_pack` is the matcher's `_cell` rule. The pack is re-picked in the matched
  cell's voltage class at the matched series count, so the bus voltage and the matched set stay valid.
- **Pack loop (K2).** It runs inside each matched propulsion pass. It books the rounded pack (cell × series × parallel,
  mass, energy) and re-sizes until the pack repeats (K-6). A pack cycle resolves to a self-consistent member (K-10).
  There is no warm start (K-9). The budget is 12 propulsion passes × (1 + 12) = 156 sizings (K-12).
- **C-rate honoured (K-5, K-13, K-15, K-16).** `build_pack` caps the per-cell current at
  min(cell rating, `liion_max_c_rate` × Ah). The matcher ranks each chemistry at max(energy-limited,
  current-limited) continuous mass (electric sets only), so the 3C Li-ion default can now change series and cell picks.
- **Wiring estimate basis (K-11, K-14).** The battery, node, in-line module, wing and tail runs are placed from
  sizing's CG station, and a boom-end pusher motor at the sizing propeller x. The avionics bay stays at the pod centre.

How the numbers were produced:
- Sizing and BOM: `size_aircraft` + `select_bom` on both checkouts (host). Master came from a detached worktree of
  `1b5fc51`.
- Pipeline: the seven `tests.reference_designs.CASES` through the full Docker `--spec` pipeline with SITL on
  (`isr-forge:latest`, `-e PYTHONPATH=/app`). Specs and run folders are in the scratchpad at `kitfix/step1/`.
- Master as-built figures come from the kit-fix probe runs (`kitfix/runs2`, master, no SITL) for g1, g2, g2_vtail and
  g1_epp_hand. Master SITL and kit results come from the electrical notes' final-review table, which is master
  `1b5fc51`.
- Regenerated once:
  - the flight-control fixtures (Docker; g1, g2, g1_vtail);
  - then the goldens (host, then Docker, which adds `vsp_geometry`);
  - then the avionics baseline.

  The fixtures went first because the golden `params`/`jsbsim` snapshots are built from the saved fixtures.
  `tests/golden.py` `NEW_SIZING_KEYS` drops `payload_name` and the booked-pack fields, so they now join the sizing
  comparison.

### Per design: before (master 1b5fc51) -> after

The reserve is `critic.installed_reserve`: before, against the master BOM pack; after, against the booked pack, which
equals the BOM pack. Pods are D × L in mm. The as-built gap is as-built / sized MTOW − 1.

| Design | MTOW kg (group) | Matched set; pack (series × parallel) | Battery kg (sized -> BOM) | Reserve | Payload booked |
|---|---|---|---|---|---|
| g1 | 4.199 -> **4.278** (G1) | 4S 2212-966KV, 21700 power 4.2Ah 4S5P -> 2S 2212-1713KV, 18650 high-drain 2.5Ah 2S16P | 1.412 -> 1.511 BOM; now 1.441 = 1.441 | 25.2 % -> 20.5 % | 1.0 kg stated (BOM class LiDAR 1.2 kg as reference, both) |
| g2 | 24.818 (G2) -> **25.107 (G3)** | 12S 5025-203KV; 18650 power 3.0Ah 12S17P -> 18650 high-drain 2.5Ah 12S20P (matched cell 21700 balanced 4.5Ah) | 10.661 -> 11.017; now 10.801 = 10.801 | 22.6 % -> 20.2 % | 3.0 kg stated |
| g3 | 292.950 -> **294.466** (G3) | LiPo pouch 1.3Ah 50C 49S35P -> LiPo pouch 5Ah 25C 49S9P (matched cell 1.3Ah 50C) | 52.104 -> 53.221; now 52.636 = 52.636 | 10 % fuel (hybrid) | 20.0 kg stated (BOM class 28 kg turret as reference) |
| g1_vtail | 4.797 -> **5.044** (G1) | 4S 2212-966KV both; 18650 high-drain 2.5Ah 4S9P -> 18650 power 3.0Ah 4S8P | 1.618 -> 1.621; now 1.729 = 1.729 | 20.1 % -> 22.3 % | 1.0 kg stated |
| g2_vtail | 26.701 -> **27.586** (G3) | 12S 5025-203KV; 4680 22Ah 12S3P -> 18650 power 3.0Ah 12S19P | 11.912 -> 14.257; now 12.313 = 12.313 | 33.2 % -> 20.2 % | 3.0 kg stated |
| g1_hand | 6.854 -> **6.908** (G1) | 4S 2814-1009KV, 18650 power 3.0Ah 4S10P -> 3S 2814-1342KV, 18650 high-drain 2.5Ah 3S15P | 1.980 -> 2.161; now 2.026 = 2.026 | 26.7 % -> 21.7 % | 1.0 kg stated |
| g1_epp_hand | 3.015 -> **3.547** (G1) | 4S 2212-966KV both; 18650 power 3.0Ah 4S4P both | 0.802 -> 0.865; now 0.865 = 0.865 | 25.7 % -> 23.1 % | Raptor 0.5 kg edited -> **0.64 kg datasheet** |

| Design | Pod: sized -> built (before -> after) | As-built kg (gap), before -> after | Margin to 24.95 / 30 kg (sized; as built) | Kit before -> after | Pipeline / SITL after (roll, pitch: overshoot / settling; attempts) |
|---|---|---|---|---|---|
| g1 | 127×887 -> 166×887; now 128×893 -> 164×893 | 4.374 (+4.2 %) -> 4.129 (−3.5 %) | 20.67 / 25.72; 20.82 / 25.87 | built 0.873 kg -> **built 0.876 kg** | converged (it. 0); SITL pass 7.8 % / 2.84 s, 5.5 % / 2.16 s (1). Before: 8.4 % / 2.96 s |
| g2 | 229×1604 -> 269×1604; now 230×1610 -> 267×1610 | 25.219 (+1.6 %) -> 25.070 (−0.1 %) | **−0.157** / 4.89; **−0.120** / 4.93 | no (anti-rotation pin 356 N) -> **no (Group 3: laser-cut covers Group 1–2 only)** | **converged** (was: not converged, as-built over the Group 2 line); SITL pass 10.7 % / 2.72 s, 8.6 % / 2.84 s (1) |
| g3 | sized at defaults 522×3653 -> 523×3659; now 537×3760 at the last iteration, built 574×4111 | before: not recorded (last-iteration sizing 315.3); after: 323.35 (+1.2 % on the last iteration's 319.61) | n/a (Group 3, about 270 kg over) | no (Group 3) -> no (Group 3) | not converged after 1 critic iteration at L/D (VSPAERO 19.5 vs sizing 15.0, +29.5 % on the unrounded figures, the known T7-1 stop; was 2 iterations). The last iteration (tail_volume_h 0.4, reserve 0.15) sizes 319.61 kg on LiPo 1.3Ah 50C 50S32P. SM 0.136. No SITL either side |
| g1_vtail | 132×921 -> 175×921 (electrical notes); now 135×943 -> 170×943 | not recorded -> 4.952 (−1.8 %) | 19.91 / 24.96; 20.00 / 25.05 | built -> **built 1.130 kg** | converged (SM 0.093); SITL pass 8.2 % / 2.76 s, 10.1 % / 2.64 s (2 attempts, as before). Before: 8.8 % / 2.84 s (2) |
| g2_vtail | 235×1644 -> 291×1644; now 237×1662 -> 278×1662 | 29.237 (+9.5 %) -> 27.545 (−0.1 %) | −2.636 / 2.41; −2.595 / 2.46 | no (Group 3) -> no (Group 3) | converged; SITL pass 9.7 % / 2.88 s, 7.9 % / 2.64 s (1). Before: 10.5 % / 2.92 s |
| g1_hand | 151×1056 -> 192×1056 (electrical notes); now 150×1047 -> 191×1047 | not recorded -> 6.932 (+0.4 %) | 18.04 / 23.09; 18.02 / 23.07 | no (aileron reversal) -> no (aileron reversal 27.4 m/s, needs above 29.0 m/s) | converged; SITL pass 5.8 % / 2.36 s, 8.3 % / 2.36 s (1). Before: 6.0 % / 2.40 s |
| g1_epp_hand | 114×795 -> 153×795; now 120×839 -> 166×839 | 3.519 (+16.7 %) -> 4.047 (+14.1 %) | 21.40 / 26.45; 20.90 / 25.95 | built 1.513 kg -> **built 1.877 kg** | converged; SITL pass 6.9 % / 2.68 s, 9.1 % / 2.32 s (1). Before: 7.0 % / 2.76 s |

Measured pack passes, from `SizingOutput.pack_passes` in the Docker runs: 1 on every design except g2_vtail and g1_hand (2). No
pack cycle note appears on any reference. No design reached the pass cap.

Hand-launched designs: both re-close. g1_hand and g1_epp_hand sit at the 8.33 m/s hand-launch stall cap (wing sized
to it), with MTOW 6.91 and 3.55 kg against the 9.07 kg hand-launch ceiling (margins 2.16 and 5.52 kg).

### Why each design moved

- **g1 (+0.079 kg).**
  - Matched set: at the pack-booked mass the matcher picks the 2S 2212-1713KV set. Its storage estimate is 217 -> 228
    Wh at 2S (Task 3 review: the bus, KV and ESC agree).
  - Pack: the lightest rounded pack in that class is 18650 high-drain 2S16P, 1.441 kg, against sizing's old
    continuous 1.412 kg.
  - Wiring estimate: 0.171 -> 0.198 kg. The 2S currents are higher, and the estimate now uses the K-11 CG-station
    basis.
  - Both compound through sizing. The installed reserve falls from 25 % to 20.5 %: the pack is now sized, not
    rounded after.
- **g2 (+0.289 kg, G2 -> G3).**
  - Pack: the booked 12S20P (10.801 kg) replaces the continuous 10.661 kg estimate. K3 re-picks it from the matched
    21700 balanced cell's class: sizing needs 2156 Wh (peak 5006 W), which the booked pack's 2160 Wh covers; the
    21700 balanced pack would need 12P, 11.66 kg.
  - Wiring estimate: 0.959 -> 1.034 kg (K-11).
  - Group: sized 25.107 kg is 0.157 kg over the Group 2 line. By the plan's constraint it reports Group 3 truthfully,
    and the kit gate refuses it for its group.
  - Pipeline: the run now converges. It is judged against the Group 3 limit, and it is no longer refused as a Group 2
    design with a 25.22 kg as-built mass.
  - As-built: lighter (25.219 -> 25.065 kg), because master's BOM pack (18650 power 12S17P, 11.017 kg) was heavier
    than the pack now booked.
- **g3 (+1.516 kg at defaults).**
  - Pack: the re-picked 49S9P of the 5Ah 25C pouch (52.636 kg) replaces the continuous 52.104 kg. The hybrid buffer
    keeps energy-only ranking (K-15); `build_pack` still honours the C-rate.
  - Wiring estimate: 6.82 -> 7.10 kg (K-11).
  - The pipeline stop is the known L/D gate (T7-1), unchanged.
- **g1_vtail (+0.247 kg).** Whole-string energy rounding, not the C-rate (Task 3 re-review 2 correction).
  - The pack-free design needs 328.5 Wh. 18650 high-drain 4S9P holds 324 Wh, so the lightest rounded pack is 18650
    power 4S8P: 346 Wh, 1.729 kg, against the continuous 1.618 kg.
  - Booking it sizes 5.044 kg, where the pick repeats.
  - Wiring estimate: 0.193 -> 0.242 kg (K-11).
- **g2_vtail (+0.885 kg).**
  - Pack: the booked 18650 power 12S19P (12.313 kg) replaces the continuous 11.912 kg. The 3C cap honoured in
    `build_pack` (K-5) moves the pick from 18650 energy 12S16P (Task 3, round 1) to the power cell.
  - Wiring estimate: 1.101 -> 1.373 kg (K-11).
  - As-built gap: closes from +9.5 % to −0.1 %. Master's BOM rebuilt the matched 4680 cell at sizing's energy (12S3P,
    14.257 kg). That was the spec §1 "battery cell choice" finding.
- **g1_hand (+0.054 kg).**
  - Matched set:
    - Master cycled between 3S 2814-1342KV and 4S 2814-1009KV, and the old rule took the heavier 4S set.
    - On the branch the matcher ranks each chemistry at its current-limited mass at the honoured 3C (K-13).
    - With no warm start (K-9), the passes settle on the 3S set, with no cycle.
  - Pack: the booked 18650 high-drain 2.5Ah 3S15P (2.026 kg), in 2 pack passes.
  - Power module (K-21, fix round 1): the 3S pack is below the CSKY's 4S-14S range, so it books the 24 g PM06
    (2S-14S). At a11817f it booked the 140 g CSKY and sized to 7.370 kg. With the PM06, the lighter aircraft draws no
    more than the PM06's 60 A, so no builder-sensor note appears.
  - Wiring estimate: 0.283 -> 0.275 kg.
- **g1_epp_hand (+0.531 kg).**
  - Payload: the Raptor is booked at its 0.64 kg datasheet mass (K1, user decision), +0.14 kg direct.
  - Pack: the rounded 4S4P (0.865 kg) replaces the continuous 0.802 kg.
  - Wiring estimate: 0.191 -> 0.236 kg.
  - Compounding: an EPP wing scales hard with mass. Wing 0.562 -> 0.708 kg, tail 0.239 -> 0.322 kg, and the root spar
    steps 16 -> 18 mm.
  - It still closes as a hand launch (above). The kit builds in the pipeline (1.877 kg).

### Findings recorded, not forced

1. **The EPP's sized pod cannot seat its 18 mm root spar.** The insertion is 52 mm against the 54 mm needed. The kit
   builds only because its pod is wider (166 vs 120 mm). Sizing books the spar without the insertion check. Step 3
   (pod fed back into sizing) is where sized and built pods meet.
   - New test: `test_foam_parts::test_reference_pusher_spar_does_not_seat_in_its_sized_pod`.
   - The note tests that need sizing's own pod to build a spar now run on a lighter flight of the same example
     (0.75 h, 2.97 kg, 16 mm spar; `LIGHT_EPP_ENDURANCE_H`), as the kit tests use `KIT_VARIANTS`.
2. **EPP blocks: booked 17.5 / 45 mm, built 17.5 / 40 mm.** Sizing books the nose block on its sized pod; the kit sizes
   it on the wider kit pod. Before, both sat at the 20 / 40 mm minimums. The build sheet carries the block note.
   `test_foam_checks` now pins both pairs instead of asserting that they are equal.
3. **Fixed in fix round 1 (K-17).** The CAD as-built mass placed the BOM's generic payload class, not the booked Custom
   payload (G1 1.2 against 1.0 kg; G3 28 against 20 kg; master did the same). See "Fix round 1" below.
4. **Fixed in fix round 1 (K-21).** g1_hand booked the CSKY GaN PMU, rated 4S-14S, on a 3S pack.
5. **g1's SITL roll settling** was 2.92 s against the 3.0 s limit at a11817f (2.96 s on master). After fix round 1 it
   is 2.84 s.

### Fix round 1 (2026-12-03): rulings K-17, K-20 and K-21

The tables above show the values after this round. The deltas against the first re-baseline (a11817f) are below.

**K-17: the aircraft is built with the booked payload.**
- `SelectedBOM.payload` stays the parts-list line: a named model's row, or the generic class matched to a Custom
  payload.
- The new optional `SelectedBOM.payload_booked` is the class envelope at the stated mass and power, from the new
  `ComponentNeeds.payload_booked_power_w`. `SelectedBOM.built_payload` resolves both, and a saved bom.json without the
  field falls back to the line.
- Placement (`placed.payload`, used by the packer, the kit gate and the GPS-mast bands), the routed payload feed
  (`wiring.routed_wiring`) and `total_hardware_mass_kg` all read `built_payload`.
- The parts-list row reads "Custom payload (<class> envelope)" at the built mass.
- The pipeline's class note now says "the design is sized and built at the stated X kg"; it no longer says the
  aircraft is heavier.
- Sizing does not move, because it already booked the stated values. The as-built figures do:

| Design | As-built kg (gap): a11817f -> now | Why |
|---|---|---|
| g1 | 4.340 (+1.5 %) -> 4.129 (−3.5 %) | LiDAR class 1.2 kg -> stated 1.0 kg; the routed payload feed carries the stated 15 W, not the class's 25 W |
| g2 | 25.065 -> 25.070 | class 3.0 kg = stated 3.0 kg; only the feed's power changes |
| g3 | 331.73 (+3.8 %) -> 323.35 (+1.2 %) | turret class 28 kg -> stated 20 kg |
| g1_vtail | 5.153 (+2.2 %) -> 4.952 (−1.8 %), SM 0.111 -> 0.093 | as g1; the lighter nose moves the CG aft, still inside the band |
| g2_vtail | 27.553 -> 27.545 | as g2 |
| g1_epp_hand | unchanged | a named model: the line is already the datasheet row |

- g1 and g1_vtail are now built below their sized MTOW, because sizing's structure and systems allowances are larger
  than the parts placed. Step 3's as-built ledger is where that gap closes.
- g3: on the real OML the pipeline still balances at the critic's second iteration (SM 0.136) and still stops at L/D.
  On the host's synthetic OML the balance search now ends at a packing jump (SM 0.030 at wing station 0.425 and 0.352
  at 0.431; with the 28 kg class it balanced at 0.425, SM 0.095). Three tests record this instead of forcing it:
  `test_aero_cad`'s g3 balance case and its packing-jump test, and `test_wiring`'s balanced-g3 comparison.

**K-21: power modules carry a sourced minimum input voltage.**
- `PowerModule.min_voltage_v` is optional. None means unsourced, and then no lower bound applies. Pages read
  2026-12-03:
  - ARK PAB: "5.8V Minimum Input Voltage at 6A Out", so 5.8 V;
  - PM06 V2-14S manual: "Input voltage: 2S-14S";
  - CSKY page: "Voltage Input: 4S-14S (HV)".
- A cell-count rating nS is read as n × 3.3 V (`RATED_MIN_CELL_V`, the lowest end-of-reserve loaded cell voltage the
  tool books), so a pack of n or more cells passes.
- `select_power_module` drops the modules rated above the pack's end-of-reserve loaded voltage before its three
  branches run:
  - the eligible branch;
  - the HV branch, which keeps R2's note;
  - the over-current branch, which keeps T3-8's note.
- When no module is rated that low, the lightest readable module is booked with a builder-supplied sensing note
  (`LOW_BUS_NOTE`). Pass 0 checks against a 6S Li-ion pack at its loaded voltage.
- `CATALOG_VERSION` goes 11 -> 12. MERGE NOTE: master's cost branch also used 11; renumber on merge.
- Only g1_hand moves (the other six size identically):
  - 7.370 -> 6.908 kg, on 3S 18650 high-drain 2.5Ah 3S15P (2.026 kg, 2 pack passes);
  - the CSKY (140 g, 4S-14S) gives way to the PM06 (24 g, 2S-14S);
  - the lighter aircraft stays within the PM06's 60 A, so no sensor note appears;
  - as-built 6.932 kg (+0.4 %); aileron reversal 27.4 m/s, so still no kit;
  - SITL pass, roll 5.8 % / 2.36 s.

**K-20, then K-22:** the explorer budget goes from 20 s to 30 s, then to 45 s in fix round 2 (see "Tuned
constants").

**Review items:**
- `test_foam_checks` carries a STEP 3 marker. Plan Task 13/14 restores the booked == built block equality; Task 17
  checks it.
- `test_packs`' stale g2_vtail test name is renamed.
- The g2 "sized 2160 Wh" wording is corrected: sizing needs 2156 Wh, and the booked pack holds 2160 Wh.
- `test_agent`'s over-group case is now its own test.

New tests: `tests/test_built_payload.py` (K-17, 7 tests) and `tests/test_power_module_min_voltage.py` (K-21, 8
tests). `test_database` (BOM total: `built_payload`) and `test_pipeline` (the class-note wording) are re-baselined.

### Test re-baselines (deliberate, this step)

- **Data files:**
  - `tests/data/golden/propulsion_matching/*`, regenerated on the host, then in Docker: g1, g2 and g3 sizing and
    layout; g1 and g2 params, jsbsim and vsp_geometry; the g1 and g1_kit kits; g2's kit refusal (now Group 3).
  - `tests/data/avionics_baseline.json`.
  - `tests/data/flight_control/{g1,g2,g1_vtail}`.
- **`tests/golden.py`:** the booked-pack fields and `payload_name` join the comparison.
- **Pinned values,** each commented "Step 1 re-baseline (kit-fix spec §5.1)":

  | Test | What moved |
  |---|---|
  | `test_epp_performance` | MTOW 3.015 -> 3.547 kg, structure masses, spar 16 -> 18 mm root (socket 18 -> 20 mm), torque, deflection, reversal 29.6 -> 30.2 m/s, pad 20 -> 17.5 mm, nose 40 -> 45 mm |
  | `test_epp_requirements` | the legacy G1 record: 4.199 -> 4.278 kg, battery 1.412 -> 1.441 kg; BOM 18650 high-drain 2S16P, ESC 60A 2S, 2212-1713KV |
  | `test_fabrication_kit` | `MATCHED_NO_KIT_REASONS["g2"]`: the pin -> "laser-cut construction covers Group 1" |
  | `test_fabrication_tubes` | G1 insertion 3.89 -> 3.94 diameters (tolerance unchanged) |
  | `test_foam_checks` | the EPP's booked and built block pairs pinned (finding 2) |
  | `test_foam_parts` | the light flight for the 3 note tests; one new test (finding 1); the block-note test also asserts the reference's note |
  | `test_packs` | G1's matched cell: 21700 power 4.2Ah -> 18650 high-drain 2.5Ah |
  | `reference_designs` | the g1_kit comment: 3.93 -> 3.99 kg |
  | `test_agent` | the over-the-group gate case uses the Group 2 `legacy_g2` record (the g2 fixture is now Group 3) |
  | `test_pack_loop` | the pre-pack-loop G2 record is the regenerated fixture with the pack-loop keys removed |
  | `test_ui` | the explorer searches without its 20 s wall-clock budget (in Docker, loaded, the budget cut the hybrid option) |
  | `test_avionics` | comment only (the data is regenerated) |
- No tolerance was loosened, and no skip or xfail was added.
- Gates: host 0 failed (2358 passed, 29 skipped); Docker 0 failed (2387 passed, 1 skipped). After fix round 1: host
  0 failed (2374 passed, 29 skipped); Docker 0 failed (2403 passed, 1 skipped).

### Tuned constants (spec 6.8)

`MAX_PACK_PASSES` is 12 (ruling K-12, Task 3).

`explorer.CLOSURE_BUDGET_S` goes from 20 s to 30 s (ruling K-20, Task 4 fix round 1), then to 45 s (ruling K-22, fix
round 2: about a third of headroom over the measured full search). The pack loop makes each sizing slower, and the
explorer's wall-clock budget had started dropping levers:

| Measurement (REQ_FAILED's closure search, host) | Master `1b5fc51` | Branch (pack loop) |
|---|---|---|
| Review, idle, 20 s budget: wall time | 18.2 s | 25.5 s |
| Review: evaluations done | 21 of 21 | 18 of 21 (`liion_max_c_rate` cut: "not evaluated (time budget)") |
| Review: mean / max per evaluation | 0.87 / 4.8 s | 1.42 / 9.9 s (about 1.6x / 2x) |
| Task 4, idle: 20 s budget / no budget | - | 28.2 s / 36.4 s |
| Fix round 2, idle, 30 s budget | - | 34.0 s, 20 of 21 evaluations; `liion_max_c_rate` still cut |
| Fix round 2, idle, 45 s budget (3 runs) | - | 33.8 / 33.5 / 33.4 s; 8 of 8 levers, 21 of 21 evaluations, none cut |

- The deadline overruns because a probe in flight is not interrupted.
- Under load (the Docker suite) the 20 s budget also cut the hybrid option. The UI tests now search without the clock
  (6ff4aad), as `tests/test_explorer.py` does.
- Correction (fix round 2): fix round 1 said an idle host evaluates every lever at 30 s. That was wrong: its count
  read the wrong field, so it found no cut lever. The full search takes about 33.4-34 s idle, so a 30 s budget still
  cuts `liion_max_c_rate`. At 45 s every lever and evaluation runs.
- `tests/test_explorer_budget.py` pins the full search by lever (8) and evaluation (21) count, without a clock, and
  checks the budget keeps 1.3x headroom over the measured 33.8 s.
- A heavily loaded machine can still cut the last levers; the explorer reports each as "not evaluated (time
  budget)".
- Cost: the explorer is slower.

## Master merge (2026-12-03): cost estimate (f775ee2) into feat/kit-fix (ruling K-23)

Text conflicts were resolved as K-23 says: CATALOG_VERSION 13, master's payload tuples with NV10 0.498 kg, power
modules with min_voltage_v, payload_part with `reference_price_usd`, and imports and tests combined. Semantic fixes
(each its own commit, test first): the cost price key keeps the legacy " (edited)" suffix locally; the cost wiring
rebuild passes the propeller diameter and the booked pack's length to `wiring_geometry` and uses the booked payload
power; the cost payload line prices `bom.payload_booked`. No sizing, BOM, kit or golden snapshot moved: the merge
changes only cost figures.

| What moved | Before -> after | Mechanism |
|---|---|---|
| Cost wiring rebuild (R8), all 7 refs | did not match `estimated_wiring_kg` (g1 0.188 vs 0.198 kg) -> matches to 1e-9 | kit-fix's pack-length and propeller arguments are now passed (K-11) |
| g1 cost wiring | 12/18/26 AWG, XT60 x2 -> 8/10/18/26 AWG, AS150 + XT90 | g1 is 2S16P on kit-fix (Task 3 re-match): about 45 A on the battery lead |
| 12 AWG whole-unit and bulk-spool tests | g1 -> g1_vtail (need 2.061 m: $7.20-$12.87) | g1 has no 12 AWG run any more |
| g3 HV connector classes | 232 / 74 A -> 234 / 75 A | 49S9P pack (kit-fix pack loop) |
| g2 / g3 battery lead | 0 m -> half the pack length (0.186 / 0.280 m) | K-11: the node sits at the booked pack's forward face |
| g3 lines not priced | 21 -> 22 (wiring 9 -> 10) | the battery lead now has length, which adds an unpriced 3/0 AWG wire line |
| G1 worked example | $11,733.37 - $19,028.41, 4 not priced -> $11,617.54 - $18,996.80, 8 not priced | 2S16P 18650 pack (32 x 2.5 Ah cells, 2 comparables, widened); the 1713 KV motor, 60 A/8.4 V ESC and 60 A 2S BMS have no comparable inside their keys; 8/10 AWG wire, AS150, XT90 (no row). Changed lines hand-checked against data/prices CSVs |

## Step 2 interim (2026-12-03): sourced belly-landing sink rate (ruling K-26, Task 5 fix round 1)

`foam_impact.BELLY_SINK_MS` was 1.5 m/s with no source. It now equals `load_case_basis.LANDING_SINK_RATE_FLOOR_MS`,
which is 2.1336 m/s: the 7 ft/s floor of 14 CFR 23.473(d), 1-1-11 edition (historical). The belly impact energy
therefore rises by (2.1336 / 1.5)^2 = 2.02x. Goldens are not regenerated here; that waits for the Step 2 re-baseline.
`PAD_STROKE_FRACTION` (0.5) is still unsourced and still in use: see the open item below.

Host results that move (foam, EPP and belly tests). Each failing test is left failing until the re-baseline:

| Test | Before -> after | Reason |
|---|---|---|
| test_foam_checks::test_constants_are_the_controllers_calls | BELLY_SINK_MS 1.5 -> 2.1336 | the constant itself (K-26) |
| test_foam_checks::test_belly_pad_energy_check | 20 mm pad passed -> fails at 0.530 MPa vs 0.30 MPa (7.5 mm stroke) | 2.02x impact energy over the same crushed volume |
| test_foam_checks::test_pad_thickness_steps_up_until_the_crushed_pad_touches_first | expected 20 mm -> 22.5 mm | the energy rule, not the crushed contact, now sets the pad |
| test_foam_checks::test_epp_kits_run_the_foam_checks | booked pad / nose 17.5 / 45 mm -> 22.5 / 40 mm | thicker pad; the deeper pad line enlarges the nose block's frontal area, so a shorter nose passes |
| test_foam_parts::test_block_note_when_the_built_blocks_differ_from_what_sizing_booked | booked "17.5 mm and 45 mm" -> "22.5 mm and 40 mm" | same as the row above (note text) |
| test_foam_parts::test_packed_epp_kit_carries_the_foam_in_its_mass | kit built -> "No laser kit: C-1 cannot be split to fit the 600 x 400 mm bed clear of its holes and slots" | the heavier foam_blocks booking moves the sized design (pod 165.6 mm x 0.840 m), and the crutch rail C-1 no longer splits on the bed: a new refusal, reported per K5 |
| test_foam_export::test_epp_estimates_match_the_model_constants | build-sheet text "1.5 m/s" -> "2.13 m/s" | the assumption line reads the constant |
| test_epp_performance::test_g1_epp_hand_mtow_and_structure_masses_are_unchanged | g1_epp_hand MTOW 3.5467 -> 3.5632 kg (+16.5 g) | heavier foam blocks (pad 17.5 -> 22.5 mm) |
| test_epp_performance::test_g1_epp_hand_wing_spar_tubes_are_unchanged | spar segment ends +6.7 mm (0.7025 -> 0.7092 m, ...) | the MTOW change resizes the spar stations |
| test_epp_performance::test_g1_epp_hand_block_sizes_are_unchanged | pad 17.5 -> 22.5 mm | as above |

Open item (escalated, not changed): `PAD_STROKE_FRACTION` (and `NOSE_STROKE_FRACTION`) are unsourced. The ARPRO
datasheets give compressive stress at 25 / 50 / 75 % strain (ARPRO 5150 at 60 g/l: 340 / 475 / 1000 kPa, ISO 844),
not a usable crush stroke. Setting the fraction to None would remove belly-pad sizing from sizing's foam_blocks mass
and from the kit, and would change the crushed-pad clearance check and the build-sheet note. That is a wider change
than this fix round, so it is left to a controller ruling.

### Rulings K-28 and K-29 (2026-12-03)
- K-28: `PAD_STROKE_FRACTION` and `NOSE_STROKE_FRACTION` stay at 0.5, labelled "unsourced (pre-existing on master)"
  in `foam_impact`, with what was searched. The EPP estimates line, which appears on the build sheet and in the
  report, now says that the crush strokes are unsourced and that the sink speed is the 23.473(d) floor.
- K-29: the 10 tests in the table above are updated to the new values. They are kept exact, with no tolerance
  widened, and each is commented "K-26 sourced belly sink". An eleventh test with the same cause,
  `test_agent_outputs::test_report_lists_epp_estimates_and_hand_launch_limits` (the report reads "2.13 m/s"), is
  updated the same way.
- **Expected K5 refusal:** `test_foam_parts::test_packed_epp_kit_carries_the_foam_in_its_mass` now asserts the exact
  refusal "No laser kit: C-1 cannot be split to fit the 600 x 400 mm bed clear of its holes and slots". The reason is
  that the sourced 2.1336 m/s belly sink books heavier foam blocks, the sized design moves, and the crutch rail C-1 no
  longer splits on the packer's pod. The foam-in-mass assertions are kept in `_assert_foam_in_mass` and will be
  restored at the Step 2 re-baseline (Task 12) if the packed kit builds again.

### Step 2 interim: a lighter tail sizes a heavier light-pusher (ruling K-37, Task 6 fix round 3)

The light-pusher test variant is `single_boom_vtail_pusher` flying 0.75 h. Under K-35 its tail spar takes the lightest passing stock, but the design sizes heavier:
- MTOW: 3.2712 kg on an 18 mm wing root.
- With the old OD-first tail order: 2.9744 kg on a 16 mm root.

That is the same 4S / 10x7 propulsion set both times. The cause is path dependence in propulsion matching and the pack loop. It is not a Task 6 bug, and not the wing-root step itself. Traced per pass:

| Step | OD-first tail order | Lightest-first tail order (K-35) |
|---|---|---|
| Pass 0 (unmatched) | 2.6513 kg | 2.6345 kg (17 g lighter, as expected) |
| First match | 4S, 2212-966KV, 10x7 prop, 21700 4.2 Ah | **3S**, 2212-966KV, **10x8** prop, 18650 3.0 Ah |
| Pack loop on that set | 4S3P 18650 power (0.649 kg), settles at 2.9744 kg | 3S4P, then 3S5P high-drain (0.676 kg), settles at 3.1503 kg |
| Re-match | the same 4S set: done | 4S, 10x7, with the **18650 high-drain 2.5 Ah** cell (matched at 3.15 kg) |
| Pack loop on 4S | n/a | 4S3P at 3.0336 kg, then **4S4P** high-drain (0.721 kg), settles at 3.2712 kg |

Mechanism:
- The pack loop has more than one self-consistent fixed point for the same set: 4S3P at 2.97 kg and 4S4P at 3.27 kg.
- The loop settles on the one its starting state reaches. It does not search for the lightest.
- The lighter pass 0 crosses a matching threshold (3S/10x8 becomes the best set). The detour through 3S hands the second 4S pass a heavier cell and a heavier start, so it lands on 4S4P.
- The 16 to 18 mm wing-root step (it happens near 3.1 kg; the root is picked by OD, K-36) then adds a further 35 g of spar.

Carry to Task 8 (pod search characterisation) and Task 12 (re-baseline): the propulsion and pack loops should prefer the lightest self-consistent fixed point. The test variant now flies 0.6 h instead (2.965 kg, 16 mm root that seats).

## K-38 (2026-12-03): every design is matched at its own MTOW

Ruling K-38, re-scoped, supersedes the K-37 carry-over and the "lightest fixed point" probe.

What was wrong:
- `propulsion_loop.size_with_matching` stopped as soon as the matched set key (series, motor, propeller) repeated.
- It then kept the evaluation sized with the previous match record. That record was matched at the previous, lighter design.
- So a final design could carry the operating points, currents, efficiencies and cell of a lighter aircraft.
- The K-37 light-pusher "2.9744 kg 4S3P" design (OD-first tail order, 0.75 h) is one such stale design. It was sized with points matched at 2.6513 kg. Re-sized with the 4S3P pack and the record matched at its own 2.97 kg, it comes out at 3.0647 kg and needs 4S4P.

The fix:
- Self-consistent now means all four of these hold:
  - the pack repeats;
  - the re-match keeps the set;
  - the re-match keeps the cell;
  - every operating point equals the record the design was sized with, within `mission_solver.MTOW_REL_TOL` (1e-9 relative).
- A repeated set with another cell, or with other operating points, is re-sized with the re-match. The pack loop runs again each time, as before.
- Cycles still resolve by K-10: the lowest sized MTOW whose record was matched at a mass ≥ that MTOW. A cycle of one set's records (A1 → A2 → A1) is resolved the same way. With `mtow_of` given, such a cycle always has a self-consistent member.
- No lightest-fixed-point probe was added. The honest iteration already gives the lighter tail the lighter aircraft.

Light pusher at 0.75 h, matched at its own mass:

| Tail order | Pack | MTOW |
|---|---|---|
| lightest-first (K-35) | 4S4P high-drain | 3.2712 kg |
| OD-first (before K-35) | 4S4P high-drain | 3.2938 kg |

The lighter part now gives the lighter aircraft. `tests/test_matched_at_own_mass.py` holds these values, the K-10 self-consistency check on the final design (light pusher 0.75 h and g1_hand), and the loop rules.

### The seven references, before (a4b4ab7) → after

Sizing MTOW, from `size_aircraft` on the host.

| Design | Before | After | Pack and set | Mechanism |
|---|---|---|---|---|
| g1 | 4.277898 | 4.277898 | 2S16P HD, 2S/10x8, unchanged | The final record was re-matched at its own mass: one more re-size, same pack and MTOW. The stored powers and energy move slightly (`battery_energy_j` 1030967 → 1031116 J, peak power 296.97 → 297.35 W), so the g1 sizing golden moved. |
| g2 | 25.106501 | 25.106501 | 12S20P HD, unchanged | The final record was re-matched at its own mass. The recorded matched cell changes from 21700 balanced 4.5Ah (stale, from an earlier pass) to 18650 high-drain 2.5Ah, which is the booked cell. Same pack and MTOW; the sizing golden moved (record, powers). |
| g3 | 294.466123 | **298.145108** | 49S9P → **50S9P** LiPo 5Ah 25C; set 49S → **50S** AX-40-25KV / 50x35 | The 49S record was matched at 292.47 kg. Re-matched at its own mass, its pack loop climbs (49S35P → 49S21P, 297.2 kg). The re-match at that mass picks the 50S set, which settles at 50S9P. 9 matched passes (was 4; cap 12). The sizing and layout goldens moved. |
| g1_vtail | 5.043851 | 5.043851 | 4S8P power, unchanged | Re-match at its own mass; nothing moves beyond the record. |
| g2_vtail | 27.585614 | **27.619054** | 12S19P power, unchanged set and cell | The 12S record was matched at the lighter pass-1 design. Re-matched at its own mass (operating points of the heavier design) it is re-sized: +33 g, same pack. |
| g1_hand | 6.907807 | **6.931779** | 3S15P HD, unchanged set and cell | The 3S record was matched at the lighter pass-1 design. Re-matched at its own mass: +24 g, same pack. |
| g1_epp_hand | 3.563173 | 3.563173 | 4S4P power, unchanged | Already matched at its own mass. |

Test variants:
- g1_kit 3.989720: unchanged. Recorded cell 21700 power → 18650 energy, the booked cell.
- Light pusher 0.6 h 2.965442: unchanged. Recorded cell 18650 power → 21700 power, the booked cell.
- Light pusher 0.75 h 3.271193: unchanged.

### Tests re-baselined (exact, comment "K-38 matched at own mass")

- `test_sizing.test_c_rate_drives_electric_vtol_battery_mass`: 23.658 → 23.724 kg (3C, LiPo 8S7P) and 20.784 → 20.822 kg (5C, 18650 HD 8S13P). Same packs.
- `test_cost_wiring.test_g3_hv_connectors_grouped_by_rating`: g3 is now 50S (210 V DC class). The battery feed goes 234 → 237 A and the lift feeds 75 → 76 A.
- `test_propulsion_loop.test_a_final_rematch_with_another_cell_is_noted` was removed. Its behaviour, "note only", is replaced by `test_matched_at_own_mass.test_a_repeated_set_with_another_cell_is_resized_with_the_rematch`.
- `test_foam_parts.LIGHT_EPP_ENDURANCE_H` comment: rewritten. The value stays 0.6 h.

### Regenerated once, with the project scripts

1. Flight-control fixtures, in Docker (g1, g2, g1_vtail; `scripts/generate_flight_control_fixtures.py`).
   - The MTOWs are unchanged. The sizing records (operating points, powers, cell) move.
   - The regeneration also picks up changes made since the fixtures were last written (Task 4):
     - bom `reference_price_usd` strings from the merged cost catalogue;
     - g1_vtail's K-35 lighter tail: as built 4.952 → 4.948 kg, kit 1.1295 → 1.1252 kg, static margin 0.093 → 0.096.
2. Goldens, on the host and then in Docker (`scripts/regenerate_layout_golden.py`). Moved: g1/sizing, g2/sizing, g3/sizing, g3/layout. Nothing else moved; params and jsbsim are unchanged.
3. Avionics baseline (`scripts/regenerate_avionics_baseline.py`): g1, g2 and g3 rows; G3 298.145 kg.

### Sizing time

Seven references, `size_aircraft`, host, warm prop-table cache, best of two runs:
- Before: 11.6 s.
- After: 17.3 s, about 1.5×.

Designs spend more matched passes confirming the record at their own mass: g2_vtail and g1_hand 2 → 4, g3 4 → 9 (2.9 → 5.8 s).

### Gates

All at b81e63c.
- Host full suite: 2720 passed, 32 skipped, 0 failed.
- Docker full suite: 2752 passed, 1 skipped, 0 failed.
- Docker `--spec` runs: all seven references, SITL on. Specs and runs are in the scratchpad at `kitfix/k38/`.

| Design | Report MTOW | As built | Kit | Run / SITL roll (overshoot / settling) |
|---|---|---|---|---|
| g1 | 4.28 | 4.13 | built | converged, pass; 8 % / 2.84 s |
| g2 | 25.11 | 25.07 | none (Group 3) | converged, pass; 11 % / 2.72 s |
| g3 | 320.08 after the critic iteration (sized 298.15) | 323.79 | none (Group 3) | not converged: L/D gate, as before (known T7-1); no SITL; exit 1, as at Step 1 |
| g1_vtail | 5.04 | 4.95 | built | converged, pass; 8 % / 2.76 s |
| g2_vtail | 27.62 | 27.58 | none (Group 3) | converged, pass; 10 % / 2.88 s |
| g1_hand | 6.93 | 6.95 | built | converged, pass; 6 % / 2.32 s |
| g1_epp_hand | 3.56 | 4.08 | built | converged, pass; 7 % / 2.68 s |

### K-38 fix round 1 (ruling K-39)

**Operating-point tolerance**
- A re-match now counts as the same record when every operating-point float agrees within `propulsion_loop.OPERATING_POINT_REL_TOL` = 1e-6. Before, the check reused the mass tolerance `MTOW_REL_TOL` = 1e-9.
- Basis: dMTOW/MTOW ≈ 1.6e-3 × the relative change in the points, measured in the review. So 1e-6 is about MTOW_REL_TOL on mass.
- g3 now settles in 8 matched passes instead of 9. The count is pinned in `test_matched_at_own_mass.test_g3_settles_in_its_measured_matched_passes`.
- No reference MTOW moved at the stored precision. For example, g3 is still 298.145108 kg.
- The only data change is float noise in g3's sizing golden: the 9th significant digit of powers, currents and efficiencies. It was regenerated with `scripts/regenerate_layout_golden.py`, on the host and then in Docker.

**Explorer budget**
- `CLOSURE_BUDGET_S` goes from 45 s to 55 s.
- I re-measured REQ_FAILED's full closure search (`explore_closure`, no clock) three times on an idle host: 41.9, 41.5 and 41.4 s. Each run made 21 evaluations over 8 levers, and no lever was cut.
- `MEASURED_FULL_SEARCH_S` is now 41.9 s, and 55 s is at least 1.3 × 41.9 s (ruling K-22).

**Cap error**
- When only the operating points are still moving at the pass cap, the error now names the record ("the set repeated but its operating points were still moving") instead of listing the same set again.

## Task 8 (2026-12-04): pod search, bed split and the payload rail (rulings K8, K-49, K-50)

### Pod scan already meets K8 (ruling K-49)
"Pod scan dropped (K8)": `_kit_gate_diameter_m` already steps the POD_GROWTH_STEP grid from its anchor, stops at
the first grid pod at which the kit builds and bisects only between it and the refused grid pod just below. That is
the whole-grid scan K8 prescribed. `_bisect` always returns a passing pod, so the search never returns a refused pod
or one above the smallest passing grid pod, even when the checks are not monotonic in the diameter. A refused band
inside the last bracket can only make it return a passing pod slightly above the true minimum in that bracket.
`tests/test_pod_search_mt11.py` pins this on a synthetic non-monotonic gate (≤ 25 `kit_refusal` calls).

The MT11 EPP pod (the K8 case) no longer builds within the cap. At HEAD the design sizes at 3.351 kg with an
18650 4S4P pack. Its pods:

| Pod | Diameter |
|---|---|
| COTS | 117.35 mm |
| Sized (start) | 117.58 mm |
| Slider-fit anchor | 143.3 mm |
| Cap (1.5 × start) | 176.4 mm |
| First pod that builds | 190 mm (1.62 × start) |

What refuses each grid pod:
- 143–159 mm: the 80 mm centreline overwrap does not fit between the wing-box plates.
- From 161.4 mm: the R28 payload crutch rail.

The spec's "builds at 152.6 mm" predates Task 4's 18 mm root and K-26. The search keeps 161.4 mm, where the refusal
is exact: "C-1: a side rail beside the payload is 0.9 mm wide, under the 8 mm crutch rail minimum".
MAX_POD_GROWTH stays 1.5. Task 12's MT11 line in the plan is revised to match.

### Bed split joint search (ruling K-50)
The packed g1_epp_hand kit refused with "C-1 cannot be split to fit the 600 x 400 mm bed" (K-29). C-1 is 614.1 mm
long against a usable 589.85 mm bed. `_find_joint` only looked SPLIT_SEARCH_M (60 mm) round each equal-pitch cut:
- At the 2-piece cut (about 360 mm), the payload, avionics and battery openings fuse into one 358.7–540.7 mm hole.
  No single tagged opening contains it, so the cut may not cross it.
- The nominal cuts for 3–8 pieces met the same hole.

`fittings._split_along_x` now runs a second pass when every piece count fails in the window: each cut may sit
anywhere its piece still fits the bed, nearest its equal-pitch position first. Grid positions are on
SPLIT_SEARCH_STEP_M from the part's start; ties go to the lower x; positions are cached across counts.
- A part the old window splits never reaches the second pass, so its pieces are byte-identical
  (`tests/test_split_search.py`).
- The packed EPP kit builds again: C-1a 257.0 mm and C-1b 369.1 mm, joined at x = 304.3 mm through the tagged
  188–358.7 mm opening, with doublers C-1-D1a and C-1-D1b (`test_foam_parts`, "Task 8: K-50").
- Moved test: `test_fabrication_pod::test_a_long_untagged_slot_is_never_cut_through`. The 0.9 m plate with an
  untagged 0.5 m hole used to refuse. It now splits in three either side of the hole and never through it.

### The payload rail "drop" at 176 → 177 mm
- **Reporting bug (fixed, test-first).** `_check_rails` raised at the first probe under the minimum (the opening's
  aft end), not at the narrowest one. At 176 mm the aft rail was 7.9 mm. At 177 mm the aft rail passed (8.5 mm) and
  the profile-corner probe (x = 123.5 mm) reported 2.4 mm. The refusal now names the narrowest probed rail: 1.5,
  2.0, 2.4 and 2.9 mm at 175–178 mm, growing with the pod.
- **Real geometry, left for a ruling.** The 141.5 mm MT11 opening spans the whole crutch near the nose, so each rail
  starts as a sliver where the crutch edge leaves the opening's side and widens aft. R28 probes only the opening's
  ends and the profile corners, so the sliver tip is measured only when it falls on a probe:
  - At 170 mm the tip is at about 134 mm, between probes. The reported rail is the aft 5.0 mm, and the 0.3 mm tip
    goes unmeasured.
  - At 175 mm the tip reaches the corner probe and reads 1.5 mm.
  - At 190 and 200 mm (where the kit builds) the tip lies ahead of the corner (111.5 and 106.0 mm, down to 0.2 mm
    wide) and passes unprobed.

  The reported figure is therefore still not monotonic across 170–175 mm. Whether R28 should apply to the leading
  tip of a rail that starts beside a chin opening is a design question. The check's outcome depends on where the tip
  falls relative to the probes.

### R28 along the whole rail (ruling K-51)
The R28 rail check is now in `src/tools/fabrication/crutch_rails.py`.
- **Exact minimum.** The crutch outline is a polygon and every opening is a rectangle, so each rail's width is
  linear between consecutive vertex x. `narrowest_rail_m` takes the exact minimum over those segments, from the
  outline geometry rather than from probes.
- **Planning, before the cut.** For each opening, `plan_rails` handles each rail end that is under 8 mm:
  - **Free tip** (the rail ends at the crutch edge, beside a chin opening wider than the nose): the tip is trimmed
    back to the x where the rail is 8 mm wide. The opening only grows, so the component still fits.
  - **Inner end** (the rail runs on past the opening): the opening is shortened, by at most the half component gap
    (5 mm), so the component still fits.
  - **Otherwise the kit refuses**, naming the component and its rail width: the tip width for an inner end beyond
    the allowance, or the widest the rail gets when it never reaches 8 mm.
- **Interpretation, flagged for review.** For a free tip, "trim the opening's end back" is read as trimming the
  sliver of rail. A chin opening reaches ahead of the crutch, so shortening the opening itself would always block
  the component.

What moved:

| Reference kit | Payload opening | Change |
|---|---|---|
| g1 | ±47.5 mm chin opening | Rail tips trimmed to about x = 96–99 mm. C-1 goes from 601.0 mm to 586.8 mm, so it now fits the 589.85 mm bed whole: no split, no joins. |
| g1_hand | ±47.5 mm chin opening | Tips trimmed. C-1 goes from 727.4 mm to 712.5 mm and still splits. |
| g1_vtail | ±55 mm opening | Tips trimmed to x = 119.0 mm. |
| Packed g1_epp_hand | — | Tips trimmed to x = 111.3 mm. C-1a goes from 257.0 mm to 243.0 mm, the joint from x = 304.3 mm to 303.8 mm, and C-1b from 369.1 mm to 369.6 mm. Labels are unchanged. |

No reference opening was shortened, and no reference kit newly refuses. The g2-class kits refuse earlier, at their
formers or WR-01, so they are unchanged.

Moved tests (exact, "Task 8: K-51"):
- `test_fabrication_kit::test_joins_describe_every_split`: g1 has no joins now; g1_hand keeps the split covered.
- `test_fabrication_fittings::test_split_crutch_stays_clear_of_every_fuselage_part`: now g1_hand only. A new test,
  `test_g1_crutch_fits_the_bed_whole`, pins the 586.8 mm crutch.
- `test_pod_search_mt11` rail test: the refusal is now the widest the rail gets.

**MT11 EPP.** The refusal grows with the pod: the rail is 7.0 / 7.4 / 7.9 mm at 174 / 175 / 176 mm. The kit is refused at
176.1 mm (the rail rounds to "8.0 mm wide") and builds from 176.2 mm, so it builds in the last 0.17 mm below the
176.37 mm cap. That band falls between the last grid pod (174.72 mm) and the next (178.2 mm, over the cap), so the
pod search still refuses at 161.4 mm with "C-1: a side rail beside the payload is 0.9 mm wide, under the 8 mm crutch rail minimum".
The grid never tests the cap pod itself. Whether it should is a pod-search decision, outside K-49 (which kept the
search as it is).

### The cap pod and limit messages (ruling K-52)
- **Cap pod.** `_kit_gate_diameter_m` steps the grid as before. When no grid pod builds and the last one falls short
  of the cap, it also tries the cap pod itself, deterministically, and bisects between the last grid pod and the cap
  if the cap builds. MT11 EPP: the kit builds from 176.2 mm, and the search now returns the cap, 0.17636871673438473 m
  (the bisection's 0.5 mm tolerance stops there), where it used to refuse at 161.4 mm. Task 12's MT11 line in the
  plan is updated.
- **Other references keep their pods.** I ran the HEAD (09b2c1f) pod search and the new one on every reference
  design and saved kit design: g1, g1_epp_hand, g1_hand, g1_vtail, g2, g2_vtail, g3, saved g1, saved g1_hand,
  saved g2 and saved g2_vtail. All eleven pods are bit-identical.
- **Limit messages.** `limit_text.limit_texts` prints a value that breaks a limit, and the limit itself, with as many
  decimals as it takes for the printed value to sit on its true side of the printed limit. A rail just under 8 mm
  now reads "7.96 mm wide, under the 8 mm" instead of "8.0 mm". It applies to:
  - the R28 crutch rail;
  - spar insertion;
  - pin and bolt edge distance, including e/d;
  - net-section tension and tear-out;
  - bolt-hole bearing and nylon bolt shear.

  Messages whose values were already distinct print exactly as before, so no pinned string moved.

### Task 8 review fixes (ruling K-53 and the review minors)
- **K-53: R28 on the finished crutch.** The rail check now runs after the former-tab slots are cut. Each slot counts
  as material, because it carries its former's glued tab, which restores the section. Formers keep their tabs clear
  of every opening, so every crutch slot carries a tab. An open slot with no tab would count. Tested with a
  tab-filled slot and an open 3 mm strip (`test_crutch_rails`).
  - The build sheet's Joins section now says to glue every former tab into its crutch slot (`FORMER_TAB_GLUE_NOTE`).
  - No reference kit's geometry changes: every slot is tab-filled, so the rails measure exactly as before the slots
    were cut. The build sheets gain the glue line.
- **Whole-piece split limitation (review minor M4).** `_whole_piece_joints` places cuts greedily, left to right,
  each nearest its equal-pitch position. A split into three or more pieces that needs an earlier cut away from its
  nearest clear spot is refused although it exists. The search is bounded, at one `_joint_at` CAD probe per
  millimetre of part, cached across piece counts. On a part that truly cannot split this costs up to about 1400
  probes for the 1.4 m `test_part_with_no_clear_joint_is_unavailable`. The suite time did not change measurably.

## Step 2 (2026-12-05): kit details, sourced load figures, corrections (spec §5.3–§5.7; plan Tasks 5–8 and 12)

What Step 2 changed (commits `076c170..f88ea02`, then Task 12):
- Task 5: sourced load figures in `load_case_basis` (see "Task 5 figures" below).
- Task 6: 6/8 mm rods, the balsa D-box ladder, spar/rod picks by mass (K-35; root pickers keep OD order, K-36), then
  K-37/K-38 (every design matched at its own MTOW).
- Task 7: anti-rotation pin and wing bolt placed and sized under the sourced edge distance e/d ≥ 2.5 (ANC-18 2.9050),
  net section, tear-out and bearing, on the finished drilled parts; nylon bolt shear on its thread root (K-40..K-48).
- Task 8: pod scan characterised (K8 met, K-49), whole-piece bed split (K-50), R28 along the whole rail (K-51), the
  cap pod tried (K-52), tab-filled crutch slots (K-53).
- **Tasks 9, 10 and 11 were skipped (user decision 2026-12-05, ruling K-54).** The kit cap stays at the Group 2 line:
  `build_kit.MAX_DOD_GROUP` = 2, with the group boundary `topology.GROUP2_UPPER_KG` = 24.95 kg (a `KIT_MAX_MTOW_KG`
  constant was Task 11's and does not exist). Cruise-speed torsion, tail gust and landing loads (gear attachment, battery retention) are **not
  checked**. Every build sheet says so in its Summary ("Load cases not checked: …"), and the design report's CAD
  table has a "Kit load cases: not checked: …" row on every run that built a kit. The sourced figures in
  `load_case_basis` (sink rate, strap rating, `landing_load_factor`, U_de) are left untouched for later use. The
  g2-class anti-rotation question (raised for Task 11) is moot while the cap is the Group 2 line.
- Task 12:
  - **K-34:** plain (no D-box) ribs are cleaned after the LE-notch cut, as inset ribs were (K-32). An mh32 rib at
    311.98 mm chord had a 2.5 µm outline edge. Now no edge is under `MIN_OUTLINE_EDGE_M`, 0.3 mm. That is an edge
    threshold of about 4× the 75 µm kerf offset, so the offset cannot fold a sliver; it is not the kerf itself. Test:
    `test_fabrication_rib_outline::test_the_le_notch_leaves_no_sliver_on_a_plain_rib`.
  - The K-54 "not checked" lines (above). Tests: `test_build_sheet_summary_says_which_load_cases_are_not_checked`,
    `test_cad_rows_say_which_kit_load_cases_are_not_checked`.
  - Corrections:
    - `src/ui/examples.py` and `2026-11-25-epp-results.md`: the MT11 builds a kit in the EPP pod at the cap,
      176.37 mm (1.5 × the 117.58 mm sized pod; K-49, K-51, K-52). It is no longer "refused by R28". The Raptor
      stays the reference payload at its datasheet mass.
    - `2026-12-01-electrical-rebaseline-notes.md`: the G2 V-tail gap is the battery cell choice, not the pod.
      Built 14.26 kg against 11.91 kg sized, with 12.10 kg the lightest pack.

How the numbers were produced:
- Pipeline: the seven `tests.reference_designs.CASES` through the Docker `--spec` pipeline with SITL on
  (`isr-forge:latest`, `-e PYTHONPATH=/app`, prop-table cache mounted). The specs are byte-identical to the K-38 specs.
  Specs, logs and run folders are in the scratchpad at `kitfix/step2/`.
- Pin chord station and load: the host kit build on the test path (default wing station), `kitfix/step2/kit_details.py`.
  The build sheet prints the pin's rod size, not its station.

### The seven references (Docker `--spec`, SITL on)

As-built gap = as-built / sized MTOW − 1. Pods are D × L in mm, as built.

| Design | MTOW kg (group) | Kit | Pod | As-built kg (gap) | SM | SITL roll / pitch: overshoot / settling (attempts) |
|---|---|---|---|---|---|---|
| g1 | 4.278 (G1) | **built 0.891 kg** | 163.8 × 893 | 4.144 (−3.1 % in total; −3.3 % without the gear, the K-66 basis, see Step 3) | 0.110 | pass; 7.9 % / 2.84 s, 5.9 % / 2.24 s (1) |
| g2 | 25.107 (G3) | **refused**: "laser-cut construction covers Group 1–2 designs only" | 266.8 × 1610 | 25.070 (−0.1 %) | 0.110 | pass; 10.7 % / 2.72 s, 8.6 % / 2.84 s (1) |
| g3 | 298.145 sized at defaults (G3); 320.079 at the last critic iteration | refused: Group 3 | 574.0 × 4113 | 323.79 (on the last iteration) | 0.137 | not converged after 1 critic iteration: L/D gate, VSPAERO L/D 19.4668 vs sizing 15.0324 (+29.5 %; `aero.json` ld_cruise 19.466848 and `sizing.json` assumed_ld_cruise 15.032404 of the last iteration; the first iteration's gate read 19.7 vs 15.8, +24 %, kept only rounded in the critic log), the known T7-1 stop; no SITL |
| g1_vtail | 5.044 (G1) | **built 1.091 kg** | 170.4 × 943 | 4.914 (−2.6 %) | 0.100 | pass; 8.2 % / 2.72 s, 9.7 % / 2.52 s (2, gain scale 1.333) |
| g2_vtail | 27.619 (G3) | **refused**: Group 3 (as g2) | 277.9 × 1663 | 27.579 (−0.1 %) | 0.104 | pass; 9.7 % / 2.88 s, 8.1 % / 2.68 s (1) |
| g1_hand | 6.932 (G1) | **built 3.024 kg** (was refused at Step 1: aileron reversal) | 191.3 × 1049 | 6.955 (+0.3 %) | 0.110 | pass; 5.9 % / 2.32 s, 8.1 % / 2.36 s (1) |
| g1_epp_hand | 3.563 (G1) | **built 1.902 kg** | 165.6 × 840 | 4.072 (+14.3 %) | 0.110 | pass; 6.9 % / 2.68 s, 9.3 % / 2.36 s (1) |

Sizing MTOW is unchanged from K-38 on every reference: Task 12 changes no sizing input.

### Kit details: rods, pin, bolt, D-box, stiffness

| Design | Spar (OD × ID mm, root → tip); socket | Pin (rod, chord station, load) | Wing bolt (station; thread-root shear vs 20.4 MPa) | D-box | Tip deflection at 1 g; aileron reversal |
|---|---|---|---|---|---|
| g1 | 14×12, 12×10, 10×8, 8×6, 6×4; 16×14 | 3 mm plain, 45 % chord, 67.5 N | M3 at 37.5 %; 15.1 MPa | no | 38.7 mm (limit 50.7); 30.3 m/s (needs > 29.0) |
| g1_vtail | 14×12, 12×10, 10×8, 8×6, 6×4; 16×14 | 3 mm plain, 40 % chord, 79.9 N | M3 at 47.5 %; 17.9 MPa | no | 46.0 mm (limit 55.1); 30.8 m/s (needs > 29.0) |
| g1_hand | 20×16, 16×14, 14×12; 24×20 | 3 mm plain, 70 % chord, 41.1 N | M3 at 47.5 %; 9.2 MPa | 3 mm balsa | 78.5 mm (limit 104.9); 29.3 m/s (needs > 29.0) |
| g1_epp_hand | 18×16, 16×14, 14×12, 12×10, 10×8; 20×18 | 3 mm plain, 65 % chord, 24.7 N | M3 at 47.5 %; 5.5 MPa | no (EPP wing) | 31.4 mm (limit 72.2); 30.5 m/s (needs > 29.0) |

Tail booms are 40×36 mm on all four. g1's bolt and pin are as the brief expected under K-45/K-47 (M3 bolt at 37.5 %,
pin at 45 %).

### Other kit outcomes pinned by tests

- **g1_kit (G1 at 1.75 h, 3.990 kg): now refuses.** "WR-01: the best wing bolt, M3 at 32.5 % chord (M3 to M5 at 27.5
  to 50 % searched), passes; pin: no station from 70 % to 20 % chord passes, the best, 40 % chord, gives e/d 2.69
  (WM-R: wing bolt hole edge distance 8.7 mm < 9.0 mm (e/d 2.43 < 2.5, ANC-18 2.9050))". The plate bolt sits at
  the skin rim, so its golden `kit` snapshot is now that refusal (K-47 accepted this).
- **Saved g2 (19.879 kg, pre-matching record): refuses at WR-01**, the pin: the best station, 70 % chord, gives
  e/d 1.50 (9.8 mm < 16.3 mm).
- **Saved g2_vtail (21.545 kg): refuses at WR-01**, the pin: the best station, 65 % chord, gives e/d 1.37
  (11.7 mm < 21.2 mm). With the cap at the Group 2 line no live reference reaches these sizes, so the refusals stay
  as honest kit-test inputs.
- **MT11 EPP variant: builds at the cap pod, 176.37 mm** (1.5 × 117.58 mm; first built pod 176.2 mm, refused at
  176.1 mm). `tests/test_pod_search_mt11.py`.
- **Packed g1_epp_hand kit: builds again** (K-29 → K-50). C-1 splits in two (C-1a/C-1b with a doubler on each side
  rail). The controller's figure for the cut is about 303.8 mm; the Task 8 report recorded 304.3 mm. The tests pin
  the four part labels, not the cut position.
- **EPP sized pod vs its 18 mm spar (carried from Task 4): unchanged.** Sizing's pod cannot seat the 18 mm root
  spar (insertion 52 < 54 mm). The kit builds on the widened kit pod (165.6 mm as built against the sized pod).
  Step 3 (pod feedback) is where the two meet.

### Load cases

- Checked on every kit (K5): R28 crutch rails (exact, along the outline), pin and bolt edge distance, net section,
  tear-out and bearing on the finished parts, nylon bolt shear, spar strength and stiffness (tip deflection,
  aileron reversal, D-box ladder), the EPP belly and nose-in impact at the sourced 2.1336 m/s sink (K-26).
- **Not checked (K-54):** cruise-speed torsion, tail gust, landing loads (gear attachment, battery retention).
  Stated on every build sheet and design report with a kit.
- No reference kit was newly refused by a load case in Task 12. The Step 2 kit refusals all come from the group cap
  (g2, g2_vtail, g3) or from the Task 7 pin/bolt edge distance (g1_kit, saved g2, saved g2_vtail).

### Task 5 figures (sourced, in `load_case_basis`; unchanged)

- Landing sink rate floor 2.1336 m/s (14 CFR 23.473(d), 7 ft/s); landing load factor floor 2.67.
- `VNE_TO_CRUISE` 1.4: a margin above the 23.335(b)(1) minimum V_D ≥ 1.25 V_C (K-27).
- Pin and bolt e/d 2.5 (ANC-18 2.9050); ply tension allowable 23.44 MPa (ANC-18 eq. 2:53).
- Nylon bolt shear allowable 30.6 MPa (Zytel 101L, 53 MPa yield at 50 % RH / √3, derived per K-48), 20.4 MPa at
  FS 1.5.
- Battery strap 2,500 N (SpanSet cam buckle 25 mm, 250 daN); 2 straps per pack (controller's call, K-25).
- Gear shock efficiency 0.5 (AEP-83); wing lift at landing 2/3 (23.473(e)); derived gust velocity U_de 15.24 m/s
  (23.333(c)).
- Not sourced: gear stroke (so `LANDING_LOAD_FACTOR` is None) and a gust method (`GUST_METHOD` None). With Tasks
  9–11 skipped, none of these landing, strap or gust figures is applied to a kit yet.

### Rulings K4–K8 as applied

- **K4 pin ladder:** amended by K-42. The ladder starts at the smallest stock rod (3 mm), plain first and then
  bossed. Every built reference kit takes a plain 3 mm pin.
- **K5 load-case scope:** the checks apply to every kit. No kit was newly refused at Task 12.
- **K6 unsourced figures:** the gear stroke stayed unsourced, and Tasks 9–11 were skipped by the user (K-54). The
  cap stays at the Group 2 line.
- **K7 wiring on the host:** Step 3 (not applied yet).
- **K8 pod scan:** already met (K-49), with the cap pod added (K-52). The MT11 test stays as a regression pin.

### Goldens and fixtures that moved (regenerated once, with the project scripts)

Order: flight-control fixtures (Docker), then the goldens (host, then Docker), then the avionics baseline.

| File | Moved | Mechanism |
|---|---|---|
| `golden/propulsion_matching/g1/kit.json` | yes | Task 7 (pin at 45 % on a 3 mm rod, M3 bolt at 37.5 %, the wing-box plates reshaped, wiring holes kept out of the pin and bolt rings), Task 8 K-51 (crutch nose rail slivers trimmed; the live g1 C-1 measures 585.1 mm, one piece), and K-34 (plain ribs cleaned after the notch cut) |
| `golden/propulsion_matching/g1_kit/kit.json` | parts → `no_kit` | Task 7 K-45/K-47: the WM-R bolt hole has e/d 2.43 < 2.5 |
| `flight_control/g1/cad.json` | yes | the same kit changes: kit 0.8755 → 0.8905 kg, as-built 4.1287 → 4.1437 kg, SM 0.1130 → 0.1102, inertias |
| `flight_control/g1_vtail/cad.json` | yes | kit 1.1252 → 1.0909 kg, as-built 4.9478 → 4.9137 kg, SM 0.0959 → 0.1001 (see the g1_vtail note below) |
| `golden/propulsion_matching/g1/params.json`, `g1/jsbsim.json` | yes | built from the g1 fixture: the new mass, CG and inertia (every moved value is listed below) |
| `avionics_baseline.json` | float dust only | g3 values move at about 1e-11 relative (e.g. MTOW 298.14510819180 → 298.14510819521): last-digit platform/run noise, no sizing change |
| all other goldens (g1 sizing/layout/vsp, g2 all, g3) | no | |

**g1_vtail fixture: which task, and the 0.2 g gap.** The fixture was last written at K-38 (`ea03a60`). I regenerated
it in Docker at each later commit:

| Commit | Kit kg | As-built kg |
|---|---|---|
| `ea03a60` (K-38) | 1.125166 | 4.947753 (reproduces the old fixture exactly) |
| `7ca7c5d` (after Task 7) | 1.091030 | 4.913826 |
| `f88ea02` (after Task 8) | 1.090899 | 4.913691 |
| `7c83017` (Task 12, K-34) | 1.090897 | 4.913690 |

- **Task 7 makes the kit 34.1 g lighter** (pin and bolt stations, the reshaped wing-box plates). Task 8 removes
  0.13 g, and K-34 removes 0.002 g.
- The kit falls by 34.269 g and the as-built mass by 34.064 g, so the gap is 0.205 g. Nearly all of it (0.21 g)
  arises at Task 7.
- The fixture's routed wiring (0.2524 kg) and regulator masses are unchanged, and the component masses are fixed.
  That leaves the residual landing-gear item, which the packer re-derives from the re-balanced aircraft, as the only
  non-kit item that can move. The gap is therefore the gear item rising 0.2 g. This is deduced: `cad.json` stores no
  item breakdown. On the host synthetic-OML pack the gear item also moves by a fraction of a gram across the same
  commits.

**g1 jsbsim: every value that moved** (old → new):
- AERORP, EYEPOINT and CG x: 0.318962 → 0.319451 m.
- Inertias:
  - ixx 0.0847108 → 0.08475;
  - iyy 0.172609 → 0.172764;
  - izz 0.242062 → 0.242209;
  - ixz 0.00869195 → 0.00863049 kg·m².
- emptywt: 4.12867 → 4.1437 kg.
- All three gear contacts: spring_coeff 674.808 → 677.264 N/m, damping_coeff 36.5692 → 36.7024 N/m/s.
- LEFT_MAIN and RIGHT_MAIN x: 0.361499 → 0.361988 m.
- Aero coefficients:
  - Clr 0.148621 → 0.149163;
  - Cm0 0.0355667 → 0.0349267;
  - Cmalpha −0.656023 → −0.639821;
  - Cnp −0.0743107 → −0.0745813;
  - Cnda −0.0319693 → −0.0320857.

  These moment coefficients are referenced to the CG, so they follow the CG shift.

g1 params.json moves in five rate gains only, which follow the inertia:
- PTCH_RATE_D 0.00429577 → 0.00423372;
- PTCH_RATE_FF 0.343662 → 0.338698;
- PTCH_RATE_I 0.409121 → 0.403212;
- PTCH_RATE_P 0.0859154 → 0.0846744;
- RLL_RATE_D 0.00384655 → 0.00384833.

Tests:
- `test_layout_golden`: the strict xfails on `g1-kit` and `g1_kit-kit` are removed.
- `test_tractor_kit_unchanged_after_generalisation`: the strict xfail is removed. The tractor geometry check now
  asserts on the g1 reference, since g1_kit is a refusal.

### Fixtures and test lists (Task 12 Step 2)

- `MATCHED_NO_KIT_REASONS`: g2 and g2_vtail stay. Their live designs are Group 3, and that refusal is honest.
  g1_hand had already left it in Task 6 (K-31).
- `KIT_VARIANTS`: kept. `g1_kit` is still needed by its golden `kit` snapshot, which pins the refusal.
- `kit_designs` (`KIT_DESIGN_CASES`): **not retired, raised as a concern.** The live g1 and g1_hand build their kits.
  Switching the kit tests to them was tried, and it failed 13 tests for reasons that are not kit refusals:
  - the CAD-packing tests rely on the pre-matching record's avionics-tray slider (`StopIteration` on live g1) and
    its mass items;
  - the live g1_hand cannot place its GPS mast on the tests' synthetic OML (`AvionicsPlacementError`), although the
    pipeline run places it;
  - the rest are exact values pinned on the saved record (crutch 586.8 mm, overwrap 4 layers, kit quantities).

  Retiring them means redesigning those tests, which goes beyond a re-baseline. The saved g1 and g1_hand stay. The
  live kits are covered by `test_g1_builds_its_kit_again`, the g1 kit golden, the dbox-ladder K-32 test and the
  Docker runs above.

### Gates

- Host full suite (`PROP_TABLE_CACHE_DIR` set): **2808 passed, 32 skipped, 0 failed** (46:30).
- Docker full suite: **2840 passed, 1 skipped, 0 failed** (1:29:25; run beside the host suite).
- Docker `--spec`, SITL on: 6 of 7 converged and passed SITL. g3 stopped at the L/D gate (exit 1, known T7-1), as at
  Step 1 and K-38.

## Step 3 (2026-12-06): as-built mass agreement (spec §5.2, §5.8; plan Tasks 13–17)

What Step 3 changed (commits `aaa9171..23a2bbe`, then Task 17):
- Task 13: the kit ledger (`as_built.ledger`): kit items mapped to sizing's breakdown keys, `glue_hardware` (K9).
- Task 14: the host kit/mass closure at the default wing station (`size_as_built`). The pipeline, the agent and the
  explorer's evaluations size through it. Cycles resolve by K-57; the improvement explorer ranks on the model
  estimate and closes only the chosen option (K-58, K-59).
- Task 15: the CAD re-run at the balanced wing station on the CAD ledger (K-60..K-63): it triggers when the total
  moves by more than 0.5 % of MTOW or the pod by more than 0.5 mm. Cycle-resolved kits skip it. A re-run that loses
  the kit, or fails, keeps the first design and CAD. A re-size past the Group 2 line refuses the kit (K-62).
- Task 16: the `as_built_agreement` gate (gate 5, ±3 %, gear excluded on both sides, K-66), K-64 warnings for
  cycle-resolved kits, the report's "As built: sized vs built" section and the gate Status column.
- Task 17: this re-baseline (below), the reference agreement test, the forced CAD re-run case, the explorer
  re-measure and the goldens.

How the numbers were produced:
- The seven `tests.reference_designs.CASES` through the Docker `--spec` pipeline, SITL on (`isr-forge:latest`,
  `-e PYTHONPATH=/app`, prop-table cache mounted). The specs are byte-identical to the Step 2 (and K-38) specs.
  Specs, logs and run folders are in the scratchpad at `kitfix/step3/`. The table is read from each run's
  `design_report.md` ("As built" section, gate table), `sizing.json`, `cad.json` and `fcs.json`.
- Host closure figures: `size_as_built` on each reference, cold cache, `kitfix/step3/host_closure.py`.

### The seven references (Docker `--spec`, SITL on)

As-built gap = the agreement gate's figure: as built / sized − 1, the landing gear taken off both sides (K-66).
Where neither side has gear, it is the total. Pods are D × L in mm. Margins are to the Group 2 line (24.95 kg, the kit
cap) / the 30 kg line. Passes are pack / built (host closure) / CAD re-run.

| Design | MTOW kg (group) | Pack (cell); installed reserve | Pod sized → built (CAD) | Kit | As-built kg, gap; gate | Margins kg | Passes | SITL roll / pitch: overshoot / settling (attempts) |
|---|---|---|---|---|---|---|---|---|
| g1 | 4.278 (G1) | 2S16P (Li-ion 18650 high-drain 2.5Ah); 20 % | 127.5 × 892.8 → 163.8 × 892.8 | **built 0.891 kg**, cycle-resolved (K-57) | 4.144; **−3.3 %** (4.107 vs 3.973 kg without the 0.171 kg gear on each side); pass with the K-64 WARNING | +20.672 / +25.722 | 1 / 3 / 0 (skipped, K-60) | pass; 7.9 % / 2.84 s, 5.9 % / 2.24 s (1) |
| g1_vtail | 4.857 (G1) | 4S8P (Li-ion 18650 power 3.0Ah); 22 % | 133.1 × 931.4 → 170.4 × 931.4 | **built 1.071 kg** | 4.868; +0.4 % (4.471 vs 4.491 kg without gear: sizing 0.386, CAD 0.377 kg); pass | +20.093 / +25.143 | 1 / 4 / 0 (not triggered: within 0.5 %, pod equal) | pass; 8.5 % / 2.76 s, 10.2 % / 2.60 s (2, gain scale 1.333) |
| g1_hand | 7.001 (G1) | 3S9P (Li-ion 21700 power 4.2Ah); 20 % | 150.3 × 1052.1 → 191.7 × 1052.1 | **built 3.055 kg** | 7.001; +0.0 % (no gear on either side); pass | +17.949 / +22.999 | 2 / 6 / 0 | pass; 5.9 % / 2.32 s, 8.0 % / 2.32 s (1) |
| g1_epp_hand | 3.563 (G1) | 4S4P (Li-ion 18650 power 3.0Ah); 23 % | 120.0 × 840.1 → 165.6 × 840.1 | **built 1.902 kg**, cycle-resolved (K-57) | 4.072; **+14.3 %** (no gear on either side); pass with the K-64 WARNING | +21.387 / +26.437 | 1 / 5 / 0 (skipped, K-60) | pass; 6.9 % / 2.68 s, 9.3 % / 2.36 s (1) |
| g2 | 25.107 (G3) | 12S20P (Li-ion 18650 high-drain 2.5Ah); 20 % | 230.1 × 1610.5 (CAD 266.8) | **refused**: Group 3, "laser-cut construction covers Group 1–2 designs only" | 25.070; not gated (model estimate) | −0.157 / +4.893 | 1 / 1 / 0 | pass; 10.7 % / 2.72 s, 8.6 % / 2.84 s (1) |
| g2_vtail | 27.619 (G3) | 12S19P (Li-ion 18650 power 3.0Ah); 20 % | 237.5 × 1662.5 (CAD 277.9) | **refused**: Group 3 (as g2) | 27.579; not gated | −2.669 / +2.381 | 2 / 1 / 0 | pass; 9.7 % / 2.88 s, 8.1 % / 2.68 s (1) |
| g3 | 298.145 sized at defaults (G3); 320.079 at the last critic iteration | 50S32P (LiPo pouch 1.3Ah 50C) at the last iteration; 15 % | 537.5 × 3762.3 (last iteration; CAD 574.0) | refused: Group 3 | 323.79 (last iteration); not gated | −295.129 / −290.079 | 1 / 1 / 0 | not converged after 1 critic iteration: L/D gate, VSPAERO L/D 19.4668 vs sizing 15.0324 (+29.5 %; `aero.json` ld_cruise 19.466848 and `sizing.json` assumed_ld_cruise 15.032404 of the last iteration; the first iteration's gate read 19.7 vs 15.8, +24 %, kept only rounded in the critic log) (identical to Step 2's run), the known T7-1 stop; no SITL |

The reference agreement gate: every kit-built reference passes `as_built_agreement`. g1_vtail and g1_hand agree
within ±3 % (+0.4 %, +0.0 %). g1 and g1_epp_hand have no self-consistent kit state (K-57). Their gaps (−3.3 %,
+14.3 %) are disclosed as K-64 warnings in the report, the run warnings and the gate detail, and do not block. Every
run except g3 converged; g3 stops at its known L/D gate, as at Steps 1 and 2 and K-38.

The brief's expectations, one by one:
- Kits build for G1, G1 V-tail, G1 hand and G1 EPP. G2 and G2 V-tail refuse: both are Group 3 by their own numbers
  (25.107 kg is 0.157 kg over the 24.95 kg line; 27.619 kg is 2.669 kg over), so the K-54 cap refuses them with the
  reason above. G2's group follows from the numbers: it is G3.
- The hand-launched designs re-close under both limits. Each is sized to the 8.333 m/s hand-launch stall cap
  (v_stall 8.3333 m/s, at the cap). Both sit under the 9.07 kg hand-launch ceiling: g1_hand by 2.069 kg, g1_epp_hand
  by 5.507 kg. **Superseded by the final review (K-70, section "Final review" below):** true at the sized mass only;
  g1_epp_hand as built (4.072 kg) stalls at 8.91 m/s, above the cap, and now fails the agreement gate.

### What moved from Step 2, and why

- **g1_vtail: 5.044 → 4.857 kg.** Its own kit is lighter than sizing's model of the structure, and the closure
  settles on it in 4 passes. Kit 1.091 → 1.071 kg (CAD at the balanced station), pod 170.4 mm both times.
- **g1_hand: 6.932 → 7.001 kg**, re-matched to a 21700 3S9P pack (pack passes 2). Closed on its own kit in 6 passes;
  kit 3.024 → 3.055 kg, pod 191.3 → 191.7 mm.
- **g1, g1_epp_hand: MTOW unchanged** (4.278, 3.563 kg). Their cycles resolve to the model state (K-57), and they
  carry the cycle note, the K-60 skip flag and the K-64 warning.
- g2, g2_vtail, g3: unchanged (Group 3, the model estimate, one closure pass).

### The forced CAD re-run case (Docker, `tests/test_cad_rerun_docker.py`)

No reference triggers a re-run at Step 3: g1 and g1_epp_hand skip it (K-60), and g1_vtail and g1_hand agree within
0.5 %. Each path is therefore forced by one perturbation; the closure, the re-size, the CAD runs and the guard are
real. Figures from `kitfix/step3/forced_figures.py`, which repeats the tests' perturbations:

| Path | Perturbation | Outcome |
|---|---|---|
| Re-run kept | g1_vtail's host ledger lightened by 1 % of MTOW (wiring), so the trigger fires | re-sized 4.857 → 4.879 kg on the real CAD ledger; the second CAD builds the kit (1.073 kg, as built 4.873 kg); `cad_reruns` 1, no flag; agreement +0.1 % without gear (sizing 0.388, CAD 0.379 kg) |
| Keep-first (K-60) | g1 labelled a plain kit, which bypasses the K-60 skip | the re-size re-enters g1's cycle at the lighter state; the second CAD builds no kit (WM-R bolt e/d 2.43 < 2.5); first design and CAD kept with "re-run lost the kit — first CAD kept (…)"; the first CAD's files restored |
| K-62 over the cap | as keep-first, with the CAD ledger's fuselage +24 kg before the re-size | re-sized to 31.494 kg, Group 3: "the re-sized design is DoD Group 3 (MTOW 31.494 kg; Group 2 ends at 24.95 kg) … refused"; first design and CAD kept |

The kept re-run's final CAD also gives the K-66 end-to-end check: a real CAD ledger, whose gear (0.379 kg, at the
packed leg height) differs from sizing's (0.388 kg), compared without the gear on both sides.

### Rulings K7 and K9, and the measured loop passes

- **K7 (wiring and gear on the host):** the host closure keeps sizing's wiring estimate and gear model; both are
  stripped from the built mass handed to sizing. Routed wiring enters only through the CAD ledger and the re-run
  trigger. g1's routed wiring is 0.2216 kg against the 0.1975 kg estimate. g1_vtail's is 0.2496 kg, and its CAD gear
  (0.3775 kg) is not sizing's (0.3856 kg); hence K-66.
- **K9 (glue):** the kit's adhesive books to `glue_hardware` and does not overlap `systems`
  (`test_glue_and_systems_bases_do_not_overlap`). Booked at the balanced station: g1 0.065, g1_vtail 0.080,
  g1_hand 0.229, g1_epp_hand 0.090 kg.
- **Measured passes:** pack 1, 1, 2, 1 (g1, g1_vtail, g1_hand, g1_epp_hand) and 1, 2, 1 (g2, g2_vtail, g3); built
  (host closure) 3, 4, 6, 5 and 1, 1, 1, all inside `MAX_BUILT_PASSES` = 8; CAD re-runs 0 on every reference
  (`MAX_CAD_RERUNS` = 1).
- **Reference agreement test** (`tests/test_reference_agreement.py`, host): g1_vtail and g1_hand size as
  `structure_source == "kit"`, and their kit keys equal `kit_ledger` of the default-station kit rebuilt at the
  converged state, within `BUILT_LOOP_TOL` × MTOW. g1 and g1_epp_hand are cycle-resolved (K-57, K-65). For them the
  test checks the label, the reported ledger against the kit rebuilt at the resolved state, and the cycle note. A
  mutation check fails it: a sizing that ignores the built mass makes the settled designs' kit keys miss.

### Cost

- Host closure, cold cache (one sizing per pass, plus the pod search and the kit): g1 24.9 s, g1_vtail 21.8 s,
  g1_hand 46.8 s, g1_epp_hand 51.6 s; g2 1.6 s, g2_vtail 2.4 s, g3 5.1 s (one sizing each).
- Explorer, idle host, cold process, three runs each (`kitfix/step3/time_explorer.py`):
  - Closure explorer, REQ_FAILED full search: 40.5 / 40.6 / 40.5 s, 21 evaluations, 8 levers, none cut.
    REQ_FAILED never closes, so none of its evaluations reaches a kit closure.
  - **Ruling K-67 (Task 17 fix):** the measured budget never covered a kit case, so the closure explorer now follows
    K-58. Its reference and levers are evaluated on the model estimate, and only the first-ranked closing option is
    closed on its kit, outside the budget. Every option carries the same label: "ranked on the model estimate; kit
    closure applied to the chosen option". Re-measured, three runs:
    - REQ_FAILED: the budgeted search 40.9 / 40.5 / 40.8 s, 21 evaluations, none cut. The chosen option
      (liion_specific_energy, Group 3) adds a 9.5–9.6 s closure. `MEASURED_FULL_SEARCH_S` 41.9 → 40.9 s;
      `CLOSURE_BUDGET_S` stays 55 s (1.34×, ≥ 1.3×).
    - A kit-eligible failing design, G1 at 4 h (no propulsion set matches; its options are Group 1 kit designs): the
      budgeted search 27.6 / 27.7 / 27.5 s with every lever evaluated. The chosen option's kit closure adds 15.4 s.
      Before K-67 the same search cut 5 of its 8 levers at 55 s. Pinned by
      `test_a_kit_eligible_failing_design_evaluates_every_lever_within_the_budget`.
  - **Ruling K-69:** "no options needed" is reported only when the reference design also closes on its kit. A reference
    that closes on the model estimate is kit-closed once to confirm. If that kit closure fails, the levers are searched,
    and the first option shown is kit-checked (up to `MAX_KIT_CLOSURE_TRIES`). One that still does not close says
    "does not close as built" before its reason (review M1).
  - **Cost outside the budget (review M2/M5):** the closure explorer may add the reference confirm plus up to
    `MAX_KIT_CLOSURE_TRIES` = 3 option kit closures after its 55 s search. At the slowest host closure (g1_epp_hand:
    51.6 s here, 54 s at Task 14) that is 4 × 54 s ≈ 3.6 min worst case. The measured cases above add one
    closure each (9.5 s, 15.4 s).
  - Improvement explorer, g1: ranking (the reference and six levers on the model estimate, K-58) 7.1 / 7.1 /
    7.1 s inside the 10 s budget (1.41×); the chosen option's kit closure 3.5–3.6 s, outside the budget; 10.6–10.7 s
    in total. New pin: `MEASURED_IMPROVEMENT_RANKING_S` 7.1 s with the same 1.3× headroom test.
- Docker `--spec` wall time (CAD, SITL and report): g1 97 s, g1_vtail 174 s, g1_hand 185 s, g1_epp_hand 305 s, g2
  75 s, g2_vtail 128 s, g3 476 s.

### Goldens and fixtures that moved (regenerated once, with the project scripts)

Order: flight-control fixtures (Docker), then the goldens (host, then Docker: identical), then the avionics baseline.

| File | Moved | Reason (K5) |
|---|---|---|
| `golden/propulsion_matching/g1/sizing.json` | keys added, no value moved | the snapshot is now the closure's sizing (`size_as_built`, the pipeline's since Task 14), and the `NEW_SIZING_KEYS` exclusion is dropped. It gains structure_source "kit (cycle-resolved; model breakdown)", built_mass_passes 3, built pod 163.85 × 892.84 mm, kit_pod_anchor_m 0.13710, and the EPP keys (wing_material "built_up", the rest null) |
| `golden/propulsion_matching/g2/sizing.json`, `g3/sizing.json` | keys added | the same; structure_source "model estimate", built_mass_passes 1, built pod and anchor null (Group 3) |
| `flight_control/g1/cad.json`, `g1_vtail/cad.json` | fields added | Task 15's `as_built_ledger` (the final mass items: kit, residual gear, routed wiring), `built_pod_m`, `cad_reruns` 0 and `cad_rerun_flag` null. As-built mass, SM and kit unchanged (g1 4.144 kg, g1_vtail 4.914 kg) |
| `flight_control/g2/cad.json` | fields added | the same, with `as_built_ledger` null (no kit) |
| `flight_control/*/sizing.json` (g1, g1_vtail, g2) | fields added | Task 13's as-built fields, all null: the fixtures are the flight-control tests' saved designs and stay on the model sizing (`size_aircraft`), so their gate reads "not gated", as Task 16 left them |
| layout, params, jsbsim, kit, vsp_geometry goldens; `avionics_baseline.json` | no | sizing values unchanged; the fixtures' masses, CG and inertias unchanged |

No stored golden holds the design report or the gate list. The "As built" section and the fifth gate
(`as_built_agreement`, with its Status column) are pinned by `test_as_built_gate.py` and `test_agent.py`, and
appear in every Step 3 run's report (above).

Other edits: `src/schemas/state.py` — the `gate_results` comment lists {name, passed, detail, status, gated} (and
side, driver). `test_as_built_gate.py` now says its stub g1 gap is the total basis (−3.1 %), with the gear-excluded
figure −3.3 % (K-66).

### Gates

- Host full suite (`PROP_TABLE_CACHE_DIR` set): **2996 passed, 33 skipped, 0 failed** (57:10). The new skip is
  `test_cad_rerun_docker.py` (no openvsp on the host).
- After the K-67 fix: host full suite **2997 passed, 33 skipped, 0 failed** (1:00:12).
- After the K-69 fix (c61b920): host full suite **2998 passed, 33 skipped, 0 failed** (1:01:13).
- After the Task 17 review round 1 (c0424c7, final code HEAD): host full suite **2998 passed, 33 skipped, 0 failed** (1:02:24); Docker full suite **3034 passed, 1 skipped, 0 failed** (2:03:27, run beside the host suite).
- Docker full suite (`isr-forge:latest`, prop-table cache mounted): **3032 passed, 1 skipped, 0 failed** (1:56:07, run
  beside the host suite). That count includes the forced CAD re-run case, which also passed on its own (4 passed,
  491.66 s).
- Docker `--spec`, SITL on: 6 of 7 converged and passed SITL. g3 stopped at the L/D gate (exit 1, known T7-1).

## Final review (2026-12-06): fix wave for I1–I4 and M1–M9 (rulings K-70..K-73)

What changed (commits `e57d4c1`, `2486df3`):
- **K-70 (I1):** a cycle-resolved kit whose CAD as-built mass is above its sized MTOW is re-checked at the as-built
  mass, on the sized wing and polar (`as_built/limits.py`; derived from the sized figures, no new figure): the
  take-off stall (v ∝ √m) against the stall limit or hand-launch cap, the hand-launch mass ceiling, the kit cap
  (Group 2 line), and the reserve gate with the mission energy scaled per phase (cruise legs at fixed speed:
  (CD0 + k CL² r²)/(CD0 + k CL²); the other phases at fixed CL or in hover: r^1.5; hotel power held). A broken limit
  fails the gate and names it; a lighter gap stays the non-blocking warning. Controller's calls: the re-check runs
  only outside the ±3 % tolerance (inside it the design agrees, as a plain kit design does), and the mass flown is
  the CAD's total as-built mass.
- **K-71 (I2):** a re-size on the CAD ledger past the Group 2 line is reported as re-sized, in its own group, with
  no kit (structure: model estimate); its second CAD is the shell model. The flag reads "re-sized on the CAD ledger
  past the Group 2 kit cap — the re-sized design is reported without a kit (structure: model estimate)".
- **K-72 (I3):** the closure explorer sizes the reference and kit-confirms it before the lever deadline starts. A
  reference that closes on the model estimate but fails as built has its levers bisected on the kit closure within
  the budget, each option kit-closed and labelled "checked on the kit closure (the design fails only as built)".
  The deadline is checked before each probe, so one in-flight kit closure can overrun it (re-review N3): worst case
  about the confirm (≤ 54 s cold, outside the budget) + 55 s + one kit closure (≤ 54 s), some 2.7 min.
- **K-73 (I4):** `evaluate()` sizes on the model estimate by default; the explorers and the critic node pass the
  run's `FabricationSettings` for every kit closure. Chat what-ifs run on the model estimate and the reply says so.
- **Minors:** M1 the EPP reference states the Raptor's datasheet 0.64 kg / 7 W (no figure moves: a named model was
  already booked at its datasheet values); M2 the kit-closed option card is marked; M3 no ruling IDs in user-facing
  text; M4 the closure note states the whole budget, (8 closure passes + 1 CAD re-size) × 156 = 1404 sizings; M5 a
  kit-sized design whose CAD built no kit is "not gated" and says its kit was not delivered; M6 the improvement
  explorer's kit-closed saving is measured on the host closure after a CAD re-run; M7 basis texts no longer describe
  the skipped cases' checks; M8 one kit-cap predicate (`build_kit.kit_eligible`); M9 dead and duplicated code.
- Task 17 leftovers: the Step 1 g3 line reads +29.5 %; "does not close as built" never ends in a dangling colon.

### The seven references (Docker `--spec`, SITL on, code at `2486df3`)

Specs written from `tests.reference_designs.CASES` at that commit; run folders in the scratchpad at `refs/out/`.

| Design | MTOW kg (group) | Kit | As-built kg, gap; agreement gate | SITL | Run |
|---|---|---|---|---|---|
| g1 | 4.278 (G1) | built, cycle-resolved | 4.144; −3.3 % (gear excluded); pass, WARNING (lighter than sized: limits hold) | pass | converged, 95 s |
| g1_vtail | 4.857 (G1) | built | 4.868; +0.4 %; pass | pass | converged, 171 s |
| g1_hand | 7.001 (G1) | built | 7.001; +0.0 %; pass | pass | converged, 181 s |
| g1_epp_hand | 3.563 (G1) | built, cycle-resolved | 4.072; +14.3 %; **FAIL**: stalls at 8.91 m/s at 4.072 kg (sized 8.33 m/s) above the 8.33 m/s hand-launch stall cap; reserve falls to 14 % (min 15 %; mission energy ×1.108) | not run | **not converged** (exit 1), 293 s; the explorer reports "Sizing + catalog close unchanged; the failure is in as_built_agreement" |
| g2 | 25.107 (G3) | refused: Group 3 | 25.070; not gated | pass | converged, 75 s |
| g2_vtail | 27.619 (G3) | refused: Group 3 | 27.579; not gated | pass | converged, 128 s |
| g3 | 320.079 at the last critic iteration (G3) | refused: Group 3 | 323.79; not gated | not run | not converged at the L/D gate (VSPAERO 19.5 vs 15.0), the known T7-1 stop, 479 s |

What moved: only g1_epp_hand's outcome (K-70, the cost the ruling stated); every MTOW, kit and SITL result is as at
Step 3. No golden or fixture moved (M1 changes no figure; the closure note is not in a golden), so nothing was
regenerated. The forced CAD re-run case (`tests/test_cad_rerun_docker.py`, K-71's Group 3 path now) passed in Docker:
4 passed (736.73 s).

### Gates

- Host full suite (`PROP_TABLE_CACHE_DIR` set) at `2486df3`: **3024 passed, 33 skipped, 0 failed** (1:07:12).
- Docker full suite (`isr-forge:latest`) at `2486df3`, run beside the host suite: **3060 passed, 1 skipped, 0 failed**
  (2:16:04).
- Docker `--spec`, SITL on: 5 of 7 converged and passed SITL; g1_epp_hand ends NOT CONVERGED at the agreement gate
  (K-70: hand-launch stall cap and reserve at the as-built mass); g3 stops at the L/D gate (known T7-1).

## Closing summary (kit fix, Steps 1–3)

- **Step 1:** the pack is re-picked from the matched cell's class, and datasheet payloads are booked in sizing.
- **Step 2:** sourced load figures, the 6/8 mm rods and the D-box ladder, the pin and bolt under e/d ≥ 2.5, the
  pod scan, the bed split and R28. Tasks 9–11 (cruise torsion, tail gust, landing loads, kits to 30 kg) were skipped
  (K-54): the kit cap is the Group 2 line, and those cases are stated "not checked" on every kit.
- **Step 3:** sizing closes on the kit it builds. The CAD re-runs when its kit or pod moves, and a kit design is
  gated on sized vs as-built mass (±3 %, gear excluded).
- **The four G1 references build kits and agree, or disclose why not.** g1_vtail +0.4 % and g1_hand +0.0 % agree.
  g1 −3.3 % and g1_epp_hand +14.3 % have no self-consistent kit state. In g1, a plate-bolt edge distance refuses
  the lighter state's kit. In the EPP, a mass spiral is cut off by an overwrap refusal. g1's lighter kit is a
  disclosed warning (K-57, K-64). After the final review (K-70), g1_epp_hand's heavier kit is re-checked at its
  as-built mass, breaks the hand-launch stall cap and the reserve gate, and the run ends NOT CONVERGED, naming both.
- **G2, G2 V-tail and G3 are Group 3** and refuse the kit by the cap. g3 still stops at its known L/D gate.
- **Open items:**
  - the two cycle-resolved gaps (later work: the WM-R plate bolt for g1, the EPP mass spiral);
  - the skipped load cases (K-54);
  - g1_hand's 3.06 kg kit on a 7.0 kg aircraft (later queue, from Task 12).

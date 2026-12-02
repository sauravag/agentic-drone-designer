# Kit Fix and As-Built Mass Agreement — Design

Status: approved by the user (2026-12-02), after an independent review. Branch `feat/kit-fix`, from master 1b5fc51 (electrical/avionics
phase 2).

## 1. Intent and why

Two things are wrong with how designs reach the workshop:
1. Sizing and the built aircraft disagree. Sizing books a battery, a payload and a pod that the parts step and the
   kit then change. The built aircraft is heavier than sized (G1 +4 %, G1 EPP +17 %, G2 V-tail +9.5 %), and G2 is
   over the Group 2 line (24.95 kg, 55 lb) as built: 25.22 kg in the kit-fix probe run (25.15 kg in the electrical
   re-baseline notes). Measured sources (scratchpad `kitfix/runs2`, `analyse2.py`):
   - **Battery cell choice, not just rounding.** The propulsion match picks the cell for its own energy estimate;
     `select_bom` then rebuilds the pack from that cell at sizing's (higher) energy. G2 V-tail: matched 4680 22Ah at
     1888 Wh (12S2P fits), sizing needs 2382 Wh, so the 950 Wh 4680 string gives 12S3P, 14.26 kg; the lightest pack at
     the sized energy is 18650 energy 12S16P, 12.10 kg (−2.2 kg). The match's own note already says the final re-match
     picked another cell. G2: 18650 power 17P, 11.02 kg, vs 21700 balanced 11P, 10.69 kg at the sized energy.
   - Generic payload class rounding up in the parts list (G1: 1.0 → 1.2 kg; sizing keeps the stated 1.0 kg, decision
    5); named payloads carry the designer's mass, not the
     datasheet's (EPP: NextVision Raptor booked at 0.5 kg, datasheet 0.64 kg).
   - Kit structure (EPP +0.38 kg; G1 −0.16 kg) and the pod the kit grows (+24–35 % diameter).
   - Wiring, which follows the pod (+0.03 to +0.19 kg).
   - With no kit, the shell model spreads the sized airframe mass (gear included) over the OML, so the no-kit
     "structure gap" is zero by construction — it is not a measurement.
2. Some reference designs build no kit for reasons that are stock or code gaps, not physics: the G2 anti-rotation
   pin needs a thicker rod than the stock holds, and the hand-launched wing's leading-edge sheet tries one thickness
   only (1.5 mm refuses on aileron reversal; 2.5 mm builds).

The user accepted "no kit" for heavier designs on 2026-11-25 ("Accept, kit fixes later"); this is that later branch.

## 2. Goals, non-goals, anti-goals

Goals
- Sizing books what is built: the lightest rounded pack at the energy sizing needs, the payload (the
  datasheet mass for named models; a Custom payload's stated mass and power, decision 5), and the kit's built mass and pod drag. For every kit-built reference design,
  sized MTOW and as-built mass agree within `matcher.MTOW_TOLERANCE` (3 %, existing).
- G2, G2 V-tail and G1 hand-launched build kits at default stock where the physics and the load checks allow.
- Stale statements are corrected (MT11 "refused" in examples/docs; the g2_vtail gap attribution).

Non-goals
- No new airframe layouts, no general Group 3 structure model (separate item), no cost work (separate branch).
- No change to the reference missions or to the user's earlier decisions, except decision 4 below (named payload
  mass), which the user took on 2026-12-02.

Anti-goals
- Hiding a mismatch with a margin (rejected by the user: "Size with the rounded pack").
- Forcing a design into Group 2: if a design honestly sizes at or over 24.95 kg it reports Group 3.
- Inventing stock, strength or load figures: new stock and new load cases use sourced values.
- Relaxing hand-launch limits to make a design close.

## 3. Decisions taken (user, 2026-12-02)

| Question | Decision |
|---|---|
| G2 at the Group 2 line | **Size with the rounded pack** (and the selected payload) so sizing and the built aircraft agree; if G2 lands at or over 24.95 kg it reports Group 3 truthfully |
| Scope | Mass agreement (rounded pack, built pod fed back) goes **into kit-fix** |
| Stock | **Add 6 mm and 8 mm carbon rods, and a D-box sheet ladder** 1.5 / 2 / 2.5 / 3 mm (the thinnest that passes) |
| Pod growth | **Allow growth up to the 50 % cap, fed back into sizing** |
| G2 crossing the line | **Extend laser-cut kits into Group 3 up to ~30 kg** (30 kg is the user's "~30", not a sourced figure) |
| 1. Cell choice | **Re-pick the cell: in the pack loop choose the lightest rounded pack at the energy sizing needs** |
| 2. Kits > 25 kg | **"Add the checks in kit-fix"** — keep the ~30 kg extension in this branch but add the missing load cases (§5.5) BEFORE enabling it |
| 3. Sequencing | **Three steps in order, each with its own re-baseline** (§5.0) |
| 4. EPP payload | **Book the datasheet mass for named payload models** (Raptor 0.64 kg); if the EPP then does not close under the hand-launch limits, report why (do not relax limits) |
| 5. Custom payload (2026-12-02) | **A Custom payload books the stated mass and power exactly in sizing**; the generic class the BOM picks is a parts-list reference only. Named products keep their datasheet mass |
| 6. SIYI NV10 (2026-12-02) | **Catalogue mass corrected to 0.498 kg** from the vendor product page (retrieved 2026-12-02) |

## 4. Approaches considered (for the mass agreement)

| | Approach | Trade-off |
|---|---|---|
| A (chosen) | Close the loop: sizing re-runs with the re-picked pack, the selected payload and the kit's built mass and pod drag as fixed inputs until they stop changing | Honest numbers; more iterations; needs a convergence guard |
| B | Book a fixed allowance per item (pack rounding %, pod growth %) | Simple, but an estimate standing in for a known value |
| C | Report only (today) | No work, but sizing stays optimistic and G2's group is wrong |

## 5. Design

### 5.0 Steps (decision 3)
Each step ends with its own re-baseline (§5.8) before the next starts.
1. **Step 1 — cell and pack/payload loop (host-only)**, plus the datasheet mass for named payloads (§5.1).
2. **Step 2 — kit details** (§5.3, §5.4), the **> 25 kg load cases** (§5.5), then the 30 kg kit cap (§5.6), and the
   corrections (§5.7).
3. **Step 3 — built mass ledger and pod feedback** (§5.2).

### 5.1 Step 1: cell, pack and payload in sizing
- After selection, the pack is re-picked: over the matched series and the cells of its voltage class, the lightest
  rounded pack (`build_pack`, whole parallel strings) at the energy and peak power sizing needs — the matcher's existing
  criterion (`match_result._cell`), applied at the sized energy instead of the match's estimate. The chosen pack
  (cell × series × parallel, mass, energy) and the payload's mass and power (below) replace sizing's continuous
  estimates, and sizing re-solves with them fixed.
- Named payload models book their datasheet mass and power (`payload_part` today substitutes the designer's mass).
  A Custom payload books the user's stated mass and power exactly; the generic catalogue class the BOM picks for it is
  a size and power reference in the parts list only and never changes sizing (decision 5, supersedes "the payload
  the BOM selects" for Custom payloads).
  The EPP reference keeps the Raptor (0.64 kg); if it then fails the hand-launch MTOW ceiling or stall cap, the run
  reports which limit and by how much.
- Convergence: stop when the discrete state (cell, series, parallel, payload) repeats AND |ΔMTOW|/MTOW is below a
  named loop tolerance. A cycle between states takes the heavier, recorded (the `propulsion_loop._cycle_choice`
  pattern). The pass cap is named; this loop runs inside the propulsion loop (`MAX_PROPULSION_PASSES` = 12), so the
  total budget is stated with it.
- Runs at every entry point (pipeline, agent nodes, explorer): it is host-only and cheap.
- The installed reserve is reported via the existing `critic.installed_reserve` (coarse packs can show 30 %+ against
  the 20 % sized reserve).

### 5.2 Step 3: built mass ledger and pod fed back into sizing
- **Where it runs (my call):** on the host, inside sizing, at the default wing station: `kit_fuselage_diameter_m`
  and `build_kit` (via `kit_gate`) need no OpenVSP. Every entry point gets the same MTOW, the explorer included.
  CAD (OML, VSPAERO, balance search — up to `MAX_BALANCE_ITERATIONS` = 12 evaluations) then runs once per critic
  iteration, and re-runs the loop only if the pod or kit at the balanced CAD station differs from the host's by more
  than a named tolerance.
- **What feeds back (my call):** the whole as-built ledger, through an explicit item → sizing-key mapping table
  (kit parts → wing / tail / fuselage / tail_boom / lift_booms / foam_blocks; `landing_gear`; `glue_hardware` → a
  named key, checked against what sizing's booked systems already hold so nothing is counted twice; routed wiring →
  `wiring`). Every as-built item maps to exactly one key; an unmapped item fails a test.
- **Pod (my call):** feed back mass and drag only — the built pod's diameter and length set the fuselage wetted area
  and form factor in the drag model. Sizing's geometry diameter stays the sized one, so the cruise-prop limit
  (`PROP_MAX_TO_FUSELAGE_DIAMETER_RATIO`) and the gear geometry do not move. The existing 50 % cap
  (`kit_pod.MAX_POD_GROWTH` = 1.5, today anchored on `max(COTS-fit, sizing.fuselage_diameter_m)`) stays anchored on
  the original sized / COTS-fit pod, so it cannot ratchet across passes. The CAD balance re-runs on the built pod
  (a wider pod moves the neutral point forward).
- **Gate (my call):** for kit-built designs, sized MTOW vs as-built mass within `MTOW_TOLERANCE` (3 %, reused, not a
  new constant) — a hard test. No-kit designs are reported with "structure: model estimate" and are not gated
  (their structure is sizing's own estimate). A design that cannot converge reports why.
- Reported: sized pod, built pod, passes, pack and cell, reserve, and cycle notes.

### 5.3 Step 2: stock additions
- Carbon rods 6 mm and 8 mm, same carbon constants as the existing rods (no new strength figures).
- D-box sheet ladder 1.5 / 2 / 2.5 / 3 mm in balsa (today's material and its sourced shear modulus; my call):
  `dbox_sheet_thickness_m` becomes a tuple, and a validator still accepts the legacy single value in saved settings.
  The stiffening search (R43 reversal, R44 deflection) tries each in order and takes the thinnest that passes; its
  mass is fed back, and the build sheet names the thickness.

### 5.4 Step 2: kit details
- Anti-rotation pin: today's pin load is the spar's root torque — the larger of the flight torsion (R30) and, for
  quadplanes, the hover case (one lift rotor at full thrust, its fore/aft partner at zero) — reacted at the pin's
  chordwise arm, checked for ply bearing only (R31). Keep the load and the order (every rod plain first, then every
  rod with boss doublers), now over 3–8 mm, so kits that build today keep their pins (my call). Plain-first may pick
  an 8 mm plain pin over a 5 mm bossed one; that is accepted and noted. New: hole edge distance and net section of
  the wing-box plate and root doubler (`fuselage_parts`, `wing_parts`), and the boss doubler scaled with the rod.
- Pod search: today it steps 2 % (geometric) up to the cap, then bisects between the last refused step and the first
  passing one. The payload-rail check is not monotonic in diameter (MT11 builds at 152.6 mm and 200 mm, not at
  165–185 mm), so a bisect bracket can straddle a refused band. The concrete failing case is recorded first (a test
  that fails on today's search). The fix: scan the whole grid (about 21 `kit_refusal` calls; cost measured), take the
  smallest passing grid point, and bisect only between it and the refused grid point just below.
- Retire the tests' `MATCHED_NO_KIT_REASONS` entries and the saved `tests/data/kit_designs` fixtures only after the
  Docker re-baseline shows the live designs build; keep a fixture where a refusal is still the honest answer.

### 5.5 Step 2: load cases required before kits above 24.95 kg (decision 2)
Each uses a sourced figure; none is enabled with an invented one.
- Gear attachment, landing: the gear's reaction at a sourced sink rate / landing load factor into its ply mounting
  (bearing, plate and former shear). Today the gear is a mass item only (`kit_mass.py`).
- Cruise-speed torsion: R30 uses q at max(V_A, loiter), which under-estimates a design cruising above V_A. Use q at
  max(V_cruise, V_A, loiter), or the sourced envelope speed (V_NE) where one is defined.
- Pin and plate holes: edge distance and net section (§5.4), with boss scaling.
- Tail gust: added if a sourced method fits the tail-load model (R35); otherwise stated as out of scope in the report
  and build sheet, with the reason.
- Battery retention, hard landing: the battery's mass at a sourced landing load factor against its formers, rails
  and straps.
- Fatigue/vibration of ply bearing at the lift-boom joints is not modelled; the report says so.

### 5.6 Step 2: kits up to ~30 kg (after §5.5)
- `KIT_MAX_MTOW_KG = 30.0` (basis: the user's "~30", 2026-12-02; not a sourced figure) replaces `MAX_DOD_GROUP = 2`
  in `build_kit.py`, `kit_pod.py`, `cad_packer.py` (incl. the expected-refusal log level) and
  `aero_cad/build.py:92` (`kit_eligible`); the "Group 1–2" messages and docstrings change with it.
- The cap compares the converged sized MTOW (my call). A kit/no-kit cycle at the cap resolves to the kit if any state
  in the cycle builds within the cap at its own mass, else no kit (my call). The report gives the margins to the
  24.95 kg and 30 kg lines.
- A design between 24.95 and 30 kg that builds a kit is still Group 3 and carries the experimental note. The report
  states that laser-cut construction above 24.95 kg is not flight-validated.

### 5.7 Corrections
- `src/ui/examples.py` and the EPP results text: MT11 now builds in the EPP pod; say so. EPP keeps the Raptor (the
  user's earlier choice) at its datasheet mass; MT11 stays a supported option.
- Electrical re-baseline notes: G2 V-tail's gap is the battery cell choice (§1), not the pod.

### 5.8 Gates (a deliberate re-baseline per step)
- Each step: every reference design through the full Docker `--spec` pipeline; SITL passes; goldens regenerated
  once per step; host and Docker suites 0 failed.
- After Step 3: kit-built designs agree within `MTOW_TOLERANCE`; kits build for G1, G1 V-tail, G1 hand-launched,
  G1 EPP, G2 and G2 V-tail wherever physics and §5.5 allow (any refusal reported with its reason).
- Re-baseline notes per design: MTOW, group, cell and pack, reserve, pod sized/built, kit yes/no, as-built gap,
  margins to the lines, SITL. G2's new group follows from the numbers.
- The hand-launched designs (G1 hand, EPP) re-close under the stall cap and hand-launch ceiling, or report why.

## 6. Constraints
- Spec 6.8 style: controller's-call constants (loop tolerance, pass caps, CAD re-run tolerance, scan step) may be
  tuned with a recorded ruling; reference missions and user decisions never change.
- Deterministic and cached: the cache key covers requirements, overrides, `FabricationSettings`, the catalogue
  version and the pod; one fixed evaluation order.
- Saved designs still load (new fields optional; legacy D-box value accepted). Files ≤ 800 lines; functions < 50;
  named constants; never invent a figure. Docker scripts run with `-e PYTHONPATH=/app` (the image carries an old copy
  of `src`).

## 7. Left to the builder
- The loop tolerance, pass caps, CAD re-run tolerance and scan step (named constants with a basis).
- The sourced figures for §5.5 (sink rate / landing load factor, envelope speed, gust method if any).

## 8. My calls (for the user to check)
- Pin load unchanged (root torque: flight torsion or the hover one-rotor case, whichever is larger); order unchanged
  (plain first, then bossed); edge distance, net section and boss scaling added.
- Pod search: full grid scan plus a local bisect, after a test records today's failing case.
- EPP reference keeps the Raptor, at its datasheet mass (decision 4); the MT11 text is corrected.
- A pack-state cycle resolves to the heavier state. A kit/no-kit cycle at the cap resolves to the kit if any state in
  the cycle builds within the cap at its own mass; the cap compares converged sized MTOW; margins to the lines are
  reported; the Group 2 line is 24.95 kg.
- The pod/kit loop is closed on the host inside sizing at the default wing station; CAD re-runs it only when the
  CAD-station pod or kit moves beyond a tolerance; the explorer uses it too.
- The whole as-built ledger feeds back through an explicit item → sizing-key mapping (wiring included); the gate
  reuses `MTOW_TOLERANCE` (3 %) and applies to kit-built designs; no-kit designs say "structure: model estimate".
- Pod feedback is mass and drag only; sizing's geometry diameter stays; the 50 % cap stays anchored on the original
  sized / COTS-fit pod.
- D-box ladder in balsa, as a tuple with the legacy single value accepted.
- G2 V-tail's gap is attributed to the battery cell choice (measured: 14.26 kg built vs 11.91 kg sized; 12.10 kg is
  the lightest pack at the sized energy).

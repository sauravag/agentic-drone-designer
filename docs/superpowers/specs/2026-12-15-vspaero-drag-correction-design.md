# VSPAERO drag correction: design

Status: draft for approval (2026-12-15). Branch: `research/rumoca-cfd`. Origin:
`docs/research/2026-12-14-rumoca-cfd-aircraft-design.md` (idea 1, borrowed from rumoca's drag-discrepancy refinement).

## Intent

When VSPAERO finds the aircraft draggier at zero lift than sizing assumed, ISR-Forge should re-size the aircraft
with VSPAERO's drag instead of stopping at the lift-to-drag gate, and say plainly that it did.

Today the critic names the cause ("the extra drag is mostly parasite") but has no fix: its knobs are aspect ratio,
tail volumes, fuselage length and reserve, and none of them removes zero-lift drag (`src/agent/critic.py`, rule table
and `_refused`). The open example is the G1 4 h series hybrid: VSPAERO CD0 0.0266 against sizing's 0.0165, because
sizing never sees the 326 mm pod the generator and fuel tank need.

## Goals

1. A parasite-driven L/D failure gets a measured fix: sizing books VSPAERO's extra CD0 and the aircraft is re-sized
   (wing, battery or fuel, mass all respond).
2. Every number stays traceable to a deterministic tool (zero LLM maths): the correction is VSPAERO's CD0 minus
   sizing's, nothing else.
3. The correction is visible: in the critic iterations, the sizing results, the report and the design's warnings.

## Non-goals

- Fixing the pod-size model itself (approach B, recorded below; a later item if corrections are often large).
- Correcting induced drag or the high side of the gate (VSPAERO L/D above sizing).
- Using rumoca as a dependency.

## Anti-goals (a failure even if it works)

- A correction that hides a broken geometry: a huge gap must stop the run with a clear message, not be absorbed.
- A gate that passes by construction without anyone seeing why: the report must show the correction.
- Any change to designs whose L/D gate passes today (all references except the G1 4 h hybrid): their results,
  goldens and pins stay byte-identical.

## Approaches considered

| | Approach | Trade-off | Decision |
|---|---|---|---|
| A | Measured drag correction: the critic sets `cd0_correction` = VSPAERO CD0 − sizing CD0; sizing adds it; re-size; repeat within a trust region | General (any parasite gap: pod, junctions, parked-rotor estimate); every value traceable; may push the design heavier, which is then reported | **Chosen by the user (2026-12-15)** |
| B | Root cause: sizing uses the CAD-packed pod's size for drag even without a kit | More physical, but only fixes pod-driven gaps | Later, if A's corrections are often large |
| C | B then A on the remainder | Most complete, about twice the work | Not now |

## Design (approach A)

### The correction is a drag area, not a coefficient (builder check, my call)

The drag it stands for (an oversized pod, junctions, parked-rotor error) is an absolute drag area: it does not
scale with the wing. A fixed ΔCD0 would be right at one wing area and wrong after the re-size (a 20 % change in S
leaves a 20 % error, against a ±15 % L/D band). So:

- The override is `cd0_correction_area_m2`: an additive drag area ΔC_DA in m², default 0.0, bounds [-1.0, 5.0]
  (the G3 hybrid's wing is about 10 m²; the bounds only guard against nonsense, the 2× refusal below is the real
  limit). It joins `OVERRIDE_BOUNDS` / `OVERRIDE_DEFAULTS` in `src/schemas/knobs.py`.
- Sizing adds it after the build-up: `cd0 = parasite_drag_coefficient(...) + cd0_correction_area_m2 / S_wing`
  (`_aero_state` in `src/tools/sizing/mission_solver.py`), so it rescales as the wing changes. Everything
  downstream (polar, L/D, power, energy, wing and battery sizing) sees the corrected value.
- **No new field on `SizingOutput`** (it would change every sizing golden): the build-up value is derived where it
  is shown, as `cd0 − correction / wing_area`.
- It is **not** an LLM knob: it stays out of the `Knob` literal, `KnobChanges`, `FIELD_LABELS` and
  `CHANGE_LABELS`. The critic prompt gains one sentence: "cd0_correction_area_m2 is measured from VSPAERO; do not
  propose it."

### The critic rule

`sizing.cd0` and `aero.cd0` are single scalars (cruise and loiter differ only in induced drag), so the rule closes
the CD0 gap itself; any residual induced gap is left to the existing aspect-ratio rule.

It fires when the L/D gate fails low with driver "parasite", **or** when a correction is already set and the gate
fails on either side (so an overshoot can be taken back, builder check):

1. Measure the gap as a drag area: `gap_area = (aero.cd0 − sizing.cd0) × S_wing` (sizing's CD0 already includes the
   current correction).
2. Target: `target = current + gap_area`, floored at 0 when the run started with no correction (the correction
   only ever accounts for drag sizing missed; it may shrink back but not invent negative drag below the build-up).
3. **Refusal:** if `target / S_wing > 2.0 × cd0_buildup`, nothing is applied; the gate detail says "VSPAERO's
   zero-lift drag is N× sizing's; check the geometry before trusting either", and the gate counts as unfixable.
   Other fixable gates still get their moves that iteration.
4. **Trust region:** the change per iteration is at most `1.0 × cd0_buildup × S_wing` in either direction; a larger
   gap is approached over iterations, bounded by the existing critic cap (`MAX_ITERATIONS = 8`).
5. Plumbing: the rule needs numbers the gate strings do not carry, so `_rule_fixes`, `unfixable` and
   `apply_adjustments` receive the sizing output, the aero output and the overrides. The measured move is applied
   **before** the rule table's knob moves, and is recorded as an `AppliedChange` with a new source `"measured"`
   (old and new area, plus the reason "VSPAERO CD0 x.xxxx vs sizing y.yyyy"). Renderers that switch on the source
   (UI critic table, report, `_critic_line`) handle the new value.

The existing refusal of "increase aspect ratio" against a parasite gap stays.

### Powertrain stays put once corrected (my call)

With `propulsion_type = auto`, sizing tries electric and falls back to a series hybrid, and one override set feeds
both. A correction measured on the hybrid (its generator pod) would wrongly penalise the electric attempt. So once
a run applies a non-zero correction, the critic pins the powertrain that was measured for the following
iterations. Test: an auto run with a correction keeps its powertrain.

### The gate after correction

The L/D gate's comparison is unchanged. Once the correction matches, the parasite gap closes and the gate passes
on its own terms. Its detail line gains "(sizing includes a VSPAERO drag correction of +x.xxx m² drag area,
+y.yyyy CD0)" so a pass is never silent.

### Visibility

- **Critic iterations table** (UI and report): the "measured" correction row.
- **Sizing results:** "Zero-lift drag CD0: build-up y.yyyy + VSPAERO correction x.xxxx = z.zzzz" when non-zero.
- **Warnings:** the agent node that assembles the closure notes (`nodes`) adds a note when the final overrides carry
  a non-zero correction: the design was re-sized on VSPAERO's parasite drag, by how much.

### Lifetime of a correction

- It lives in the run's overrides, like the other critic changes, so the final design is reproducible.
- A designer's change set ("Change" / design chat) already drops it (only the change's knobs become overrides), so
  it is re-measured on the next VSPAERO run. Kept that way: the geometry may change.
- The explorers start from the as-run overrides, so they **do** carry it, which is right: they compare against the
  as-run design (builder check corrected the earlier draft).
- Paths without a critic (the non-agent pipeline, an agent run without aero/CAD) never set it.

## Acceptance

1. Unit: the rule sets the correction to the measured gap (as a drag area); respects the trust-region step both
   ways; can take an overshoot back; refuses above 2× while other gates still get moves; is never set by the LLM
   path; sizing adds area / S; override validation accepts it within bounds; an auto run keeps its powertrain.
2. Regression: every reference whose L/D gate passes today is unchanged (goldens, digests, pins).
3. Integration (Docker, SITL on): the G1 4 h auto hybrid either passes the L/D gate with a reported correction or
   ends on a different, honestly reported gate (for example reserve or group), never on "parasite gap, no fix".
4. Report, UI and warnings show the correction whenever it is non-zero.

## Left to the builder

- Exact label wording in the UI and report.
- Test fixtures for the rule (synthetic sizing/aero outputs are fine).

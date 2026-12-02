# Kit Fix and As-Built Mass Agreement — Design

Status: draft for approval (2026-12-02). Branch `feat/kit-fix`, from master 1b5fc51 (electrical/avionics phase 2).

## 1. Intent and why

Two things are wrong with how designs reach the workshop:
1. Sizing and the built aircraft disagree. Sizing books a battery, a payload and a pod that the parts step and the
   kit then change: the battery is rounded up to whole parallel strings, the generic payload class rounds up, and the
   kit grows the pod 30–40 % to make the parts fit. The built aircraft is heavier than sized (G1 +4 %, G1 EPP +17 %,
   G2 V-tail +9.5 %) and G2 crosses the 25 kg Group 2 line (25.2 kg as built).
2. Some reference designs build no kit for reasons that are stock or code gaps, not physics: the G2 anti-rotation
   pin needs a thicker rod than the stock holds, and the hand-launched wing's leading-edge sheet tries one thickness
   only.

The user accepted "no kit" for heavier designs on 2026-11-25 ("Accept, kit fixes later"); this is that later branch.

## 2. Goals, non-goals, anti-goals

Goals
- Sizing books what is built: the rounded battery pack and the payload class the BOM selects, and the kit pod's
  mass and drag. Sized MTOW and as-built mass agree within a named tolerance for every reference design.
- G2, G2 V-tail and G1 hand-launched build kits at default stock where the physics allows.
- Stale statements are corrected (MT11 "refused" in examples/docs; the g2_vtail gap attributed to the pod).

Non-goals
- No new airframe layouts, no general Group 3 structure model (separate item), no cost work (separate branch).
- No change to the reference missions or to the user's earlier decisions.

Anti-goals
- Hiding a mismatch with a margin (rejected by the user: "Size with the rounded pack").
- Forcing a design into Group 2: if a design honestly sizes over 25 kg it reports Group 3.
- Inventing stock or strength figures: new stock gets sourced properties.

## 3. Decisions taken (user, 2026-12-02)

| Question | Decision |
|---|---|
| G2 at the 25 kg line | **Size with the rounded pack** (and the selected payload class) so sizing and the built aircraft agree; if G2 still lands over 25 kg it reports Group 3 truthfully |
| Scope | Mass agreement (rounded pack, built pod fed back) goes **into kit-fix as its first tasks** |
| Stock | **Add 6 mm and 8 mm carbon rods, and a D-box sheet ladder** 1.5 / 2 / 2.5 / 3 mm (the thinnest that passes) |
| Pod growth | **Allow growth up to the 50 % cap, fed back into sizing** |
| G2 crossing 25 kg | **Extend laser-cut kits into Group 3 up to ~30 kg** (so G2 and G2 V-tail can still build kits when they honestly size over 25 kg) |

## 4. Approaches considered (for the mass agreement)

| | Approach | Trade-off |
|---|---|---|
| A (chosen) | Close the loop: sizing re-runs with the rounded pack, the selected payload class and the kit pod as fixed inputs until they stop changing | Honest numbers; more iterations; needs a convergence guard |
| B | Book a fixed allowance per item (pack rounding %, pod growth %) | Simple, but an estimate standing in for a known value |
| C | Report only (today) | No work, but sizing stays optimistic and G2's group is wrong |

## 5. Design

### 5.0 Where the loops run (my calls, from the builder check)
- The pack/payload loop runs in sizing+selection (host-capable) for every entry point: the design run
  (pipeline.py, agent nodes) and the explorer (evaluator.py) — it is cheap.
- The pod loop runs only in the design run's CAD stage: the kit-pod search (host-capable, no OpenVSP) feeds the
  pod back to sizing, then one OpenVSP packing/balance per pass, named pass cap (e.g. 3), cached. It sits inside each
  critic iteration (the critic already re-sizes); the explorer does not run it.
- Host runs without the CAD stage get pack/payload feedback only, so their MTOW can differ from a Docker run; the
  report says "pod feedback: CAD stage not run".
- A cycle across the 25 kg / 30 kg kit lines (kit ↔ no kit ↔ pod ↔ mass) resolves to the heavier state and its group,
  recorded — the same rule as the pack cycle.

### 5.1 Rounded pack and payload class in sizing
- After selection, the chosen pack (cells × series × parallel, mass, energy) and the selected payload's mass and
  power replace sizing's continuous estimates, and sizing re-solves with them fixed (the matching loop already
  iterates; this adds the pack and payload to what it holds fixed). Repeat until the pack choice and payload stop
  changing (named pass cap; a cycle between two packs picks the larger, recorded).
- The installed reserve (e.g. 23 % against 20 %) is reported.

### 5.2 Kit pod fed back into sizing
- What feeds back is the built mass ledger, not only geometry (my call): the kit's actual structure mass (pod,
  booms, foam blocks, overwrap, glue, D-box) replaces sizing's parametric structure estimate for those items, and the
  built pod's diameter and length set the fuselage drag. Sizing and packing then re-run to a fixed point (named pass
  cap; one CAD/kit evaluation per pass; cached).
- Gate: for designs that converge, sized MTOW and as-built mass agree within a named tolerance (a hard test); a
  design that cannot converge reports why.
- Where no kit builds (refused for a physical reason), the packed pod is fed back the same way.
- The built pod, the sized pod and the pass count are reported.

### 5.3 Stock additions
- Carbon rods 6 mm and 8 mm (sourced density and strength, like the existing rods), used by the anti-rotation pin
  and anywhere rod stock is chosen.
- D-box sheet ladder 1.5 / 2 / 2.5 / 3 mm in balsa (today's D-box material and its sourced shear modulus; my call);
  the stiffening search tries each in order and takes the thinnest that passes; the build sheet names the thickness.

### 5.4 Kit details
- Anti-rotation pin: keep today's order (every rod plain first, then every rod with boss doublers), now over
  3–8 mm, so kits that build today keep their pins (my call); the load case stays as today (one lift rotor at full
  thrust, its partner at zero — conservative; my call).
- Pod search: the payload-rail check is not monotonic in pod diameter (e.g. MT11 builds at 152.6 mm and 200 mm but
  not 165–185 mm). Replace step-then-bisect with a scan over the allowed range (named step) that takes the smallest
  diameter where every kit check passes. (My call.)
- Retire the tests' `MATCHED_NO_KIT_REASONS` entries and the saved `tests/data/kit_designs` fixtures once the live
  designs build; keep a fixture only where a refusal is still the honest answer.

### 5.4a Kits up to ~30 kg (user, 2026-12-02)
- Raise the kit's group limit from "Group 1–2" to an MTOW cap (`KIT_MAX_MTOW_KG = 30.0`), replacing `MAX_DOD_GROUP = 2`
  in build_kit.py, kit_pod.py and cad_packer.py. Above the cap: "no kit" as today.
- The kit's own structural checks (spar, pins, plates, formers, rails, bearing, crush) already scale with load; no
  separate Group 3 structure model is added. A design between 25 and 30 kg that builds a kit is still reported as
  Group 3 (and so "experimental" per the Group 3 label).
- The report states that laser-cut construction above 25 kg is not flight-validated.

### 5.5 Corrections
- `src/ui/examples.py` and the EPP results text: MT11 now builds in the EPP pod; say so.
- Electrical re-baseline notes: G2 V-tail's gap is the battery, not the pod.
- EPP reference keeps the NextVision Raptor payload (the user's earlier choice); MT11 stays a supported option.

### 5.6 Gate (a deliberate re-baseline)
- Every reference design through the full Docker `--spec` pipeline: sized vs as-built within the named tolerance;
  kits build for G1, G1 V-tail, G1 hand-launched, G1 EPP, G2 and G2 V-tail wherever the physics allows (any
  remaining refusal reported with its reason); SITL passes; goldens regenerated once; host and Docker suites 0 failed.
- Re-baseline notes per design: MTOW, group, pack, pod sized/built, kit yes/no, as-built gap, SITL.

## 6. Constraints
- Spec 6.8 style: controller's-call constants (tolerances, pass caps, scan step) may be tuned with a recorded ruling;
  reference missions and user decisions never change.
- Saved designs still load (new fields optional). Files ≤ 800 lines; functions < 50; named constants; never invent
  a figure. Docker scripts run with `-e PYTHONPATH=/app` (the image carries an old copy of `src`).

## 7. Left to the builder
- The sized-vs-built tolerance, pass caps and scan step (named constants with a basis).
- How the loop is structured across the pipeline stages (sizing ↔ selection ↔ CAD/kit), provided it is
  deterministic and cached.

## 8. My calls (for the user to check)
- Pin load case unchanged (one rotor at full thrust, partner at zero) — conservative.
- Pod search becomes a scan, because the rail check is not monotonic.
- EPP reference keeps the Raptor; the MT11 text is corrected.
- A pack-choice cycle between two sizes resolves to the larger; a cycle across the kit/group lines resolves to the
  heavier state.
- Pack/payload loop everywhere (incl. the explorer); pod loop only in the design run's CAD stage, inside each critic
  iteration; host-only runs say "pod feedback: CAD stage not run".
- The built mass ledger (not just pod geometry) feeds back; sized vs as-built is a hard test for converged designs.
- D-box ladder in balsa; pin order unchanged (plain first, then bossed).
- G2 V-tail's gap is attributed to the battery (measured: +2.35 kg battery, 0 structure), correcting the notes.

# Later queue: kit-structure model, hybrid catalogue gap, root pickers, SITL trim, prices, structured fields

Date: 2026-12-10. Branch `feat/later-queue`, cut from master `7cea206`. Input: the three read-only investigations and
the rulings in the scratchpad file `later-queue-findings.md` (items A–G), with `research/findings.md` beside it.
Item B (g1_hand is 3.05 kg of 7.0 kg) was found to be real, with nothing to fix, and is closed.

Marks: **[user]** the user's decision, **[controller]** a controller ruling, **[doc]** a call this document makes.

## Constraints (every item)

- Never invent a figure. Each new constant is either sourced (URL or citation, date read) or derived from existing
  sourced constants, with the derivation written next to it.
- The LLM model can be changed only from `.env`. Nothing here touches the provider or model settings.
- No secrets in code, data, docs or commits.
- Every golden, pinned value or reference figure that moves gets a recorded reason in the re-baseline notes
  (`docs/superpowers/plans/2026-12-10-later-queue-rebaseline-notes.md`).

## E. SITL trim throttle read too early

Intent: the pitch step should fly at the real trim throttle. Today, `_enter_cruise` waits a fixed `CRUISE_SETTLE_S`
(12 s) after FBWB. g1_vtail at 2.5 h leaves the take-off at 25.9 m/s, above `AIRSPEED_MAX` (21.4 m/s), and TECS is
still bleeding that energy off at 1 % throttle when `_hold_trim_in_fbwa` averages the throttle. It records 1.6 %
instead of about 49 %, so the pitch step stalls.
Alternatives: (a) read trim only after the airspeed has come down to `AIRSPEED_CRUISE`, then settle for the
existing 12 s; (b) fall back to the model's `TRIM_THROTTLE` when the measured trim is "implausibly low"; (c) cap the
take-off overspeed.
Decision **[doc]**: (a). Its condition is a crossing of a parameter the design already carries, so there is no new
tolerance to invent. (b) would need a threshold with no source. (c) changes the SRS take-off sequence.
Constraints: the capture timeout reuses `TAKEOFF_TIMEOUT_S` (150 s simulated, the existing budget for one flight
phase). On a timeout the flight raises `SitlFlightError` naming the airspeed; it never silently falls back. A design
that is already at or below cruise speed when it enters FBWB keeps today's timing exactly.

## G. Straight code fixes

- G1, `SelectedBOM` reload. A saved `bom.json` carries the computed `total_hardware_mass_kg`, which
  `extra="forbid"` rejects. Decision **[doc]**: the FpvBOM fix (`9245846`). A wrap validator accepts the key only
  when it equals the recomputed total within the FPV precedent's 1e-9 relative tolerance, and otherwise refuses.
- G2, cost caution marker. `cost_presenters.cost_cell` decides the marker with `startswith("price note: ")`.
  Decision **[doc]**: `CostLine.price_caution: bool` is set where the rows are priced (`rules.line`), from one
  predicate, `row_is_cautioned`, shared with the flag text.
- G3, power-module gap. `electrical_presenters.avionics_note_lines` parses note prefixes to choose the DC-DC and
  current-sensor lines. Decision **[doc]**: `select_power_module` returns a structured
  `PowerModuleGap = Literal["low_bus", "hv_bus", "over_current"]`. `AvionicsSet.power_module_gap` stores it, and
  `builder_supplied_sensing` becomes its derived property. The presenter takes the gap as an argument. The rejected
  alternative was a `SelectedBOM` field: the gap is decided in sizing, so `AvionicsSet` is its home.
- Legacy records (G2, G3): when the new key is absent, a `mode="before"` validator derives the value once from the
  stored text, as `PowerModule._legacy_interface` already does. Nothing else reads text.
- Constraint: G3 adds one key to every `SizingOutput`. The g1, g2 and g3 sizing goldens move by that key only, and
  the move is recorded.

## F. Prices and the EPP stroke citation

- Price rows **[controller]**: enter the rows in `research/findings.md` exactly as written. That is 3 motor rows
  (SunnySky X2212 1400KV and its V3, EMAX GTII-2212T 1800KV), 1 BMS row (Batteryspace PCM-LI14.8V100A) and 2 XT90
  pair rows (ReadyMadeRC, Pyrodrone). The part-number mismatch on the BMS page stays in its notes.
- ESC **[controller]**: no row. The 2S ESC line stays "no estimate". The reason (every 60–90 A airplane ESC found is
  rated 2–6S or 3–6S, up to 25.2 V, which the key's 8.4–16.8 V band rejects) is written into
  `docs/research/2026-12-02-cost-comparables.md` with the sources read.
- Only price rows change, and they feed only the cost estimate and display-only text, so `CATALOG_VERSION` stays at
  19. The g1 worked example (`docs/research/2026-12-02-g1-cost-worked-example.md`) is updated to the new estimate.
- EPP stroke **[controller]**: keep `PAD_STROKE_FRACTION` and `NOSE_STROKE_FRACTION` at 0.5. Cite them as
  conservative: below the quasi-static densification strain of 0.60–0.66 at 45 and 60 kg/m³ (Xing et al.,
  Polymers 15(9) 2059, 2023, Table 1, DOI 10.3390/polym15092059). The report sentence stops calling them unsourced.

## D. Root pickers (ruling K-36)

Intent: each root picker chooses the lightest root that passes every downstream check, not the first by OD.
Decision **[controller, K-36 later-queue item]**: add one shared selector, `tubes.lightest_buildable(roots, build,
mass_kg)`. It tries each candidate through the whole downstream chain, catches `KitUnavailable`, and returns the
minimum of the scored mass, with ties going to the smaller OD. If nothing passes, it re-raises the refusal of the
first candidate in OD order, which is today's message.
- Built-up wing: candidates are the stock tubes that fit the root depth and carry the root load cases. The chain is
  `plan_spar` with the root forced (telescoping, socket, insertion), then `place_pin` (pin, bolt and the root-rib
  hole checks), `stiffen_spar` (the D-box ladder) and the overwrap fit between the wing-box plates. The score is
  spar + socket + overwrap + D-box mass. `kit_pod`'s wing-box floor and `pod_fits_kit` call the same selection, so
  the pod is sized around the root the kit builds.
- `pick_socket` ranks `lightest_first` among the tubes that can sleeve the root. Today's OD order already gives the
  lightest; the code now says what the docstring says.
- EPP spar (`epp_wing_spar`): the socket and the insertion check move inside the candidate loop, and the lightest
  passing spar (members + socket) wins. The pin stays in `epp_spar_plan`, because it needs the layout and sizing
  has none. The kit still refuses there, as today.
- Lift boom: candidates are ranked `lightest_first`, and `boom_parts` runs the clamp checks inside the selection.
- Constraint: for the references, the OD pick is already the lightest buildable root (`misc/root_sweep*.out`). No
  golden, pin or reference moves; the golden digest test proves it.

## C. G1-class hybrid catalogue gap (REAL, sourced parts only)

Intent: a G1-class hybrid fallback should match a powertrain, or say clearly why it cannot. The smallest genset
output is 6S (charges to 25.2 V), and every motor the `MOTOR_OVERSIZE_FACTOR` prune leaves (1806, 2212, 2814) is
rated at 21 V or less. The rules are right; the catalogue is the gap.
- Step 1, research **[doc]**. Look for real, sourced parts in either of two classes: (a) small gensets
  (≤ 1 kW) with a regulated 4S or 5S output, with vendor mass, power and output voltage; (b) 1806–2814-class motors
  rated for 6S, with vendor mass, KV, voltage rating and power. Every candidate carries its URL, the date read and
  the exact figures. If nothing real is found, the gap stays: the hybrid failure message keeps naming the voltage
  rule, and the result is reported.
- Step 2, rows. Found parts become rows the existing way. A motor goes into `CRUISE_MOTORS` with its derived rating
  in `DERIVED_MOTOR_RATINGS` (regenerated by `python -m src.tools.propulsion.motor_ratings`). A genset goes into
  `ICE_GENERATORS` with its output variant. Each row carries a source comment. `CATALOG_VERSION` goes 19 → 20.
- Step 3, genset mass. Sizing books gensets at `GENSET_W_PER_KG = 700`, which has no source, while the smallest
  catalogue genset is 350 W at 1.6 kg (219 W/kg). The BOM comes out about 1.45 kg heavier than sized. Proposed
  **[doc, see Open question 1]**: drop the constant. Sizing books
  `genset_mass_kg(P)`, a piecewise-linear interpolation of mass against continuous power over the catalogue's own
  genset rows: it is floored at the smallest row and extrapolated at the largest row's specific power. That way
  sizing books what the matcher can actually pick. The hotel-power price uses the least-squares slope of those
  same rows. Both are derived from existing constants; no new figure appears.
- Constraint: new motor rows compete in every design's matching, so g1, g1_vtail and g1_hand may re-match (Open
  question 2). Step 3 moves g3 and any hybrid design. All moves are recorded.

## A. Kit-structure sizing model, and the g1_epp_hand payload

Intent: for designs the kit covers, sizing's structure model should predict the kit's own non-foam structure.
Then the kit/mass closure starts near its fixed point and settles. Today the model under-predicts the fuselage
(+0.250 kg), the tail boom (+0.139 kg) and the glue (+0.090 kg) on g1_epp_hand. The Raptor mission at 1 h does not
close on the kit's real masses, and every lever tried fails.
Decision **[user]**: fix the model AND swap the camera. The g1_epp_hand example flies the NextVision NightHawk2-UZ
(payload catalogue: 0.320 kg, 6 W, 64 mm), which closes at 3.862 kg sized and built.
Approach **[doc]**: the model books four things, through a new `sizing.kit_structure` module:
1. Pod diameter floor: `max(sized diameter, the kit's own pod)`. The kit's pod comes from `kit_fuselage_diameter_m`
   at the plain-model state, which already runs `size_overwrap`, the plate-gap rule and every other floor.
   Rejected alternative: an analytic floor `2·lap + constant`. The plate gap is not a constant offset: it is
   D − 86 mm on g1_epp_hand, D − 76 mm on g1_vtail and D − 101 mm on g1_hand.
2. Pod areal density `KIT_POD_AREAL_DENSITY_KG_M2`, derived from the kit's own parts. It is the mean, over the
   kit-built references, of the ledger's `fuselage` mass (3 mm birch formers, crutch, plates and bulkheads at
   680 kg/m³, balsa stringers, 0.24 kg/m² cover) divided by the pod's wetted area. The investigation measured
   1.51 kg/m². A committed script (`scripts/derive_kit_pod_density.py`) reproduces the figure, and a guard test
   recomputes it.
3. Tail boom at the stock tube R13 picks: `boom_tube(tail_boom_diameter_m(pod))`, at its section area × length ×
   `carbon_density_kg_m3`. This replaces the 1 mm-wall `CF_TUBE_WALL_KG_M2` estimate. Lift booms keep the model:
   no kit-built reference has them.
4. Glue `glue_hardware` = `glue_fraction` × the glued structure. That is the pod less its cover, the tail boom, the
   spars (EPP) or the built-up wing and tail less their film. It is the kit's own base (`kit_mass._glue`).
- Where it applies **[doc]**: `size_aircraft(..., kit_structure=KitStructure(settings, pod_floor_m))`. The closure's
  first pass sizes the plain model as today. If that design is kit-eligible, it re-sizes once with the kit
  structure, using the run's `FabricationSettings` and the kit pod found at the plain state, and continues from
  that state. If the re-size crosses the Group 2 line, the plain state stands. Group 3 designs (g2, g2_vtail, g3)
  never re-size and are unchanged by construction. Booking the structure only inside the closure keeps the mass
  model continuous in the MTOW root-find: there is no group-dependent switch.
- Order: model fix → example swap → closure-pass check. Before any pin moves, the NightHawk design runs through
  Docker `--spec` with SITL. In the baseline, CAD came out 2.6 % above the host closure.
- Decision rule **[doc]**: if g1_epp_hand still needs more than `MAX_BUILT_PASSES` (8), or its CAD gap exceeds
  ±3 %, stop and report. The cap is not raised to make it pass.

## Re-baseline

- A moves g1 (sizing and layout goldens, avionics baseline), g1_vtail, g1_hand and g1_epp_hand (MTOW, pod, kit,
  passes, the as-built gate rows in `test_as_built_gate.py`, `test_reference_agreement.py` case lists, and numeric
  pins in the test files the plan's Task 14 names). The g1_epp_hand pins also move for the payload swap. The pre-swap
  `test_epp_performance.py` pins stay on a local Raptor variant.
- D: none expected; the golden digest must not move. C: g3 (genset mass) and, if motor rows are added, possibly g1,
  g1_vtail and g1_hand. G3: the sizing goldens gain one key. E, F, G1 and G2: no goldens.
- Gate at the end: the host full suite, the Docker full suite, then every reference in `tests.reference_designs.CASES`
  through Docker `--spec` with SITL on. That includes g1_vtail at 2.5 h (`misc/g1_vtail_2p5.json`), which must now
  pass SITL. The notes get a before → after table with one reason per row.

## Open questions for the user

1. Genset mass basis (C, step 3): it changes g3 and every hybrid design's MTOW. Options: (a) a catalogue
   interpolant, so sizing books what the matcher picks; (b) a published specific-power figure, if the research
   finds one for real small gensets; (c) keep 700 W/kg once a citation is found. Recommended: (a). Any real gensets
   step 1 finds are added as rows, so the interpolant rests on them. The generic rows stay, with their basis stated
   as catalogue estimates.
2. New 6S-rated motor rows (C, step 2) compete in every design's matching, not just hybrids, so the electric g1
   references may re-match onto them. Options: (a) let them compete and record the moves; (b) withhold motor rows
   and add only gensets. Recommended: (a). The catalogue is shared, and a real sourced part that is lighter and
   passes every rule is the better answer.

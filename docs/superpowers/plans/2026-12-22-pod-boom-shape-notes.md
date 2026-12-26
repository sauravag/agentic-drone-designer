# Notes to the pod and boom shape plan: what the switch changed

Started with Task 13a (2026-12-25). Sizing now designs some aircraft with the flat-sided pod.

## Who gets a flat pod

One rule, `sizing/pod_pass.round_pod_reason`, by how the aircraft lands and what it weighs, never by its name.

| Aircraft | Pod | Why |
|---|---|---|
| Rolls on wheels off a runway, camera outside, Group 1 | flat | what Tasks 1 to 12 were built and checked for |
| The same with its payload inside | round, results unchanged | the battery finds no place beside the wing's tubes (g1 and g1_vtail with a 1 kg box: pods of 953 and 898 mm, no kit) |
| Lands on its belly (hand launch) | round, results unchanged | the user, 2026-12-24: until the foam pod exists |
| Lift booms (all Group 2 and 3 references) | round, results unchanged | see "Group 2 and 3" |
| On wheels, past Group 1 | round, results unchanged | see "Group 2 and 3" |

A wheeled Group 1 aircraft that closes only with a round pod keeps it, and its record says why.

## How the loop works

- The pod, the battery's arrangement, the bay's lanes, the wing's joint and the tail boom's tube are held through one mass
  iteration. They are worked out anew from its result until the pod repeats.
- Each cell's pack is weighed together with the pod it needs, so a few long cells no longer make a long pod for free.
- The kit gives back the wing's joint, the boom's tube and any height that its wing box had to add. The first pass has none
  of these; where the wing's joint needs more width than the contents, the first pass is sized once more at that width.
- A kit that can be cut but is not ready to fly is booked with its masses, and its reason goes to the user as a warning.
- Two passes count as the same when pack and tube are the same and every side of the pod and the joint is within 0.5 mm.
- A closed design with a round pod is unchanged to the byte: nine closures of the seven references, 2026-12-25.

## Task 13a: before and after (final figures, fix round 3)

The critic's root lever at 1.06, where both kits build. "Before" is the round g1 on its own kit with the rib cured
(3.352 kg; the app's 3.181 kg was a cycle on the model's masses). After: the flat pods with the wire and the pack as
bought in the voltage choice, each gear leg counted once, the kit making its own room, the pinned pack.

| | g1 before (round) | g1 after | g1_vtail after |
|---|---|---|---|
| Take-off mass, kg | 3.352 | 3.561, settled in 6 | 4.033, a cycle (3.936 / 4.033) the pinned pack did not settle |
| Pod W x H x L, mm | about 157 x 157 x 823 (its own kit's pod; the re-review of 2026-12-25) | 110.8 x 114.1 x 715 | 116.9 x 99.3 x 801 |
| Battery | 4680 3S1P, 1.189 | 21700 power 4S4P, 1.209 | 18650 high-drain 6S5P, 1.351 |
| Drag area CD0 x S, m2 | 0.00631 | 0.00647 (+2.5 %) | 0.00716 |
| Kit at the default station | built (rib cured) | ready | ready |
| OpenVSP: station, margin | not run | 0.388, 0.110, kit ready | 0.550, 0.122, no kit (BM-C1) |

- **g1 against the round one, +0.209 kg:** fuselage +0.206 (the nose leg's parts, the avionics bay's tray, the boom
  mounts), battery +0.020, tail +0.016, cruise motor +0.011, systems +0.006, wing -0.020, landing gear -0.018, boom -0.015.
- **The comparison is not even, three ways:** the round g1 needs the 4 mm rib hole that `wing_parts` gives flat pods
  only; it ranks its voltages by K-8, not by the pack bought and its wire; and its camera's drag sits inside the
  misc factor, where the flat pod counts the camera in the open on its own.
- **For Task 13b, the tube:** the closure picks it with the wing at 0.30. At 0.40, where g1 balances, the same tube holds a
  push of 36 N at the boom's end, not 40. The sheet says both figures. Pick it again at the balanced station.
- Sizing's own first guess is 1.7 % light on g1 and 1 to 4 % on g1_vtail. The kit's masses replace it on the next pass.
- **Not counted, on any design:** the drag of the landing gear.

## Group 2 and 3, tried on flat pods and kept round

| | round | flat | what happened |
|---|---|---|---|
| g2 | 26.07 kg | 24.62 kg, 185 x 196 x 1480 mm | sizes, packs at five stations; lighter than the kit's line now, and its kit is refused at the wing's spar |
| g2_vtail | 28.00 kg | 27.06 kg, 167 x 229 x 1471 mm | sizes, packs at five stations; in OpenVSP it balances at 0.45 with a margin of 0.102 and nothing collides; no kit (Group 3 by weight) |
| g3 | 339 kg | 381 kg, 422 x 683 x 6477 mm | the fuel makes the pod 6.5 m long: 42 kg heavier |
| g1 for 6 hours | not run | 13.3 kg, 150 x 132 x 1301 mm | wheeled Group 2: its kit fails at the side plates' tabs, 1.42 times the limit |

The flat kit has never been built with lift booms, and none of these gets one. The two g2 would gain 3 to 6 % of weight:
worth a switch of their own, after a kit with lift booms.

## Expected moves (for Task 17's one re-baseline)

Red on purpose since Task 13a: each stores a figure of the round g1.

| Test | Was | Is |
|---|---|---|
| `test_layout_golden.py::test_reference_outputs_unchanged[g1-sizing]` | 3.181 kg, 116 x 809 mm round, arm 485 mm | 3.386 kg, 107.9 x 111.0 x 719 mm, 6S3P, arm 602 mm (the first sizing at the default root, before any kit; `f4e67741`, 2026-12-25) |
| `test_layout_golden.py::test_reference_outputs_unchanged[g1-layout]` | the layout of it | the layout of it |
| `test_fpv_isolation.py::test_fixed_wing_run_outputs_match_the_goldens` | files of a quick G1 run | the same files, flat pod. No FPV figure moved |
| `test_avionics.py::test_reference_designs_unchanged_without_jetson[G1 electric fixed-wing]` | 3.181 kg | 3.511 kg |
| `test_cost_references.py::test_g1_worked_example_matches_the_estimate` | the worked example in the cost document | another battery, propeller and wire |
| `test_wing_gust_cases.py::test_reference_wings_build_under_the_gust_cases[g1]` | spar tubes 12x10 with a 10x8 insert, 10x8 with 8x6, 8x6, 6x4, 4 | 14x12, 12x10, 10x8, 8x6, 6x4, 4 without inserts |
| `test_wing_gust_cases.py::test_reference_wings_build_under_the_gust_cases[g1_vtail]` | 14x12, 12x10 with a 10x8 insert, then plain | the same tubes, 14x12 with a 12x10 insert as well |
| `test_ui_requirements.py::test_vtail_example_from_the_picker_sizes_to_its_reference_mtow` | 3.7713 kg at the default root | 4.1664 kg |

Tests that describe the round pod and stay on it: one list with reasons in `tests/round_pods.py`. The shared fixtures
`designs` and `matched_g1` are round too. Mended, for they stated the old rule: `test_boom_choice.py` (4.5 chords, now 4.0),
`test_layouts.py` (one rule for the boom's diameter), `test_kit_pod_flat.py` and `test_flat_foam_blocks.py` (the closure
goes through `closure_kit`), `test_reference_agreement.py` (the settled reference is g1 now, not g1_vtail),
`test_cad_rerun.py` (a pod is handed on as its shape, not as two numbers), `test_pod_contents.py` (a least height).

## The wire in the voltage (Task 13a, the controller's ruling of 2026-12-25)

On a flat pod the matcher adds to each set the wire that its currents need on this airframe (`MatchContext.wiring_kg`,
sizing's own estimate by the routed wiring's rule). On g1_vtail two cells in series cost 0.345 kg of wire, four 0.234,
six 0.175: it now takes six. On g1 the three are within 13 g of each other and six wins by 5 g, but the pack rounds to
six by four cells, 88 g more than four by four: the matcher prices storage without rounding to whole strings (K-8).

| at root 1.06 | before | with the wire |
|---|---|---|
| g1 | 4S4P 1.209 kg, 3.582 kg, settled in 5, kit ready | 6S4P 1.297 kg, 3.689 kg, settled in 6, kit not ready: the nose leg's clamp touches MB-F |
| g1_vtail | 2S16P / 2S11P, 4.365 kg on a cycle, kit ready | 6S4P, 3.807 kg on a kit/no-kit cycle: the motor reaches into its mount plate, or the wing box's bolt is too weak |

Round designs keep their results. Had they counted it (whole closures, same knobs): g1_epp_hand 3.796 -> 3.492 kg,
g1_hand 4.417 the same, g2 26.07 -> 25.19, g2_vtail 28.00 -> 27.14, g3 339.34 -> 338.05.

## The honest "before" (Task 13a review)

The "before" of 3.181 kg is the round g1's sizing on the model's masses, at a closure that cycles: it flies its drag on a
116 mm pod while its kit's pod is 162 mm. On its own kit the round g1 weighs 3.352 kg, and that needs the rib's 4 mm
lead hole, which `wing_parts` gives to flat pods only (round designs keep their results until the re-baseline). The
changes are stated against 3.352: battery +20 g, drag area +3 % (the pod's alone -13 %), loiter power +4.6 %.

The reviewer's mass table by group (g1, root 1.06, kg), with the final figures:

| group | round, model's masses (3.181) | round, its own kit, rib cured (3.352) | flat, final (3.561) |
|---|---|---|---|
| wing | 0.465 | 0.234 | 0.214 |
| tail | 0.082 | 0.031 | 0.047 |
| fuselage | 0.222 | 0.450 | 0.656 |
| tail boom | 0.028 | 0.068 | 0.053 |
| glue and hardware | 0 | 0.064 | 0.064 |
| landing gear | 0.127 | 0.134 | 0.116 |
| systems | 0.095 | 0.101 | 0.107 |
| wiring | 0.160 | 0.163 | 0.164 |
| cruise propulsion | 0.088 | 0.088 | 0.099 |
| avionics | 0.193 | 0.193 | 0.193 |
| battery | 1.081 | 1.189 | 1.209 |
| payload | 0.640 | 0.640 | 0.640 |
| CD0 x wing area, m2 | 0.00535 | 0.00631 | 0.00647 |

## Which shape the shared fixtures give (Task 13a review, item 4)

`designs`, `lever_end_designs` and `matched_g1` are the references as a user gets them: g1 and g1_vtail on flat pods,
the rest round (their sizings are the round fixtures' own). `round_designs`, `round_lever_end_designs` and
`matched_round_g1` are every reference on the round pod. `kit_designs` stays round: it mixes saved round records with
`round_designs`; flat kits are built by `pod_fixtures` (`test_kit_pod_flat`, `test_flat_*`, `test_pod_switch`).

Flat, whole files: the CAD, cost, report and ledger-gate files that use the shared fixtures (test_aero_cad,
test_aero_cad_kit, test_aero_cad_pusher, test_agent_propulsion, test_as_built_gate, test_as_built_limits,
test_avionics_report, test_cost_estimate, test_cost_ui, test_cost_references, test_final_review_minors,
test_flat_oml_docker, test_kit_fix_rereview_minors, test_layouts, test_not_converged_wording, test_oml_failure_reported,
test_openvsp_booms_docker, test_report_pdf, test_supply_rails, test_run_facts, test_kit_spar_inserts), and now also
test_overwrap_pod_growth, taken off `ROUND_POD_FILES`. test_as_built_closure and test_cad_rerun went on the flat pod
and came back: 7 and 16 of their tests need a closure that settles on a ready kit, and none of the flat references
does so after the wire ruling (g1: no kit at root 1.00, not ready at 1.06; g1_vtail: a kit/no-kit cycle, which skips
the CAD re-run). They move when one does.

Round, by file or test, because the round pod's code is what they test:
- test_payload_placement, test_payload_pod_growth, test_pod_growth_shares: payloads inside keep the round pod.
- test_as_built_ledger, test_fabrication_fittings, test_pin_holes' g1, test_fabrication_kit's `test_g1_builds_its_kit_again`:
  kits built by the round placement helpers (`cad_helpers.build_matched_kit`), which on the flat g1 put the battery
  across F-02.
- test_aero_cad: the round pod widened past its fineness ratio, a round and a flat pod's gear item, the assembly whose
  propeller is the layout's (a blunt nose's packed propeller stands 7 mm ahead of its layout's: Task 13b).
- test_aero_cad_kit: a hand-launched g1 (a hand launch is round; a flat pod's nose steers a wheel).
- test_aero_cad_pusher: a pointed nose's motor, the belly line of a hand launch, the legacy record's thrust station.
- test_cost_final_review's bulk spools and test_cost_wiring's whole units need a 12 AWG run, which the flat g1_vtail on
  six cells has not.
- test_packs: the cell the refactor was checked on. test_pod_contents: a round record has no flat choices.
  test_pod_contents_fit: the boxes pinned on round pods. test_wing_seat: a round layout's wing height.
- test_overwrap_pod_growth's undriven pod: the round search (`round_pod_for`).

`ROUND_POD_FILES` keeps nine files (`tests/round_pods.py`, each with its reason).

Since fix round 1 the old shapes are xfail(strict) with "Task 17" in their reason. The drag-correction warning passes
again on six cells (its CD0 is back over 0.0209), so it is not marked. Marked: layout golden g1-layout and g1-sizing,
test_fpv_isolation's G1 run, the avionics G1 baseline, the cost worked example, the cost wiring's g1 gauges, the two
wing gust kits, the V-tail picker's 3.7713 kg.

## The pack as bought (Task 13a fix round 2, the controller's ruling)

On a flat pod the matcher ranks each voltage on hardware, the pack that will be bought (whole strings of the class's
cells, `match_result.pack_estimate`) and its wire; this amends K-8 for flat designs. On g1's own kit six cells won by
5 g of storage while the pack bought was 103 g heavier than three cells' (1.586 against 1.482 kg with hardware and
wire): g1 now flies 4S4P and settles on a ready kit, 3.561 kg. g1_vtail keeps six cells (its wire decides it) and its
closure takes turns between 6S4P (3.936 kg) and 6S5P (4.033 kg).

Round designs keep their results. Had they ranked on the pack bought and its wire (whole closures, same knobs):
g1_epp_hand 3.796 -> 3.920 kg, g1_hand 4.417 -> 4.235 kg (no kit: no stock tube fits its wing), g2 26.07 -> 25.19,
g2_vtail 28.00 -> 27.14, g3 339.34 -> 338.05 (a hybrid's buffer ranks as before; the wire moves it).

## Task 13e: steady and quick (2026-12-25)

- **The battery rule (the user, 2026-12-25):** a flat design is offered 4S and 6S up to 5 kg, 6S and 12S to 10 kg, 12S
  above (`propulsion.series_offer`, basis: the battery survey of the same day); among them the lightest hardware + pack
  as bought + wire, as before. `all_series_counts` (rule-only, hidden from the agent) switches every count back on.
  The class is the closure's own weight, held once a pass crosses into another class (`battery_class_kg`).
- **The pin holds:** a closure whose passes take turns between packs pins the pack that holds the most energy, whole
  (cell, series, strings); the matcher is offered its series and its cell's class alone, and the pack gains a string
  only where it no longer holds. A pinned run that still cycles says what still takes turns.
- **The root step:** a flat design refused "no stock tube fits the wing" on its first pass is stepped by the critic's
  0.03 to the first root where that refusal is gone, before any kit pass; the run's notes say so. g1: 1.00 -> 1.03.
- **The tube chosen once:** the tail boom's tube is kept while the arm, the boom root's moment and twist and the pod's
  length stay within 5 % (`TUBE_HOLD_TOL`, a stand-in that sets only how often it is chosen); the settled state is
  built again with the tube chosen afresh and must be the same kit, else the closure chooses it every pass.
- **Moved by the rule:** the 4 h hybrid g1 (a flat design at ~9 kg) takes 12S, 8.938 kg, not 8S, 8.313 kg
  (`test_propulsion_matching::test_g1_class_hybrid_fallback_matches_a_powertrain`, updated in Task 13e).
- **What the rule will do to the round designs at the re-baseline (Task 17)** (each design's first sizing, the rule
  forced on; whole closures not run): g1_epp_hand 3S4P 2.439 kg -> 21700 4S2P 2.243 kg; g1_hand 4S8P, g2 12S20P and
  g2_vtail 12S19P unchanged; **g3 no longer closes**: its hybrid bus is 49S and over 10 kg the rule offers 12S alone
  (electric: mass spiral; hybrid: no set meets every rule). The rule needs a ruling for hybrids and high-voltage buses
  before it reaches round designs.
- **Round closures keep Task 13a's trigger, not its pin**: a round closure pins only in Task 13a's case (one series
  count, every pass with a kit, verdicts alike), but what it pins is the whole pack, held as a flat closure holds it,
  and the pack chosen is the lightest that holds the cycle's heaviest pass (fix round 1, M1). No round reference meets
  that case: the six round closures are byte for byte those of `fd2f637d`. The broader whole-pack trigger, on
  g1_epp_hand, caught a kit/no-kit cycle of two cells and the run grew to 7.1 kg with no spar.
- **g1_vtail's wing bolts (fix round 1, ruling R2):** with the bay behind the camera and the battery behind the wing
  box the bolts get their own hatch, which starts 8.5 mm (the nut strip's lap) behind the aft socket former F-03; the
  bolt stood 4.1 mm behind F-03's aft face and no opening was over it. The wing box now refuses a bolt station closer
  than F-03's aft face + the lap + the washer's radius + the hatch's clearance (14.0 mm) and takes the next that passes
  every station check. g1_vtail settles READY at the default root, 4.027 kg on 6S5P; g1 does not move. On the short
  flat hand fixtures (round in production) the box reaches further aft: their back stations move to 0.40 and 0.39.
  **What the rule costs (fix round 2):** a wing box up to about 10 mm longer (the bolt and the pin former behind it move
  aft by up to the 14.0 mm less the 4.1 mm the bolt stood), and plates that sit deeper: on the 73 mm "low" pod of
  `test_wing_joint` even the slim joint is refused for the crutch now. It stays unconditional on flat pods (ruling 3(a)).
  Hand launch on a flat balsa pod is no product path: the g1_hand / g1_epp_hand flat-pod cases it put off the full
  section were taken out of this lane's tests; the belly and foam-block mechanics are product on the foam-pod branch.
- **Old saved runs are of no interest (the user):** no compatibility code or tests for old records.- **The pin ratchet can lock in a transient heavier pack (review minor 4 of Task 13e).** A pinned pack only gains strings
  (`pack_pin.raised_pin`): a pass that needs one more string raises the pin, and no later pass brings it down, even when
  that pass was a transient on the way to a lighter state. Seen on g1_vtail at the critic's root lever (x1.06): the pin
  rose from 6S5P to 6S6P and the closure settled there at 4.362 kg, its kit not ready (glue of the cheeks' tabs in the
  firewall, 1.02 times its limit), where the default root settles at 4.027 kg on 6S5P, READY. Kept: the ratchet is what
  ends the pack cycles; the notes of such a run say the pin rose, and the user's path (the default root) is not affected.

## Task 13b: the CAD balance and the longer pod (2026-12-26)

- **The rule as built (`aero_cad/pod_length.py`, ruling 15):** a flat pod on which no wing station balances with its
  kit is lengthened once, at most x1.25 the kit pod search's own length, and searched again; the arm is not touched.
  The length: a balanced station whose kit is refused for a wing box off the full section gets box end behind the
  root's leading edge / (0.80 - station) at the foremost such station; else the CG shortfall to the band's target at
  the station nearest the band from aft x total mass / battery mass. The second search's design is taken when it
  balances where the first did not, or builds the kit the first lacked; else the first's best is kept and
  `CADArtifacts.pod_length_note` says so. A flat pod's search never starts shorter than the pod sizing flew (a CAD
  re-run's built pod). Round pods are never lengthened: the round designs (g1_hand, g1_epp_hand, g2, g2_vtail, g3)
  are byte for byte as before, closures and CAD path alike; `build.py`'s round pod stays for them until the foam pod.
- **g1_vtail in OpenVSP (Docker, 1331 s): NOT READY.** First search on 801 mm: 0.40 SM -0.017 (kit), 0.45 / 0.50 /
  0.536 no slot for the battery and bay, 0.55 SM 0.123 balanced but no kit (BM-C1 crossed by hatch_column_1 over
  1.1 mm; clears 6.1 mm forward or 107.0 mm aft), 0.60 0.265, 0.65 0.413. The rule asks 865 mm ("at station 0.400 the
  CG stands 22 mm behind the target; the battery, 1.351 of 4.049 kg, brings it there from 65 mm further forward"). On
  865 mm: 0.40 SM 0.032, 0.45 no slot, 0.50 0.684 (the battery jumps ahead of the wing box), 0.55 0.821, 0.60 0.287,
  0.65 0.446: no balanced station. The first search's 0.55 is kept, kitless.
- **Why the shortfall rule falls short here:** it assumes the battery slides forward into the length gained. On
  g1_vtail at 0.40 the battery stands behind the wing box, whose aft former is its forward stop and moves with the
  wing; lengthening gains only through the nose's parts, about station x their share of the mass (0.40 x ~0.5): the
  865 mm pod raised the margin at 0.40 by 0.049 where the rule expected 0.127. What bars the stations between 0.40 and
  0.50 is the slot behind the box: it ends where the tail boom starts, at about 0.78 of the pod's length (probe of
  the flat fixtures: 563 mm on 725, 621 on 798, 720 on 922). The battery (184 mm) needs about 314 mm behind the wing's
  leading edge (box ~120 mm, gaps). A slot at station s needs L >= 314 / (0.78 - s): 870 mm at 0.42, 897 at 0.43,
  922 at 0.44; balance at the target lies near 0.43-0.44 on such a pod (synthetic-aero probe: g1_vtail on 922 mm
  balances at 0.40-0.44 within 0.002 of the target, battery 68 mm clear of the boom at 0.40). **Proposed (needs the
  controller's ruling):** a third case in `longer_pod_m` before the CG shortfall: where stations between one too far
  aft and one balanced or too far forward have no slot, the length at which the battery's slot behind the wing box
  reaches past the tail boom's start; about 900 mm for g1_vtail, inside the 1001 mm cap. Not built: it is a new rule.
- **g1 in OpenVSP (Docker, 1071 s): READY, no retry.** First CAD balanced at 0.400 with its kit; the CAD re-run, re-sized
  on the CAD ledger to 3.681 kg, balances at 0.374, margin 0.111, 0 collisions, kit without warning; packed pod 109.9 x
  101.7 x 794.7 mm. The same figures as Task 13e.
- **Why the closure (3.607 kg) and the CAD-ledger re-size (3.681 kg) differ by 74 g, and why the closure does not book
  the CAD's station:** the station is OpenVSP's (the neutral point comes from VSPAERO), which the host closure does
  not run. By key, closure -> re-size: battery +52 g (21700 4S4P 1.209 kg -> 18650 high-drain 4S7P 1.261 kg: the
  pack the heavier re-size picks, which also gives the longer, lower pod), wiring +36 g (routed at the packed
  positions against sizing's estimate, K7), tail boom +9 g, gear and systems +4 g, fuselage -25 g and glue -2 g (the
  kit at 0.374 on its own pod against the closure's at the default station). The station itself moves the kit by
  about -18 g; the rest is the routed wiring and the pack re-pick, which the closure cannot know before the CAD.
- **The controller's ruling (2026-12-26) and what it gave.** Built: the slot case (`pod_length._for_the_slot`), the
  shortfall rule refused (and said so) where the battery stands behind the wing box, and the balance search bisecting
  beside a jump midpoint that has no slot (`build._untried_in`), without which the 0.40-0.44 band was never tried.
  The run's notes now list, item by item, why a CAD-ledger re-size differs from the closure (g1: battery +52 g with
  the pack re-pick, wiring +36 g, fuselage -25 g, tail boom +9 g; the station itself about -18 g of kit).
- **g1_vtail in OpenVSP on the slot rule (Docker, 2136 s):** the first search on 801 mm as before; the rule asks 866 mm
  ("about 0.440, where it needs 295 mm behind the wing's leading edge before the tail boom starts"); the second search
  balances at **0.425, SM 0.086, with a kit**, the hatch columns clear of BM-C1 (no crossing reported). The CAD re-size
  on that ledger: 4.027 -> **4.088 kg** (fuselage +28 g, wiring +16 g, tail boom +9 g, gear +4, glue +2, systems +2),
  re-run balanced at 0.425, **SM 0.083**, 0 collisions, kit cut but **NOT READY**: the firewall bends at 1.01 times its
  limit in the nose slapping down, and the tail cone's cover beside BM-1 at 1.06 times its limit in the tail's
  greatest load. Both are strength checks of the nose and the boom mount, not this task's placement rules: left as
  they are, reported.
- **Full suite #1 (Task 13b, 2026-12-26):** 308 files on 3 workers, 7867 passed, 51 skipped, 12 xfailed, 8 failed (2 h 58
  min, load 7-19). One failure was this task's own change (the jump-midpoint test, which now follows the bisection);
  the other seven had been red since Task 13a/13e: four stub propellers, the battery rule's knob words, and two g1
  tests from before the root step. All eight are fixed. UI files, serial: 162 passed, 1 skipped, 1 xfailed, and 1 red:
  `test_ui.py::test_app_runs_a_sizing_only_design_headlessly` times out at AppTest's 120 s, because g1's closure (root
  step plus its kit) takes 156-171 s alone. That is a run-time fault from Task 13e, left red, its limit not raised.
- **User decision, 2026-12-26: "No wheels" for the V-tail pusher.** g1_vtail as a wheeled reference is being retired
  by a separate task. The slot case built for it (`pod_length._for_the_slot`) stays in, tested, with no remaining
  wheeled user.
- **Fix round 1 (Task 13b):** a flat kit fault no pod cures (a mount or arrangement fault) is booked as it is on any
  pass, without the pod search: g1's closure 141 -> 112 s at a load of 10-13 (pass 2 at x1.03: 63 -> 34 s), the same
  result to the last digit. `test_ui.py::test_app_runs_a_sizing_only_design_headlessly` then took 113 s alone against
  its 120 s, no margin on a shared machine, so its limit is 300 s like the other UI tests that run a closure: the
  default form runs g1's full flat-kit closure (Task 13e: root step and kit), 113 s alone, inside the 200 s picker aim.
- **What covers the jump-bisection change (703d308c):** not the round designs' byte-identical dumps (they compare
  closures, which never call the CAD balance search) nor g2_vtail's OpenVSP run (it balanced with no jump). It is
  covered by the stub searches: `test_pod_length_retry::test_a_jump_whose_midpoint_has_no_slot_is_searched_between_it_and_the_ends`
  and `test_aero_cad_kit::test_refine_stops_when_the_jump_midpoint_cannot_be_packed`, and on real geometry only by
  g1_vtail's OpenVSP run (0.425 found on 866 mm).
- **test_pipeline's "+27.0 % (tolerance +-3 %)" for g1:** the sizing-only run's g1 is kit-built ("kit"), so its
  warning is the as-built agreement gate's; the test hands it a stand-in CAD record whose as-built mass is 1.27 x the
  sized MTOW and that has no CAD ledger, so the gate compares the totals (the gear not separable without a ledger):
  sized 3.607 kg against built 4.581 kg, +27.0 %, outside the 3 % tolerance.

## Task 13g: the V-tail pusher has no wheels (2026-12-26)

- **The rule:** a single-boom V-tail pusher may not take off from a runway (`requirements.VTAIL_PUSHER_NO_RUNWAY`, the
  user's "No wheels"): it is launched by hand or vertically. g1_vtail, the wheeled reference, is retired: its preset,
  its reference image, its test fixtures and data. The remaining designs (g1, g1_hand, g1_epp_hand, g2, g2_vtail, g3)
  close byte for byte as at 1bcf5647.
- **Removed with it:** the slot case of `pod_length` (`_for_the_slot`, `_balances_at`, `_Search.no_slot`; the
  CG-shortfall rule stays refused where the battery stands behind the wing box), the pusher's propeller in the
  tail-strike gear rule (`gear._tail_leg_height_m`) and the boom-end motor on a flat pod's boom (`boom_loads`,
  `boom_flutter`'s wires). A flat pod is the wheeled pod, so no flat pod has a pusher any more.
- **A check owed at the re-baseline (Task 17): the jump bisection of Task 13b (703d308c) has no real-geometry exercise
  left.** Its one was g1_vtail's OpenVSP run (0.425 found on 866 mm). The stub searches still cover it
  (`test_pod_length_retry::test_a_jump_whose_midpoint_has_no_slot_is_searched_between_it_and_the_ends`,
  `test_aero_cad_kit::test_refine_stops_when_the_jump_midpoint_cannot_be_packed`); Task 17 should look for a real
  design whose balance search meets a jump, and say so if none does.
- **The folding propeller on every V-tail launch (hand and vertical)** is not on this branch: here only a hand-launched
  pusher folds (`clearance.always_folds_propeller`). The merge of `feat/pod-boom-light` / `feat/vtol-legs` brings
  `needs_folding_prop` / `needs_folding_cruise_propeller`; that merge must also drop their wheeled-V-tail code (the
  pusher's take-off propeller clearance in `gear.py`, the runway clause of `needs_folding_prop`, `VTAIL_PROP_NOTE` /
  `SPARES_LABEL`, `tests/test_vtail_folding.py`).

### Task 13g fix round 1 (2026-12-27)

- **Ruling on the launch:** for a V-tail pusher, `launch_method` auto resolves to a hand launch on a fixed-wing, a
  runway beside it or not (`topology.resolved_launch_method`), and the run says so (`topology.VTAIL_AUTO_HAND_NOTE`:
  "... if it is too heavy to throw, choose VTOL or the tractor layout"). Only a stated runway launch is refused.
- **Not every non-round pod is a wheeled one:** the foam pod (feat/foam-pod) carries the hand-launched V-tail pusher
  g1_epp_hand and reads `boom_loads.boom_cases` and `boom_flutter.flexible_boom`. So the boom-end motor's loads and
  its wires stay in both (restored, with `tests/test_boom_end_motor.py`), and the V-panel and leads code of
  `tail_hold` / `tail_joint` / `tail_words`, the `not is_pusher` blunt-nose branches and the boom-end motor plate stay.
  Removed for good: the pusher's propeller as a tail-strike point (`gear._tail_leg_height_m`, `boom_loads.tail_strike`)
  and the pusher's pitot through a blunt nose's cowl (`nose_gear.pitot_tube` and its callers): wheels only.
- **A wheeled pusher layout to come (the twin-boom pushers)** needs its own propeller tail-strike point again in
  `gear._tail_leg_height_m` (and in `boom_loads.tail_strike`).
- **Owed at the foam merge:** the tail_hold V-tail tests on the foam g1_epp_hand (the V-tail's root by hand, a panel's
  twist at its control's stop, a pusher's leads behind the tail, the repair test's 7.2 mm against
  `tail_hold.ONE_PLACE_BASIS`; they were g1_vtail's flat-kit tests and need a V-tail on a non-round pod); a probe of a
  built-up V-tail on the foam pod; and a re-check of the GPS mast at station 0.35 on g1_epp_hand (pinned as a strict
  xfail in test_aero_cad_pusher). The built-up V-tail's panels are tested on saved g2_vtail's tail parts meanwhile
  (`tests/test_fabrication_vtail_panels.py`).

## Task 13d: weight back (lane podboom-light)

Pins that Task 13d moved on purpose, updated in their tests (not left red): the static margins of the two wheeled
designs in `test_nose_mount.py::test_it_balances_by_the_codes_own_neutral_point` (g1 0.129 -> 0.117, g1_vtail
0.120 -> 0.110: the nose is lighter by the spring, seats and rings, and the trays' holes); the spring's coil (45 mm
before, now the spring's own `coil_m`), its seats' size (50 mm before, `LegSpring.seat_m`) and the rings' tube (40 mm
before, `LegSpring.ring`) in `test_nose_leg.py` and `test_nose_mount.py`. No golden moved: no stored golden holds a flat
kit's nose or trays.

Red at fb6377c1 already, not by Task 13d (run on an export of fb6377c1, 2026-12-25): six tests of `test_pod_switch.py`
(the two agreement tests, the kit cut but not ready, the wrap's width, the battery that sets the width, the height the
kit added) and both cases of `test_flat_balance.py::test_the_battery_is_placed_by_the_finished_kits_weights` (g1 0.129,
g1_vtail 0.120 against a target of 0.110, since the nose leg was booked at the nose). With Task 13d g1_vtail is back on
its target and g1 stands at 0.119: its battery has no room further forward.
`test_slider_mounts.py::test_the_battery_is_stopped_on_every_side_and_strapped` now picks the strap's slots out of the
tray's holes by their straight edges.

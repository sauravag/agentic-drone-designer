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

## Task 13a: before and after

The critic's root lever at 1.06, where both kits build. "Before" is today's app; its g1 needs a second look, below.

| | g1 before | g1 after | g1_vtail before | g1_vtail after |
|---|---|---|---|---|
| Take-off mass, kg | 3.181 (its own kit makes it 3.35) | 3.582 | 3.751 | 4.365 or 4.240, takes turns |
| Pod W x H x L, mm | 162 x 162 x 809 | 111 x 114 x 715 | 164 x 164 x 854 | 110 x 103 x 839 or 118 x 109 x 752 |
| Tail arm, chords (mm) | 3.33 (485) | 4.0 (619) | 3.24 (513) | 4.0 (683) |
| Boom's tube, mm | by the pod's size | 25 x 23 | by the pod's size | 25 x 23 or 24 x 20 |
| Battery, kg | 3S8P, 1.081 | 4S4P, 1.209 | 4S6P, 1.297 | 2S16P, 1.441 or 2S11P, 1.387 |
| Loiter the pack holds, min (120 asked) | 123 | 123 | 122 | 121 |
| Fuselage by the kit, kg | 0.465 | 0.622 | 0.483 | 0.654 |
| Kit at the default station | built | ready | built | ready |
| Closure passes, seconds alone | 4, 109 | 5, 101 to 120 | 5, 87 | 6, 283 to 327 |
| OpenVSP: station, margin | not run | 0.40, 0.119, ready | not run | **balances nowhere on this pod** |

- **The round g1 was never at rest.** The app's 3.181 kg is the first pass of a cycle: with its own kit's masses it weighs
  3.243, then 3.367, then the kit is refused for the hole in a thin rib. With the cure of commit `02d8f6cf` the round g1
  settles at 3.352 kg. Against that the flat one is 0.23 kg heavier, not 0.40.
- **Where g1's 0.23 kg is:** the fuselage +0.172 (nose mount, hangers, trays, boom mounts, side doublers, hatches), the
  landing gear +0.042, battery, tail, motor and small parts +0.05, wing and boom -0.04.
- **g1_vtail's 0.6 kg:** fuselage +0.17, wiring +0.15, battery +0.14, landing gear +0.08, the wing and the rest follow.
  The wiring is a matter of voltage: past some 270 Wh the matching takes two cells in series instead of four, for a
  battery 54 g lighter, and does not see that the wires get 0.13 to 0.15 kg heavier. With two cells left out, g1_vtail
  settles in 4 passes at **4.162 kg**, its kit ready.
- **g1_vtail for Task 13b:** its battery is 236 mm long, and on 839 mm of pod it finds no place from station 0.40 to 0.55.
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
| `test_layout_golden.py::test_reference_outputs_unchanged[g1-sizing]` | 3.181 kg, 116 x 809 mm round, arm 485 mm | 3.511 kg, 92 x 95 x 947 mm, arm 613 mm (the first sizing, before any kit) |
| `test_layout_golden.py::test_reference_outputs_unchanged[g1-layout]` | the layout of it | the layout of it |
| `test_fpv_isolation.py::test_fixed_wing_run_outputs_match_the_goldens` | files of a quick G1 run | the same files, flat pod. No FPV figure moved |
| `test_avionics.py::test_reference_designs_unchanged_without_jetson[G1 electric fixed-wing]` | 3.181 kg | 3.511 kg |
| `test_cost_references.py::test_g1_worked_example_matches_the_estimate` | the worked example in the cost document | another battery, propeller and wire |
| `test_drag_correction_agent.py::test_the_warning_states_sizings_build_up_and_the_measured_correction` | zero-lift drag of the plain g1 0.0209 (`BASE_CD0`) | 0.0208 |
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

The reviewer's mass table by group (g1, root 1.06, kg; before the wire in the voltage and the gear counted once):

| group | round, model's masses (3.181) | round, its own kit, rib cured (3.352) | flat (3.582) |
|---|---|---|---|
| wing | 0.465 | 0.234 | 0.209 |
| tail | 0.082 | 0.031 | 0.047 |
| fuselage | 0.222 | 0.450 | 0.622 |
| tail boom | 0.028 | 0.068 | 0.053 |
| glue and hardware | 0 | 0.064 | 0.064 |
| landing gear | 0.127 | 0.134 | 0.176 |
| systems | 0.095 | 0.101 | 0.107 |
| wiring | 0.160 | 0.163 | 0.164 |
| cruise propulsion | 0.088 | 0.088 | 0.099 |
| avionics | 0.193 | 0.193 | 0.193 |
| battery | 1.081 | 1.189 | 1.209 |
| payload | 0.640 | 0.640 | 0.640 |
| CD0 x wing area, m2 | 0.00535 | 0.00631 | 0.00649 |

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

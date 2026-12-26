# Slimmer Pod and Longer Boom Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Revised 2026-12-23, after Task 7, for the user's decision: option B.** The wing's tubes pass through the pod's sides; the
> bolted saddle is dropped. Tasks 1-5 stand as built. Tasks 7 to 17 below replace the earlier ones, with the same numbers and
> letters added where one was too big or new (6b, 7b, 8a, 8b, 8c, 13a, 13b). Line numbers are of e4e446b.

**Goal:** A flat-sided pod with rounded corners sized from its contents, the wing's tubes through the pod's sides, and a
tail arm of 4.5 wing chords, for both pod-and-boom layouts, through sizing, CAD, kit, simulator, report and UI.

**Architecture:** One immutable `PodShape` (width, height, corner radius, length, profile) replaces every "pod diameter"
and first describes today's round pod exactly. The flat pod, its wing box, kit search, foam blocks, packing and boom
choice are then built and tested on explicitly flat pods while the app still designs round ones. One task (13) switches
sizing over. Data flows one way inside a sizing pass: pack → contents → pod → mass and drag; the kit only verifies and
widens the pod.

**Tech Stack:** Python 3.11 (Docker) / 3.12 (host), pydantic, build123d, aerosandbox 4.2.10, OpenVSP 3.56 (Docker),
JSBSim, ArduPlane SITL (Docker), pytest; Streamlit UI, FastAPI + TypeScript web UI.

**Spec:** `docs/superpowers/specs/2026-12-22-pod-boom-shape-design.md` (approach C approved 2026-12-22, wing joint
amended 2026-12-23), with `docs/images/pod-boom-proposal.png`.

## Global Constraints

- Tail arm = 4.5 wing chords by default. The pod's sizes come from its contents with today's clearances and wood margins.
- Never invent a figure. A new constant has a dated primary source in a `*_BASIS` string, or says "stand-in" there.
- **Tasks 1-12 change no design**: the goldens and pinned masses stay as they are. A moved golden before Task 13 is a bug.
- From Task 13a to Task 16, append each legitimately moved test (id, task, one-line cause) to
  `docs/superpowers/plans/2026-12-22-pod-boom-shape-notes.md`, "Expected moves", and leave it for Task 17, the ONE
  re-baseline. Any other failure is a bug in the task.
- **Sampling (user, 2026-12-23), in place of full suites.** The full host suite runs twice: at the end of Task 13b and
  in Task 17. Every other task runs its named files, `GOLDENS`, and `SAMPLE`. Fast random checks: 300 cases, fixed seed,
  plus the known edges; slow ones (seconds each): 60. Design runs: g1, g1_epp_hand, g2_vtail, and another only for a
  known risk, said why. Stations: front, middle, back, plus any that failed before. "Before" results are reused, not
  re-run. A failure is fixed, then a NEW sample drawn. Reports state sample, seed, failures and what was not checked.
- `SAMPLE` = 300 tests drawn with `random.sample`, seed = the task's number (8a: 81, 8b: 82, ...), from
  `pytest --collect-only -q`, less the files the task names and tests known to take over 60 s. Keep the list in the task's
  log folder.
- No new design-loop lever: the critic and the LLM gain no knob. Non-convergence is reported honestly. Gust and flutter
  limits do not change. Recovery times are reported, not gated. EPP designs are hand-launched only. No moulded foam.
- The LLM never does the maths. FPV code and FPV goldens do not change.
- No Python 3.12-only syntax. Files stay under 800 lines, `src/ui` modules under 400. Near the limit now: `tubes.py`
  790, `cad_packer.py` 763, `build_kit.py` 756, `mission_solver.py` 755, `wing_parts.py` 754. New code goes in the new
  modules named below; those five only gain calls, and each task ends with `wc -l` on the files it touched.
- A `...` in a test below is a requirement in its name: the implementer writes the assertion and shows it failing first.
- Tests first. Frozen dataclasses, type hints, no mutation, no swallowed errors.
- `HOST <files>` = `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables /Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`
- `DOCKER <files>` = `docker run --rm --user root -v "$PWD":/app -w /app isr-forge:latest sh -c 'pip install -q --root-user-action=ignore "fastapi>=0.115" "httpx>=0.27" && runuser -u forge -- env PATH="$PATH" python -m pytest -q -p no:cacheprovider <files>'`
- `GOLDENS` = `HOST tests/test_layout_golden.py tests/test_fpv_isolation.py tests/test_fpv_golden.py tests/test_as_built_closure.py tests/test_reference_agreement.py`
- Commits: `<type>: <description>`, ending with `Co-Authored-By: WOZCODE <contact@withwoz.com>` and
  `Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G`.

## Review Focus

1. ~~An old run saved with a round pod opens~~: dropped (ruling R3 of Task 13e's fix round 1, 2026-12-26: old saved
   runs are of no interest to the user in development; no compatibility code or tests for old records).
2. **A tall camera on a hand-launched aircraft**: it must not become the first thing to hit the ground (Task 11).
3. **A battery that cannot be taken out**: the hatch is where the battery was packed, and wide and long enough for it (Tasks
   8c, 11).
4. **A long boom that lets the tail hit the ground** at rotation, or at belly landing: the gear is taller, or the arm is
   shorter, with the reason reported (Tasks 12, 14).
5. **A heavier wing or other tube stock** than the references': the wrap or the sleeve no longer fits the pod sizing
   chose. The pod widens or the kit is refused in words, never a traceback or an overlap (Tasks 8a, 9, 12).

## Facts measured for this plan

From a host closure of each reference on this branch (g1 at root ×1.03, g1_hand at AR 9.07, g1_epp_hand at 9.0 m/s):

| Case | MTOW kg | Chord mm | Arm today, chords | Pod sized / flown mm | Battery group mm |
|---|---|---|---|---|---|
| g1 | 3.18 | 146 | 3.33 | 116 / 162 × 809 | 173×86×73 |
| g1_vtail | 3.77 | 159 | 3.23 | 122 / 165 × 856 | 184×92×76 |
| g1_hand | 4.42 | 322 | 1.68 | 129 / 197 × 902 | 190×95×78 |
| g1_epp_hand | 3.80 | 249 | 2.07 | 123 / 178 × 858 | 163×81×69 |
| g2 | 26.07 | 349 | 2.80 | 233 / 271 × 1631 | 379×190×153 |
| g2_vtail | 28.00 | 362 | 2.77 | 239 / 280 × 1673 | 393×197×131 |
| g3 | 339.3 | 705 | 3.27 | 548 / 716 × 4370 | 569×284×190 |

- Both hand-launched designs have short arms in chords today, so 4.5 chords is a far bigger change for them than for g1.
  The spec's "almost no weight" trial covered the runway G1s only.
- **OpenVSP 3.56 spike, for the dropped wing on top** (117×95×650 mm rounded-rectangle pod, 194 mm root sd7037 wing,
  tail boom). Wing chord line 0 to 12 mm below the pod's top: one valid solid. 4, 8 and 12 mm above it: two valid
  solids. A separate fairing body between them gave no solid at one of four heights. So the wing stands clear of the pod
  with no fairing body.
- build123d fuses two separate plain boxes correctly, but not two of OpenVSP's surfaces: the fuse left an invalid face on
  the pod and lost about 0.7 % of its volume (Task 3). The OML loader (`aero_cad/oml.py`) fuses only solids that overlap.
- **Option B's wing box on flat pods** (2026-12-23; today's code, only the wing's height set by the rule of Task 8a;
  scripts in the session's scratch folder `plan-optionb/`). It passes on all four Group 1 designs, tubes 25 to 32 mm
  below the pod's top:

  | | g1 | g1_vtail | g1_epp_hand | g1_hand |
  |---|---|---|---|---|
  | Pod from the contents, W x H x L, mm | 111.3 x 103.2 x 687 | 116.1 x 107.3 x 707 | 110.1 x 102.1 x 643 | 121.9 x 114.5 x 687 |
  | Root tube, sleeve OD, wrap length, mm | 12x10, 14, 92.2 | 14x12, 16, 91.3 | 18x16, 20, 90.7 | 20x16, 24, 103.8 |
  | Least width for the wrap, mm | 111.2 | 110.3 | 109.7 | **122.8** |
  | Tube axis below the top, mm | 25.1 | 26.7 | 27.9 | 31.8 |
  | Wing box's lowest point below the top, mm | 35.9 | 38.4 | 41.8 | 47.4 |
  | Bay's top to that point, mm (5 needed) | 15.8 | 17.4 | 8.8 | 15.7 |
  | Stations where the box builds | 0.22-0.60 | 0.16-0.60 | 0.16-0.44 | 0.14-0.34 |
  | Fore tab's load, worst case, N | 154 | 174 | 259 | 397 |
  | Its bearing ratio: 3 mm tab today / the cure | 1.71 / 0.85 | 1.93 / 0.97 | 2.88 / 0.72 | 4.41 / 0.74 |
  | The cure: tab, sheets in the fore former | 6 mm, 1 | 6 mm, 1 | 6 mm, 2 | 6 mm, 3 |
  | Stations that balance (E), arm in chords, pod | 0.34-0.39 at 4.5, 687 | none at 707; 0.43-0.45 at 780 | 0.38-0.44 at 2.0-2.25, 643 | 0.38-0.39 at 780 |

  Today's round kits carry the same tab loads (153, 178, 258, 395 N) on 3 mm tabs: **all four are over the limit, 1.7 to
  4.4**. `wing-joint-comparison.md` gives 0.98 and 2.33 for g1 and g1_hand because it lets the former behind the sleeve
  share the load; that former keeps as little as 2 mm of wood over the plate, so Task 7b does not count it.
- **The wing inside a flat pod in OpenVSP 3.56** (Docker, before the boom fix): g1, g1_vtail and g1_epp_hand give one
  valid solid at all 10 stations tried. **g1_hand with a 3.5- or 4.5-chord arm gives none, at any station, height or pod
  size tried; without its tail boom, or with today's arm, it does.** So the boom's body is at fault, not the wing. Task
  6b, the merge of the boom fix, should cure it and has to prove it.
- Section parameters in OpenVSP: `RoundedRect_Width`, `RoundedRect_Height`, `RoundRectXSec_Radius`.

## Decisions this plan makes

Rulings 1, 2 and 10 to 18 were made in the revision of 2026-12-23. "Wrong" says what it costs if a ruling is wrong.

1. **Wing joint** (user, 2026-12-23): today's in-pod wing box, on the flat pod: spar, sleeve, two side plates, formers. The
   saddle's layout, checks and constants are deleted; its load cases and their sources stay for the tab check (Task 7b).
2. **Where the tubes stand.** As high as the plates allow with their tops under the rounded corner: `cover 1.5 + web 2 +
   the corner's radius inside those + web 2 + half the sleeve's hole + the dihedral's rise to the side`. It needs the
   sleeve's size, so the design carries its joint (`WingJoint`: sleeve, wrap, boss) from the kit back to sizing, as it
   does its mass. Why: a rule by the root's thickness puts g1_hand's tubes 10 mm too low. Wrong: a few mm of height.
3. **Corner drag** uses Götten et al. 2021 (Task 2), about +4 % on the pod's form factor. Raymer's round-body formula stays
   the base, so a round pod's drag does not move.
4. **Propeller limits leave the pod.** `PROP_MAX_TO_FUSELAGE_DIAMETER_RATIO` and `PROP_TO_FUSELAGE_DIAMETER_RATIO` keep
   today's weight-based reference diameter. Otherwise a slimmer pod would shrink the allowed propeller.
5. **Tail-boom tube**: the lightest stock tube that passes R26 (tail loads with gusts, boom-end motor) and fits the tail
   cone, instead of the largest within a quarter of the pod. No boom-stiffness check exists today and none is added; the
   boom's tip deflection is reported, not gated.
6. **Arm shortening** lives in the kit/mass closure, in 0.25-chord steps down to 2.0. It has two causes: no tube passes,
   or an EPP design's boom or tail would land before its belly pad.
7. **Longer pod for balance**: one retry in the CAD balance, with its reason. The existing CAD re-run then re-sizes on it.
8. **Runway tractors get gear tall enough** for the boom to clear the ground at the 12° rotation already used for the
   propeller. This adds some gear mass.
9. **Not modelled, and stated in the report**: the hatch lids' step in the air, the hatches' effect on the pod's stiffness,
   the wing-position part of dihedral effect, and the moment of the wing's drag above the CG.
10. **Least width.** `wrap + 2 x (plate 3 + boss 3 + cover 1.5 + web 2)` = wrap + 19 mm, given to `best_pod` as
    `min_width_m`. Sizing and kit agree because both take it from the same `WingJoint`, and the closure settles only
    when it repeats. Wrong: one more closure pass.
11. **Tab check, all kits.** Only the two formers the plates are tabbed into count. The fore one takes 80 to 95 % of the
    load. The cure is a second 3 mm sheet on the fore tab, then one or two more sheets on the fore former. Ordinary
    limit of 1.0 with the 1.5 factor inside, since the joint has a known example. Wrong: about 11 g on g1_hand.
12. **Today's round kits need the fix too.** Task 7b runs the check on them and prints the result and the cure on the build
    sheet, without changing a part, so no golden moves. Flat kits get the parts (8b); round kits are retired in Task 16.
    Master could have the check as well, if the user wants (see "Open questions"): a small port, since master has neither
    `PodSection` nor the load cases.
13. **The battery** keeps clear, along the pod, of the sleeve and wrap and of the fore former, on either side. It may stand
    across the pin former and the one behind the sleeve. The avionics may pass under. Why: the fore former must stay whole,
    also under the hatch. Wrong: g1_hand's battery sits about 30 mm further forward than it could.
14. **Top margin 6.5 mm, not 9:** cover, web and stringer, as below. The 9 mm was the saddle's deck and nuts. Wrong: 2.5 mm.
15. **g1_hand gets a longer pod, not a shorter arm.** The approved design says a design that does not balance gets a
    longer pod, and the arm shortens for the boom or the belly only. It happens in the CAD balance (Task 13b), at most
    25 % longer. Task 17 compares both ways for the user. Wrong: about 45 g on g1_hand, the longer pod's skin.
16. **Hatches:** a lid over the battery, and one over the wing bolts where the battery's does not reach them. They use the
    existing opening rules, as belly windows do. No hinge, no latch, no strength check. Wrong: a weaker shell, load-tested.
17. **Hard landing:** nothing is designed to break away. The build sheet says what to look at. Wrong: a cracked plate
    missed.
18. **Group 2 and lift booms: noted only.** The nylon-bolt limit is gone, so option B does not rule Group 2 out. But both
    of its references are over the kit's Group 2 line (26 and 28 kg), so they have no kit today either, and today's spar
    checks refuse them on flat pods up to 270 mm wide (inserts, sleeve, pin edge). Nothing is built for them. Since no
    Group 1 reference has lift booms, no flat kit with lift booms is tested. A design without a kit takes its wing height
    from the root's thickness instead of a sleeve.

## Open questions for the user

**1. Today's round kits (new, 2026-12-23).** They are what the app gives out until this branch ships, and their
side-plate tabs are over the limit on all four Group 1 designs.
- **(a) Recommended:** port Task 7b's check to master as its own small pull request, so that every build sheet says so and
  gives the cure. No part, weight or golden changes there.
- (b) Leave master as it is and tell nobody to cut a kit before this branch ships.
- (c) Also change the round kits' parts on master: a re-baseline there for a shape that is about to be retired.

No task here waits for the answer.

**2. Asked on 2026-12-22, not answered; the default stands.**

**A camera on a hand-launched aircraft.** The spec hangs a tall camera below the pod. A hand-launched aircraft lands on
its belly, so a hanging camera would hit first, and the EPP kit already refuses that.
- **(a) Recommended, and what Task 11 builds:** on hand-launched designs the camera's bottom stays flush with the belly, as
  today, and its top stands above the slim nose.
- (b) Make the pod as tall as the camera (129 mm for the Raptor): heavier, with more drag.
- (c) Let it hang, and accept landing on it.

Only Task 11's launch rule depends on the answer.

## File Structure

New in `src/`:
- `tools/sizing/pod_shape.py` — `PodShape`, `PodSection`: the only description of the pod.
- `schemas/pod.py` — `PodRecord` as saved; `tools/sizing/pod_record.py` — record ↔ shape, old records included.
- `tools/sizing/pod_contents.py` — boxes inside the pod, pack arrangements, the pod they need.
- `tools/sizing/wing_seat.py` — the tubes' height, the pod's least width and the joint's station, from a `WingJoint`.
- `tools/sizing/pod_pass.py` — contents to pod, once per sizing pass.
- `tools/fabrication/formers.py`, `crutch.py` — moved out of `fuselage_parts.py` (800 lines, at the limit).
- `tools/fabrication/wing_joint_loads.py` — the wing's limit load cases at the pod (from `saddle_checks.py`, deleted).
- `tools/fabrication/side_plate_tabs.py` — the tab check and its cure; `wing_joint.py` — the joint settled on a pod.
- `tools/fabrication/hatch.py` — the top hatches.
- `tools/fabrication/boom_choice.py` — tail-boom tube choice.
- `tools/as_built/tail_arm.py` — the arm-shortening search.

New elsewhere: `tests/pod_fixtures.py`;
`tests/test_{pod_shape,pod_record,pod_contents,wing_seat,wing_joint_loads,side_plate_tabs,wing_joint,flat_wing_box,hatch,flat_pod_kit,kit_pod_flat,flat_foam_blocks,flat_packing,boom_choice,tail_arm,pod_switch,pod_length_retry,old_round_runs}.py`,
`tests/test_flat_oml_docker.py`; `docs/research/2026-12-22-pod-saddle-sources.md`; the notes file.

---

### Task 1: One description of the pod, still round

**Files:**
- Create: `src/tools/sizing/pod_shape.py`, `src/schemas/pod.py`, `src/tools/sizing/pod_record.py`
- Modify: `src/tools/aero_cad/layout.py:51-56,152-201,303-327`, `src/schemas/state.py:130-234,292-324`
- Test: `tests/test_pod_shape.py`, `tests/test_pod_record.py`

**Interfaces:**
- Produces, in `pod_shape.py` (imports `math` only):
  - `POD_PROFILE` (today's `FUSELAGE_PROFILE` values), `POD_WETTED_FACTOR = 0.75`, and
    `POD_CORNER_RADIUS_FRACTION = 0.125` of the smaller side (basis: "stand-in: a design choice")
  - `@dataclass(frozen=True) PodSection(half_width_m, half_height_m, corner_radius_m)` with `half_width_at(z_m) -> float`,
    `half_height_at(y_m) -> float` (0.0 outside), `inset(d_m) -> PodSection`,
    `holds_box(y_m, z_m, half_y_m, half_z_m, eps_m=0.0) -> bool`, `perimeter_m`, `area_m2`
  - `@dataclass(frozen=True) PodShape(width_m, height_m, corner_radius_m, length_m)` with `round_pod(diameter_m, length_m)`,
    `flat(width_m, height_m, length_m)`, `is_round`, `section_at(x_m) -> PodSection` (all three dimensions scale with
    `POD_PROFILE`), `constant_section_m -> tuple[float, float]`, `corners_between(x0_m, x1_m) -> list[float]`,
    `min_section(x0_m, x1_m)`, `max_section(x0_m, x1_m)`, `equivalent_diameter_m` (√(4A/π)), `wetted_area_m2`
    (perimeter × length × 0.75), `grown_to(other) -> PodShape`
- Produces: `PodRecord(width_m, height_m, corner_radius_m, length_m)`; `SizingOutput.pod`, `SizingOutput.built_pod` and
  `CADArtifacts.pod`, each `Optional[PodRecord]` with `exclude_if` None; `sized_pod(sizing) -> PodShape`,
  `built_pod(sizing) -> Optional[PodShape]`, `cad_pod(cad) -> Optional[PodShape]`, `record_of(shape) -> PodRecord`.
  A record without the new field gives `PodShape.round_pod` from its old diameter and length.
- Produces: `AircraftLayout.pod: PodShape`; `fuselage_length_m` and `fuselage_diameter_m` become properties (length,
  equivalent diameter); `layout_from_sizing(sizing, wing_station, min_pod: Optional[PodShape] = None,
  propeller_diameter_m=0.0)`. `fuselage_radius_at` stays for round pods and raises `ValueError` on a flat one.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_round_pod_is_todays_pod_exactly():
    pod = PodShape.round_pod(0.162, 0.809)
    assert pod.is_round and pod.equivalent_diameter_m == 0.162
    assert pod.wetted_area_m2 == math.pi * 0.162 * 0.809 * 0.75      # bit-exact: goldens must not move
    assert pod.section_at(0.15 * 0.809).half_width_m == pytest.approx(0.9 * 0.081)

def test_a_flat_section_measures_its_corners():
    s = PodShape.flat(0.116, 0.097, 0.68).section_at(0.34)
    assert s.corner_radius_m == pytest.approx(0.125 * 0.097)
    assert s.half_width_at(0.0) == pytest.approx(0.058)
    assert s.half_width_at(0.0485) == pytest.approx(0.058 - 0.012125)  # the flat top's half-width
    assert s.half_width_at(0.05) == 0.0

def test_holds_box_is_the_old_corner_rule_on_a_round_section():
    s = PodShape.round_pod(0.2, 1.0).section_at(0.5).inset(0.0065)     # radius 93.5 mm
    assert s.holds_box(0.0, 0.0, 0.0560, 0.0748)                       # corner at 93.4 mm
    assert not s.holds_box(0.0, 0.0, 0.0562, 0.0749)                   # corner at 93.6 mm

@pytest.mark.parametrize("bad", [(0.0, 0.1, 0.5), (0.1, -1.0, 0.5), (0.1, 0.1, math.nan)])
def test_a_pod_needs_positive_finite_sizes(bad): ...            # ValueError
def test_an_old_record_reads_as_its_round_pod(): ...            # tests/data/flight_control/legacy_g1, g1, saved_records/master_g3
def test_a_sizing_without_a_pod_record_dumps_unchanged(): ...   # no "pod" / "built_pod" key in the JSON
```

- [ ] **Step 2: Run** `HOST tests/test_pod_shape.py tests/test_pod_record.py` — FAIL (no module).
- [ ] **Step 3: Implement.** Round pods take exact branches (`math.pi * d`, the given diameter), so no float moves.
  `layout.py` re-exports `FUSELAGE_PROFILE = POD_PROFILE`.
- [ ] **Step 4: Run** the new tests and `GOLDENS` — PASS, no golden file touched.
- [ ] **Step 5: Commit** `refactor: one description of the pod's shape, still round`

### Task 2: Sizing, aerodynamics, gear, wiring and flight read the pod's shape

**Files:**
- Modify: `src/tools/sizing/mass_model.py:53-55,96-168,226-229,288-303,359-365`, `aero_model.py:209-243`,
  `mission_solver.py:222-231,252-273,526-537,593-626,637-644`, `propulsion_loop.py:109-125`, `kit_structure.py:44-91`,
  `built_mass.py:22-48`, `epp_mass.py:103-160`; `src/tools/gear.py:48-99`; `src/tools/aero_cad/stability.py:106-116`,
  `payload_fit.py`; `src/tools/electrical/wiring_estimate.py:40-41,73-99,109-118`, `placement.py:85,322-350,427`;
  `src/tools/flight_control/flight_model.py:125-127,272,299,343-344`, `jsbsim_exporter.py:95-103`;
  `src/tools/as_built/closure.py`, `pod_growth.py`, `agreement.py:99-107`; `src/tools/cost/wiring_runs.py:59-62`;
  `scripts/derive_kit_pod_density.py`, `scripts/gust_flutter_margins.py`
- Create: `docs/research/2026-12-22-pod-saddle-sources.md` (section "Corner drag")
- Test: `tests/test_pod_shape.py`, `tests/test_gear.py`, `tests/test_sizing.py`, `tests/test_flight_control.py`

**Interfaces:**
- Consumes: Task 1.
- Produces: `Geometry.pod: PodShape` (its two old fields become properties);
  `BuiltMass(items, pod: PodShape, pod_anchor_m, wiring_set=None)`, the anchor being a width;
  `fuselage_drag_area_m2(pod, reynolds) -> float`; `corner_drag_factor(pod) -> float`; `pod_shell_kg(mtow_kg, pod, kit_built)`;
  `prop_reference_diameter_m(mtow_kg, length_factor, min_width_m) -> float` in `mass_model.py` (today's weight rule);
  `GearInputs.pod`; `FlightModel.pod`.

- [ ] **Step 1: Write the failing tests**

```python
def test_corner_drag_is_one_for_a_round_pod_and_gottens_ratio_for_a_flat_one():
    assert corner_drag_factor(PodShape.round_pod(0.12, 0.68)) == 1.0
    assert corner_drag_factor(PodShape.flat(0.116, 0.097, 0.68)) == pytest.approx(1.04, abs=0.01)

def test_flat_pod_drag_uses_its_own_wetted_area(): ...       # area ratio x corner factor x form-factor ratio, by hand
def test_the_propeller_limit_does_not_follow_the_pod(): ...  # same MTOW, half the pod width: same max_cruise_prop_diameter_m
def test_fuselage_cn_beta_uses_depth_over_width_and_cm_alpha_uses_width(): ...  # H/W = 0.8 scales Cn_beta by 0.8 at equal volume
def test_belly_contacts_sit_at_half_the_height(): ...        # jsbsim z = -height/2
def test_an_old_quadplane_record_keeps_its_rotor_positions():  # Review Focus 1
    ...                                                       # tests/data/flight_control/g2: rotor xyz equal the golden's
```

- [ ] **Step 2: Run** them — FAIL.
- [ ] **Step 3: Implement.** Which dimension each reader takes:
  - Skin friction: `equivalent_diameter_m` for fineness, `wetted_area_m2` for area.
  - Corner factor: the ratio `fuselage_form_factor(fineness, corner / width) / fuselage_form_factor(fineness, 0.5)` from
    aerosandbox 4.2.10. Basis: Götten, Havermann, Braun, Marino, Bil, "Improved Form Factor for Drag Estimation of
    Fuselages with Various Cross Sections", Journal of Aircraft, 2021, DOI 10.2514/1.C036032, read through the library's
    implementation; it is fitted to rounded squares, so a mild width/height ratio is an approximation. Record both limits.
  - Lift-boom offset and wiring lateral run: half the width. Belly, GPS foot and ground clearance: half the height.
  - Cm_alpha: width² × length. Cn_beta: volume × depth/width (the Df/Wf term `stability.py:116` sets to 1 for round).
- [ ] **Step 4: Run** the new tests, `GOLDENS`, `HOST tests/test_sizing.py tests/test_propulsion_loop.py tests/test_wiring.py tests/test_flight_control.py tests/test_payload_pod_growth.py` — PASS, nothing moved.
- [ ] **Step 5: Commit** `refactor: sizing, aero, gear and flight read the pod's shape`

### Task 3: OpenVSP, clearances and packing geometry read the pod's shape

**Files:**
- Modify: `src/tools/aero_cad/openvsp_builder.py:183-198,403-442`, `clearance.py:49-53,84-96`,
  `components.py:53-72,89-100,141-174`, `placed.py:81-135`, `cad_packer.py:87-97,347-379,648`,
  `build.py:58-66,107-149`; `src/tools/fabrication/kit_mass.py:159-166`
- Test: `tests/test_aero_cad.py`, `tests/test_balance_oml_watertight.py`, `tests/test_flat_oml_docker.py`

**Interfaces:**
- Consumes: Tasks 1-2.
- Produces: `fits_section(item, layout) -> bool` (replaces `fits_radially`; the box must sit in the section scaled by
  `RADIAL_FIT_MARGIN` at both ends); `PackingResult.pod: PodShape`; `parasite_cd0(..., pod_factor: float = 1.0)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_flat_box_fits_a_flat_pod_it_would_not_fit_when_round(): ...   # 86 x 83 mm box: flat 116x97 yes, round 106 no
def test_parasite_drag_carries_the_corner_factor_on_the_fuselage_only(): ...
def test_two_separate_oml_solids_load_as_one_shape(tmp_path): ...  # boxes 10 mm apart: volume and area are the sums

# Docker only: pytest.importorskip("openvsp")
@pytest.mark.parametrize("station", [0.20, 0.30, 0.40, 0.55])
def test_a_flat_pod_with_a_raised_wing_trims_to_valid_solids(station, tmp_path):
    ...  # 117x97x680 pod, chord line 11 mm above the top: 1 or 2 solids, each is_valid, summed volume > 0
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** `_add_fuselage` keeps `XS_CIRCLE` for a round pod (the golden
  `vsp_geometry` compares it) and uses `XS_ROUNDED_RECTANGLE` for a flat one. `pod_factor` reuses
  `aero_model.with_surface_drag_factor` on the "Fuselage" component, so the L/D gate compares like with like. Delete the
  duplicate `OmlNotWatertightError` (`cad_packer.py:87-97` defines it twice) and the duplicate cause text
  (`build.py:308-313`). The hybrid tank is a cylinder in a round pod, a box of 0.80 × width and height in a flat one.
- [ ] **Step 4: Run** `HOST tests/test_aero_cad.py tests/test_balance_oml_watertight.py tests/test_payload_placement.py`, `GOLDENS`,
  `DOCKER tests/test_flat_oml_docker.py tests/test_layout_golden.py` — PASS.
- [ ] **Step 5: Commit** `refactor: OpenVSP and the packer read the pod's shape`

### Task 4: Kit parts read the pod's section

**Files:**
- Create: `src/tools/fabrication/formers.py`, `src/tools/fabrication/crutch.py`
- Modify: `src/tools/fabrication/fuselage_parts.py`, `skin.py`, `fittings.py:96-124`, `build_kit.py:402-418,471-477`,
  `wing_parts.py:517-616`, `belly_window.py:81-95`, `foam_parts.py:448-462`, `kit_pod.py:59-106`
- Test: `tests/test_fabrication_fuselage.py`, `tests/test_flat_pod_kit.py`

**Interfaces:**
- Consumes: `PodShape`, `PodSection`.
- Produces: `formers.half_formers(frame) -> list[KitPart]`, `crutch.crutch_part(frame) -> KitPart`,
  `skin.section_face(section: PodSection) -> bd.Face` (a true circle for a round section),
  `skin.pod_solid(pod: PodShape) -> bd.Solid`, `formers.stringer_points(section, side_m) -> tuple[tuple[float, float, float], ...]`
  as (y, z, angle_deg), eight per section.

- [ ] **Step 1: Pure move first.** Move `fuselage_parts.py:568-672` to `formers.py` and `:699-773` to `crutch.py`; `_Frame`
  and the shared helpers go with the formers. Run `HOST tests/test_fabrication_fuselage.py tests/test_fabrication_kit.py` — PASS.
  Commit `refactor: split the fuselage parts module`.
- [ ] **Step 2: Write the failing tests** on `PodShape.flat(0.140, 0.120, 0.80)`

```python
def test_flat_former_outline_is_the_section_less_the_cover(): ...      # bbox 137 x 117 mm; area = section.inset(0.0015).area_m2
def test_flat_pod_stringers_sit_two_per_face_clear_of_the_crutch(): ...  # 8 points: y = +-w/4 top and bottom, z = +-h/4 each side
def test_flat_cover_area_is_the_lateral_area_of_the_pod_solid(): ...   # within 1e-6 m2 of the solid's area
def test_round_parts_are_unchanged(g1_kit): ...                        # vertices equal the stored kit golden
```

- [ ] **Step 3: Implement.** Flat formers, bulkheads, trays, crutch edge and stringers take `section_at(x).inset(...)`.
  A flat pod's solid and cover are ruled lofts between `POD_PROFILE` stations, closed to points at nose and tail.
- [ ] **Step 4: Run** the new tests, `GOLDENS`, `HOST tests/test_fabrication_parts.py tests/test_fabrication_fittings.py tests/test_belly_window.py tests/test_foam_parts.py tests/test_fabrication_pod.py` — PASS.
- [ ] **Step 5: Commit** `refactor: kit parts read the pod's section`

### Task 5: Contents, and the pod they need

**Files:**
- Create: `src/tools/sizing/pod_contents.py`
- Modify: `src/tools/electrical/placement.py:186-286` (delegates its box arithmetic, results unchanged),
  `src/tools/database/packs.py:68-92`, `src/tools/database/seed_data.py:337-353`,
  `src/tools/sizing/matcher_needs.py:42-47`, `src/tools/database/matcher.py:168-178`, `src/schemas/components.py:289`
  (`ComponentNeeds.battery_box_m`), `src/schemas/state.py` (`SizingOutput.battery_box_m`, `exclude_if` None)
- Test: `tests/test_pod_contents.py`

**Interfaces:**
- Consumes: `PodShape`; `Cell` and `Battery` rows; `AvionicsSet`; `COMPONENT_GAP_M` (0.010).
- Produces:
  - `Box = tuple[float, float, float]` (length, width, height)
  - `PodContents(battery_group: Box, bay: Box, payload: Optional[Box], generator: Optional[Box], fuel_m3: float)`
  - `PodMargins(side_m, bottom_m, top_m)`; `KIT_MARGINS` from `DEFAULT_FABRICATION`: side = the larger of
    `formers.TAB_ROOM_M` and `crutch_rail_min_m`, + cover = 12.5 mm (a former's tab beside the opening: 3 inset + 6 tab +
    2 web = 11 mm, more than the 8 mm rail; + 1.5 cover); bottom = cover + `MIN_WEB_M` + stringer = 6.5 mm; top = deck
    sheet 3 + the deeper of the M5 nut 4 and its plate 3 + the bolt's end past the nut 2 = 9.0 mm (6.5 mm from Task 8a on);
    The constants live in the leaf module `src/tools/clearances.py` (M3): `formers` and `tubes` import build123d.
    `SHELL_FIT_FRACTION = 0.90` for designs without a kit (today's `RADIAL_FIT_MARGIN`)
  - `pack_arrangements(cell: Cell, series: int, parallel: int, box: Box) -> tuple[Box, ...]`: only boxes the cells fit
    in a plain grid; `NoPackArrangementError` when there is none
  - `pod_for(contents, kit_built: bool, length_factor: float = 1.0, min_width_m: float = 0.0) -> PodShape`
  - `best_pod(options: Sequence[PodContents], default: Sequence[PodContents], kit_built, length_factor, min_width_m,
    reynolds_per_m, shell_kg_per_m2, drag_kg_per_m2) -> tuple[int, PodShape]`; `default` is the default pack's contents,
    one per bay layout, which set the width cap only; the caller gets the two rates from
    `mass_model.pod_shell_areal_kg_m2` and `mission_profile.drag_area_kg_per_m2`

- [ ] **Step 1: Write the failing tests**

```python
G1 = PodContents((0.1730, 0.0865, 0.0730), (0.172, 0.051, 0.040), None, None, 0.0)

def test_g1_pod_comes_from_its_contents():
    pod = pod_for(G1, kit_built=True)
    assert pod.width_m == pytest.approx(0.0865 + 0.010 + 2 * 0.0125, abs=1e-3)              # 121.5 mm
    assert pod.height_m == pytest.approx(0.0730 + 0.010 + 0.0065 + 0.0090, abs=2e-3)        # 98.5 mm
    assert pod.length_m == pytest.approx((0.173 + 0.172 + 3 * 0.010 + 0.002) / 0.55, abs=1e-3)  # 685.5 mm

def test_the_pod_does_not_depend_on_the_aircrafts_weight(): ...     # no mtow argument reaches pod_for (signature check)
def test_a_wide_internal_payload_widens_only_the_pod(): ...         # Review Focus 3: payload 120 wide, 40 tall: height unchanged
def test_arrangements_keep_every_cell_and_the_packs_volume(): ...   # 3S8P 18650: each box holds >= 24 cells; volume +-1 %
def test_no_arrangement_is_thinner_than_its_cells(): ...            # smallest side >= the cell's smallest dimension
def test_a_flatter_pack_is_chosen_when_it_is_lighter_and_no_wider(): ...
def test_placement_boxes_are_unchanged(designs): ...                # battery_group / avionics_bay equal to the pinned sizes
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
  - Arrangements: every (nx, ny, nz) grid holding S×P cells with less than one spare layer, the cell's long axis along x,
    y or z (pouches stack along their thickness only). Each grid scales uniformly to the volume `pack_envelope` gives, so
    the editable energy density still sets the volume. `PACK_ASPECT` (3 : 1.5 : 1, `seed_data.py:90`) stays the first
    option where its cells fit it; where they do not it only sets the width cap (ruling 2026-12-23). Basis for the
    uniform scaling: stand-in.
  - `best_pod` takes the lightest pod no wider than the default pack's narrowest one (ledger ruling 2026-12-23,
    reversible: the lightest of all is short and wide on the G1s). Weight is the shell plus the battery or fuel the pod's
    drag needs, before resizing (this reverses pre-flight L3); ties go to the shorter pod. The caller holds both rates
    through a mass iteration.
  - A kit pod's length leaves room for the battery ahead of the avionics bay or behind it: behind the last box the fit
    check reads 12 mm (half a gap, a former, two webs), 2 mm more than the gap.
  - Height also grows until the boxes' corners fit the rounded corners (`PodSection.holds_box` on the inset section).
  - The arrangement is a pure function of the pack and the other contents, so `pack_loop` still compares pack names.
- [ ] **Step 4: Run** `HOST tests/test_pod_contents.py tests/test_avionics_placement.py tests/test_propulsion_loop.py`, `GOLDENS` — PASS.
- [ ] **Step 5: Commit** `feat: pod contents, pack arrangements and the pod they need (not used yet)`

### Task 6: The wing's seat — done (16d7e56), its flat-pod height replaced by Task 8a

Built: `wing_seat.py` (`wing_z_root_m`, `wing_joint_y_m`), `SparTubeError.pod_width_m`, one rule for sizing, layout and
kits.
**What stands:** the round branch, `wing_joint_y_m` (the joint is still at the pod's side) and every caller. **What Task 8a
changes:** the flat branch of `wing_z_root_m` puts the tubes inside the pod; `SADDLE_BASE_M` and its basis go.

### Task 6b: Merge the true-size boom, before Task 7b

- [ ] **Step 1:** `git merge fix/openvsp-boom-diameter` (b6201f0; it holds master up to c122790). Conflicts today:
  `cad_packer.py`, `openvsp_builder.py`, `tests/test_balance_oml_watertight.py`. How to settle them (ledger, "Boom merge notes"):
  - This branch's split of `cad_packer.py` wins. `oml_whole.py`'s `check_oml_whole` and `fuse_booms` stay in their own
    file, beside `oml.py`; `check_oml_whole` reads the solid with `load_aircraft_oml(step, layout)`; errors come from
    `packing_errors.py`.
  - `openvsp_builder.py` keeps both sides: this branch's fuselage section and `pod_factor`, that one's tube booms and
    `boom_ids`, with the whole-OML check last.
  - `build.py`'s docstrings: the boom fix's wording. The packer's own refusal is now retried there: that closes the
    ledger's carry about `_retry_off_breaks`.
  - `oml.py:28-30`: the boom probe's limits were for a boom that tapers to a point. Look for the boom up to its end, and
    revise `test_a_boom_that_hardly_leaves_the_pod_is_not_looked_for`.
  - `tests/test_openvsp_booms_docker.py:47` passes pod sizes by position: use `PodShape.round_pod`.
- [ ] **Step 2: Prove it on flat pods.** Empty `BOOM_FAULTS` (`tests/test_flat_oml_docker.py`) if g2_vtail at 0.65 is
  cured. Check the 1 % skin limit on a flat pod.
- [ ] **Step 3: Prove g1_hand.** Add `test_the_hand_launched_g1s_long_boom_trims`: the saved g1_hand on
  `PodShape.flat(0.123, 0.115, 0.770)`, tail arm 4.5 chords, wing root's chord line 41 mm below the pod's top (set with
  `dataclasses.replace`, as `_wing_above_top` does), stations 0.15, 0.30, 0.38. Expected: one valid solid at each.
  Before the merge none has one. If it still fails, STOP and report: every later task needs g1_hand in OpenVSP.
- [ ] **Step 4: Run** `GOLDENS`, the files that branch touched, `SAMPLE` (seed 7), and
  `DOCKER tests/test_openvsp_booms_docker.py tests/test_flat_oml_docker.py tests/test_balance_oml_watertight.py tests/test_layout_golden.py` — PASS.
  The boom branch's own golden changes come with it; nothing else moves.
- [ ] **Step 5: Commit** the merge, `chore: merge the true-size OpenVSP booms`.

### Task 7: Saddle loads and strength checks — closed at e4e446b, retired

Built and reviewed, then dropped by the user's decision. Round 2 of its fixes is not built. Task 7b deletes the layout
and keeps the loads. The record stays in the ledger and in git history.

### Task 7b: The side plates' tabs, checked in every kit

**Files:**
- Create: `src/tools/fabrication/wing_joint_loads.py`, `src/tools/fabrication/side_plate_tabs.py`
- Delete: `src/tools/fabrication/saddle_checks.py`, `tests/test_saddle_checks.py`, `tests/test_saddle_layout.py`
- Modify: `src/tools/fabrication/load_case_basis.py:25,99,215-312,359-387`, `bolt_stock.py:73-96`,
  `build_kit.py:684-741` (one call and its note), `tests/test_load_case_basis.py:27-33`,
  `docs/research/2026-12-22-pod-saddle-sources.md:42-150`
- Test: `tests/test_wing_joint_loads.py`, `tests/test_side_plate_tabs.py`

**Interfaces:**
- Consumes: `plate_loads`, `root_torque_nm` (`tubes.py:493,719`), `wing_shares` (`yaw_inertia.py:102`), `Mount`
  (`formers.py:72`), `mount_stations` (`fuselage_parts.py:101`), `PodSection.half_height_at`.
- Produces, in `wing_joint_loads.py`:
  - `JointCase(name, lift_n, torque_nm, roll_nm, fore_aft_n=0.0, side_n=0.0, yaw_nm=0.0)`, frozen: both wings' load on
    the spar's axis at the centreline. `joint_cases(sizing, layout, spar, settings) -> tuple[JointCase, ...]`
- Produces, in `side_plate_tabs.py`:
  - `TabGeometry(tab_sheets, former_sheets, tab_height_m, wood_over_m, posts_m, gap_m, socket_m, plate_span_m)`, frozen.
    `wood_over_m`: the former's wood straight above the tab's two upper corners, added. `posts_m`: the wood either side
    of the tab at its own height, added, less any opening. `gap_m`: between the two tabbed formers. `socket_m`: from the
    fore one to the spar's axis
  - `fore_tab_load_n(case, geometry) -> float`, `pin_tab_load_n(case, geometry) -> float`
  - `TabCheck(name, ratio, case, load_n)`; `tab_checks(geometry, cases, settings) -> tuple[TabCheck, ...]`
  - `choose_tabs(geometry_of: Callable[[int, int], TabGeometry], cases, settings) -> TabGeometry`, else
    `TabRefusal(KitUnavailable, cause="side_plate_tabs")` naming check, case, load and ratio
  - `round_geometry(layout, spar, settings, tab_sheets, former_sheets) -> TabGeometry` (from `Mount`),
    `tab_note(geometry, cases, settings) -> str`, `NOT_CHECKED: tuple[str, ...]`

- [ ] **Step 1: Remove the saddle.** Move `SaddleCase`, `saddle_cases`, `_hover_cases`, `_lateral_gust`,
  `_belly_deceleration_ms2`, `WINGTIP_BASIS` and `PEAK_SHEAR` (`saddle_checks.py:87,97,107,125,239-311`) to
  `wing_joint_loads.py` under the names above, and their tests (`test_saddle_checks.py:362-505`) to
  `test_wing_joint_loads.py`. Delete the rest. In `load_case_basis.py` keep `UNSYMMETRICAL_WING_LOAD_FRACTION`,
  `GROUND_FRICTION_COEFFICIENT` and `LANDING_WING_LIFT_FRACTION`, reworded for the side plates; delete the two
  `PLY_BENDING_*_ALONG_GRAIN`, `PLY_COMPRESSION_ALLOW_PA`, `PLY_FACE_CRUSH_ALLOW_PA`, `PLY_ROLLING_SHEAR_ALLOW_PA` and
  `LARGE_WASHERS`, which nothing else uses. The sources note keeps its loads; its strengths, stand-ins and shear-tab
  sections go under one heading, "Not used: the bolted saddle, dropped 2026-12-23". The moments change with the move:
  they are about the spar's axis, so the lift's offset and the height above the deck drop out, and `torque_nm` is both
  wings' root torque only (hover: the rotors' own moment about the axis).
- [ ] **Step 2: Write the failing tests**

```python
G = TabGeometry(tab_sheets=2, former_sheets=1, tab_height_m=0.012, wood_over_m=0.024, posts_m=0.020,
                gap_m=0.100, socket_m=0.020, plate_span_m=0.100)
CASE = JointCase("unsymmetrical lift", lift_n=200.0, torque_nm=2.0, roll_nm=10.0)

def test_the_fore_tab_takes_its_lever_share():
    # one side: 200/2 + 10/0.100 = 200 N; fore 200 x 80/100 + (2/2)/0.100 = 170 N; pin 200 x 20/100 + 10 = 50 N
    assert fore_tab_load_n(CASE, G) == pytest.approx(170.0)
    assert pin_tab_load_n(CASE, G) == pytest.approx(50.0)

def test_the_fore_tabs_checks_by_hand():
    r = {c.name: c.ratio for c in tab_checks(G, (CASE,), DEFAULT_FABRICATION)}
    assert r["fore tab bearing"] == pytest.approx(170 / 18 / 10.0, rel=1e-3)                    # 6 x 3 mm2; 15 MPa / 1.5
    assert r["fore tab shear"] == pytest.approx(1.5 * 170 / 72 / (7 / 1.5), rel=1e-3)           # 12 x 6 mm2
    assert r["former over the tab"] == pytest.approx(1.5 * 170 / 72 / (7 / 1.5), rel=1e-3)      # 24 x 3 mm2
    assert r["former beside the tab"] == pytest.approx(170 / 60 / (23.44 / 1.5), rel=1e-3)      # 20 x 3 mm2

def test_the_cure_is_the_first_that_passes(): ...   # order (tab, former sheets): (1,1), (2,1), (2,2), (2,3); then TabRefusal
def test_the_saddles_load_cases_are_unchanged_but_for_their_axis(g1): ...   # lift, roll, side, yaw equal the old figures
@pytest.mark.parametrize("case, today, cure", [("g1", 1.70, (2, 2)), ("g1_vtail", 1.98, (2, 2)), ("g1_epp_hand", 2.87, (2, 2))])
def test_todays_round_kits_are_over_the_limit(case, today, cure): ...
    # ratio of the fore tab's bearing within 0.03; g1 and g1_vtail need the second former sheet for the wood over the tab
def test_the_round_hand_launched_g1_has_no_cure_from_stock(): ...     # tab shear 1.04 with two sheets: the note says so
def test_a_round_kits_parts_and_mass_do_not_change(g1_kit): ...       # parts, tubes and mass equal; one more note
```

- [ ] **Step 3: Run** — FAIL. **Step 4: Implement.** With V one side's load `|lift|/2 + |roll|/span`, t a sheet, n and m
  the tab's and the former's sheets, h the tab's height:

  | Check | Stress | Allowable, over `safety_factor` |
  |---|---|---|
  | fore tab bearing | F / (n t x m t) | `ply_bearing_allow_pa` |
  | fore tab shear | 1.5 F / (h x n t) | `ply_shear_allow_pa` |
  | former over the tab | 1.5 F / (`wood_over_m` x m t) | `ply_shear_allow_pa` |
  | former beside the tab | F / (`posts_m` x m t) | `PLY_TENSILE_ALLOW_PA` |
  | second tab sheet's glue | F (n - 1) / n / its lap on the plate | `epoxy_lap_shear_pa` |
  | plate across the sleeve's hole | F x `socket_m` / (lever between the wood above and below the hole x the smaller of the two) | `PLY_TENSILE_ALLOW_PA` |
  | pin tab, the first four | as above, one sheet each | the same |

  `NOT_CHECKED`: the formers' glue to the pod's shell and to the crutch; bending of a former's strip beside an opening;
  the pod's shell round a hatch; fatigue; 14 CFR 23.349(b); a nose-first crash. The note on a round kit reads, for
  example: "Side plates WM-L and WM-R: their fore tabs carry 154 N in unsymmetrical lift, 1.7 times what 3 mm of plywood
  bears. Before flying, glue a second 3 mm sheet to each fore tab, widen its slot to 6 mm, and double former F-02U".
  With no cure: "Do not fly this kit".
- [ ] **Step 5: Run** the new tests, `GOLDENS`, `HOST tests/test_load_case_basis.py tests/test_fabrication_kit.py tests/test_fabrication_fuselage.py tests/test_fabrication_retention.py tests/test_pin_holes.py`,
  `SAMPLE` — PASS. `grep -rni saddle src` finds only `boom_parts.py` and `wing_parts.py` (other saddles), the sources note's name in
  `aero_model.py`, and the lines Task 8a rewrites.
- [ ] **Step 6: Commit** twice: `refactor: the wing joint's load cases outlive the saddle`, then `feat: check the side
  plates' tabs, and say so on the build sheet`.

### Task 8a: The tubes' height inside a flat pod, and the least width

**Files:**
- Modify: `src/tools/sizing/wing_seat.py` (all of it), `src/tools/aero_cad/layout.py:209-227`,
  `src/tools/sizing/pod_contents.py:100-119`, `src/schemas/pod.py`, `src/schemas/state.py` (`SizingOutput.wing_joint`,
  `exclude_if` None), `src/tools/sizing/built_mass.py:26-48`, `src/tools/fabrication/spar_choice.py:128-141` (docstring)
- Create: `src/tools/fabrication/wing_joint.py`
- Test: `tests/test_wing_seat.py`, `tests/test_wing_joint.py`, `tests/test_pod_contents.py:45-57,94-98,130-134`,
  `tests/test_flat_oml_docker.py`, `tests/test_epp_stiffness.py:274`

**Interfaces:**
- Consumes: `kit_spar_plan`, `size_overwrap(fit=False)`, `socket_boss_depth_m`.
- Produces, in `wing_seat.py` (no CAD kernel):
  - `WingJoint(socket_od_m, wrap_length_m, boss_m, wood_over_m)`, frozen, saved as `WingJointRecord` in `schemas/pod.py`.
    `wood_over_m` (added 2026-12-23): the wood over the sleeve's hole, plate and boss together, at which Task 7b's check
    is at its limit (`side_plate_tabs.least_wood_over_sleeve_m`). The boss must be cut up to the web under the cover
    (Task 8b)
  - `tube_depth_m(pod, socket_od_m, dihedral_deg, wood_over_m=MIN_WEB_M, boss_m=0.0) -> float`, ruling 2, and lower
    where the wood over the sleeve asks for it (g1_hand: 34.0 mm instead of 31.8); `HOLE_ALLOWANCE_M = 0.0005` (basis: the 0.2 mm
    fit clearance and the tube's lean through 3 mm of plywood)
  - `wing_z_root_m(pod, socket_od_m, camber_z_m, dihedral_deg, wood_over_m=..., boss_m=...) -> float`; a round pod
    ignores all but the pod
  - `least_pod_width_m(joint) -> float`, ruling 10
- Produces, in `wing_joint.py`: `settled_joint(sizing, layout, settings) -> WingJoint`
- Produces: `SizingOutput.wing_joint: Optional[WingJointRecord]`, `BuiltMass.wing_joint: Optional[WingJoint] = None`

- [ ] **Step 1: Write the failing tests**

```python
def test_a_flat_pod_carries_the_tubes_inside_under_its_corner():
    pod = PodShape.flat(0.112, 0.103, 0.687)      # corner radius 12.875 mm
    # 1.5 + 2 + (12.875 - 3.5) + 2 + (14 + 0.5) / 2 + tan 3 deg x 56 = 25.06 mm below the top
    assert tube_depth_m(pod, 0.014, 3.0) == pytest.approx(0.02506, abs=1e-5)
    assert wing_z_root_m(pod, 0.014, 0.005, 3.0) == pytest.approx(0.0515 - 0.02506 - 0.005, abs=1e-5)

@pytest.mark.parametrize("wrap_mm, width_mm", [(92.2, 111.2), (91.3, 110.3), (90.7, 109.7), (103.8, 122.8)])
def test_the_least_width_is_the_wrap_and_nineteen_millimetres(wrap_mm, width_mm): ...    # boss 3 mm

def test_a_round_pod_keeps_todays_wing_height(): ...             # the two exact-equality tests stay, call shape only
def test_the_margins_are_the_parts_own(): ...                    # KIT_MARGINS.top_m == bottom_m == 0.0065
def test_the_joint_settles_and_only_ever_grows(designs): ...     # largest sleeve seen; at most 3 rounds; g1: 14 mm, g1_hand: 24 mm
def test_a_design_without_a_kit_takes_its_height_from_the_root(): ...   # g3: wing_joint None: root thickness + 4 mm step
def test_a_fatter_sleeve_lowers_the_tubes_or_is_refused_by_the_crutch(): ...   # Review Focus 5: custom stock, 8 mm step
# Docker: replaces test_a_flat_pod_with_a_raised_wing_trims... and test_a_references_wing_stands_on_its_flat_pod
def test_a_references_wing_passes_through_its_flat_pod(case, station): ...
    # g1, g1_epp_hand, g2_vtail at front, middle, back, and g1_hand at 0.30, 0.38: ONE valid solid, no body missing
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
  - `settled_joint`: the joint of `kit_spar_plan(..., strict_pin=False)`, whose strength does not depend on the wing's
    height; seat the layout on it; take the joint of the spar the kit then chooses; keep the larger sleeve and wrap;
    repeat until nothing grows.
  - `layout._wing_z_root_m` reads `sizing.wing_joint`; without one the sleeve is `root thickness +
    SOCKET_OD_STEP_MAX_M`, as Task 6 had it.
  - `kit_margins`: `top_m = bottom_m`; the docstring's saddle sentence goes. The four G1 pods get 2.5 mm lower: 103.2,
    107.3, 102.1 and 114.5 mm.
  - Six comments that name the saddle are reworded: `wing_seat.py`, `pod_contents.py:106`, `spar_choice.py:133`,
    `aero_model.py:51` (the note's file name stays), `test_epp_stiffness.py:274`, `test_flat_pod_kit.py:72`.
- [ ] **Step 4: Run** the changed test files, `GOLDENS`, `HOST tests/test_epp_sizing.py tests/test_min_pod_width.py tests/test_pod_contents_fit.py`,
  `SAMPLE`, `DOCKER tests/test_flat_oml_docker.py` — PASS.
- [ ] **Step 5: Commit** `feat: the wing's tubes stand inside a flat pod, and set its least width`

### Task 8b: The kit on a flat pod

**Files:**
- Create: `tests/pod_fixtures.py`
- Modify: `src/tools/fabrication/fuselage_parts.py:101-131,293-314,361-429,438-466`, `formers.py:72-86,266-287`,
  `wing_box_bosses.py`, `pin_station.py:227-243`, `build_kit.py:684-741`, `kit.py` (`Kit.tabs: Optional[TabGeometry]`),
  `as_built/ledger.py`, `kit_labels.py`
- Test: `tests/test_flat_wing_box.py`

**Interfaces:**
- Consumes: Tasks 4, 7b, 8a.
- Produces: parts `WM-LT`, `WM-RT` (the fore tab's second sheet, one piece with the socket boss `WM-LD`/`WM-RD` when
  there is one), `F-nnU2`, `F-nnU3` (the fore former's extra sheets); `WingBoxOffSection(StationRefusal,
  cause="wing_box_off_section")` with `aft_m`, `section_end_m`, `with_message` and `__reduce__`, as `OverwrapGap` has,
  so `tubes.all_refused` keeps its numbers.
- Produces for tests: `flat_design(sizing, bom, pod=None) -> SizingOutput` (the contents' flat pod and its settled
  joint) and `flat_layout(sizing, bom, station) -> AircraftLayout`.

> **As built (2026-12-23), where it differs from the lines below:**
> - Every flat box has `WM-LT` / `WM-RT`, one piece with the sleeve's boss, and glued strips (cleats) `WM-LCn` / `WM-RCn` where
>   a plate meets a former. New modules: `flat_box.py` (shapes, `WingBox`, `WingBoxOffSection`), `flat_box_geometry.py`,
>   `flat_box_checks.py`, `flat_wing_box.py` (`choose_box`, `with_box_report`), `joint_assembly.py`.
> - The pod's two upper side stringers stop at the wing box: the tubes and plates stand where they ran. A crutch in two
>   pieces is doubled from below.
> - The wood round the sleeve is checked up and down apart, on the plane with the greater load. The tubes sit 0.1, 0.8, 3.9 and
>   8.6 mm lower than the plate's web alone asks (g1, g1_vtail, g1_epp_hand, g1_hand).
> - **For Tasks 9 and 13:** g1_hand's pod must be about 115.6 mm high, not 114.5 ("reach down to the crutch: the pod ... would
>   have to be at least ... higher"), and g1_epp_hand's 102.3, not 102.1, for the avionics under the box. Closed g1's rib WR-04
>   has no room for its wiring hole on a pod under about 114 mm wide. Callers of `wing_box_floor_m` on a flat pod must
>   pass `choose_box(...).box`.
> - With the battery behind the tubes the wing bolts go in and out only with the battery out of the pod.
> - The pin moves forward when the box would reach the taper, so g1_hand still builds at station 0.42 on 687 mm.

- [ ] **Step 1: Write the failing tests** on the saved g1 (111.3 x 103.2 x 687, station 0.36), g1_vtail (116.1 x 107.3 x
  780, 0.43) and g1_hand (122.8 x 114.5 x 780, 0.38). The boom is still a quarter of the pod: if `BM-1` refuses one, use
  an explicit pod that builds and leave the contents' pod to Tasks 9 and 12 (pre-flight M4).

```python
@pytest.mark.parametrize("case", ["g1", "g1_vtail", "g1_hand"])
def test_a_flat_kit_builds_with_its_wing_box(case): ...
    # real parts, no patches: WM-L/R and bosses, pin and bolt holes with their edges, wrap between the plates, kit not refused
def test_the_least_width_is_the_narrowest_that_builds(case): ...       # least_pod_width_m builds; 0.5 mm less raises OverwrapGap
def test_the_cure_is_drawn(): ...          # g1: one fore sheet, WM-RT; g1_hand: F-nnU2, F-nnU3, slots 6 mm wide in all three
def test_the_check_reads_the_formers_as_cut(): ...
    # wood_over_m and posts_m from the part's outline after its openings: a battery across a former narrows posts_m
def test_every_ratio_is_at_most_one(case): ...
def test_flat_wing_box_parts_do_not_overlap(case): ...                 # pairwise common volume <= 1e-10 m3 outside slots
def test_a_wing_box_off_the_full_section_says_by_how_much(): ...       # g1_hand, 687 mm, station 0.42: WingBoxOffSection, both lengths
def test_new_parts_are_booked_as_fuselage_mass(): ...
def test_round_kits_are_unchanged(): ...                               # GOLDENS' kit.json, and g1_vtail's parts by label and area
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
  - The round wing box's code runs on the flat pod: `_mount`, `_plate_holes`, `_mount_plate`, the bosses,
    `wing_box_floor_m`. Flat pods add: both tabbed formers stand on the constant section, else `WingBoxOffSection`; the
    fore tab starts `MIN_WEB_M`, not 4 mm, above the plate's lower edge (g1_hand's tab shear is 1.02 without that, 0.93
    with it); `choose_tabs` picks the sheets.
  - Extra sheets go on the fore former's front face, so nothing moves towards the sleeve; `former_stations`' distance to
    the firewall counts them. The slot is as wide as the tab in every sheet.
  - The pin tab, the pin former and the former behind the sleeve stay as they are.
  - Build-sheet notes: which sheets to laminate; `side_plate_tabs.NOT_CHECKED`; "the makers of comparable aircraft use
    two tubes; this wing has one tube and a pin, and the pod's side of it is unproven. Load the wings with sandbags to
    the limit load given here before the first flight" (both wings' `plate_loads(...).shear_n`, in kilograms).
- [ ] **Step 4: Run** the new tests, `HOST tests/test_fabrication_kit.py tests/test_fabrication_fuselage.py tests/test_pin_station.py tests/test_kit_quantities.py tests/test_as_built_ledger.py tests/test_overwrap_gap.py`,
  `GOLDENS`, `SAMPLE` — PASS.
- [ ] **Step 5: Commit** `feat: the wing box of a flat-sided kit pod, with tabs that carry the wing`

### Task 8c: Hatches in the pod's top, and what a hard landing breaks

**Files:**
- Create: `src/tools/fabrication/hatch.py`
- Modify: `src/tools/fabrication/belly_window.py:98-150` (its cover and stringer cuts take a side), `build_kit.py:684-741`,
  `as_built/ledger.py`, `kit_export.py:78-105,400-412`, `kit_labels.py`, `src/tools/electrical/placement.py:223-242`
- Test: `tests/test_hatch.py`

**Interfaces:**
- Consumes: `cut_openings`' rule that a notched former becomes two pieces, each with its own crutch tab
  (`formers.py:283-296`).
- Produces: `Hatch(label, x0_m, x1_m, half_width_m, over)`; `hatches(layout, spar, components, settings) -> tuple[Hatch,
  ...]`; `hatch_columns(hatches, components, layout) -> tuple[PlacedComponent, ...]`; `hatch_parts(...) ->
  list[KitPart]`: lids `HL-1`, `HL-2` (1.5 mm ply, family `rib`; the ledger maps `HL-` and `HN-` to the fuselage) and
  nut strips `HN-1a/b`, `HN-2a/b`; `Kit.hatches`.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_battery_lifts_straight_out(case): ...
    # the battery's box swept up through the hatch meets no part, stringer or cover; the opening is its box + 2 mm a side
def test_the_opening_stays_on_the_flat_top(): ...         # half width <= width / 2 - corner radius, else refused with both widths
def test_the_fore_former_is_never_cut(): ...              # a battery across it is refused: "the battery stands across F-02"
def test_a_cut_former_keeps_a_crutch_tab_on_each_piece(): ...
def test_the_wing_bolts_get_their_own_hatch_only_when_the_batterys_misses_them(): ...   # g1 battery aft: one; g1_hand: two
def test_the_cover_and_the_top_stringers_lose_what_the_hatch_takes(): ...
def test_the_gps_mast_keeps_off_the_hatches(): ...
def test_a_kit_without_a_battery_has_no_battery_hatch(): ...
def test_the_build_sheet_says_how_the_lid_is_held_and_what_a_hard_landing_breaks(): ...
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement**, as `belly_window` does it upside down: a zero-mass column from the battery's top to above
  the pod's top makes the formers, cover and stringers give way. `HATCH_CLEARANCE_M = 0.002`, `HATCH_LAP_M = 0.010`
  (stand-ins). The lid lies on the cover, laps it by 10 mm fore and aft and out to where the corners start, and is held
  by four M3 nylon bolts into nuts in two strips glued under the cover. The bolt hatch spans from the former behind the
  sleeve to the pin former. Flat kits only. About 20 g for the battery's lid, 10 g for the other (E).
  - Build sheet: "Reach the wing bolts with an L-shaped key through HL-n." "The lids' bolts, and the pod's stiffness
    with its top open, are not checked." "After a hard landing take off both lids and the wings. The nylon wing bolts
    may have snapped: replace them. Look for cracks in WM-L and WM-R round the sleeve and the pin, in the fore former's
    tab slots, at the wrap's ends and in the formers' glue to the cover. Nothing in this joint is made to break first."
    "Wet the 1.5 mm balsa cover to bend it round the pod's corners (12 to 14 mm radius, 6 mm near the ends), or build
    them from strips."
- [ ] **Step 4: Run** the new tests, `HOST tests/test_belly_window.py tests/test_fabrication_kit.py tests/test_avionics_placement.py tests/test_as_built_ledger.py`, `GOLDENS`, `SAMPLE` — PASS.
- [ ] **Step 5: Commit** `feat: hatches over the battery and the wing bolts of a flat kit`

**As built (2026-12-23), where it differs:**
- The lids are `LID-1`, `LID-2`, not `HL-`: `HL-01` is the left tail half's root rib, and the ledger would book it to the
  fuselage.
- `Hatch` also has `strips_m`, `lid_half_width_m` and `lid_m`. `hatch_columns(layout, spar, components, settings)`: the
  columns are needed before the wing box, and so the hatches' parts, are chosen.
- A strip that finds a former at the opening's end goes behind it (g1_hand, g1_epp_hand: the lid reaches over the fore
  former). The wing bolts' hatch cuts the pin former only where the bay is shorter than a hand (`joint_access.HAND_M`).
- `placement.gps_parts(..., lids)` and `external_avionics(..., lids)` take the lids; Task 11 passes them.
- New: `joint_access.py` and `joint_scene.py` (the battery's way out, a hand and a key to the wing bolts),
  `wing_load_test.py` (the sandbags), `cover_doublers.py` and `cover_joint.py` (plywood beside the two tabbed formers,
  and the checks on the balsa cover there), `wood_basis.py`; `tests/test_joint_access.py`, `test_cover_doublers.py`.
- The wing box needs 6 mm more of the full section at each end, for those doublers (`WingBoxOffSection`).
- Fix round 1: where the cover's worst spot is over its limit (g1_hand) a 30 mm sheet `CD-R4` goes ahead of the fore
  former, if it fits on the full section (`Mount.has_cover_sheet`); g1_hand's front station is then 0.20, not 0.16. The
  sandbag test lists every state a bag at a time and picks its stand from the kit's whole formers (`wing_load_test`).

### Task 9: The kit pod search in width and height

> **As built (2026-12-24), where it differs from the text below:**
> - `kit_pod` runs four checks, the cheap ones first: the sliders' openings, the joint and the width its wrap needs, the
>   avionics under the wing box, the whole kit. While one refusal is being cured only its own check is asked again, in
>   steps of 2, 4, 8, 16, 32 % and back by halves. All four designs need one whole kit.
> - `least_pod_width_m` gives the wrap 1 mm to spare (`WRAP_SPARE_M`), so g1 is 112.2 mm wide, not 111.3.
> - g1's rib WR-04 needed a hole for the servo's lead because the servo itself stood on that rib. On a flat pod the servo
>   now sits beside the rib (`wing_parts.clear_servo_y`). The rib and the pod stay as they are.
> - A camera in the nose leaves no 8 mm rail beside it in a pod under about 124 mm. A flat pod's crutch then starts behind
>   the camera (`crutch_rails.plan_rails`, `may_start_behind`), as it already does ahead of that point.
> - A kit that comes out "not ready" counts as refused on a flat pod. A refusal that asks for length ends the search.
> - New modules: `refusals.py` (`KitUnavailable`, `PodSide`; `tubes.py` was over 800 lines) and `slider_fit.py`
>   (`seat_low`, `fits_kit` and the rest, moved so that the gate can use them).
> - The avionics' room under the box is looked at in one station. The tubes' height comes from the joint alone, and the
>   floor was the same to 0.03 mm at every station that builds.
> - `KitPod` has a third field, `refusal`: why no kit can be built on the pod found. The closure returns its text and books
>   no kit, also for a kit that is not ready.
> - **For Task 11:** a flat kit whose nose does not hold its motor is not ready (`motor_mount.py`). That is g1 and g1_hand:
>   a firewall of 8 to 9 mm for a 32 mm motor plate, and 100 mm from there to the crutch. The pushers' boom mounts stand
>   24 to 75 mm behind the crutch and join it through the cover alone; the build sheet lists that as not checked.
> - For Task 13b: on its 687 mm pod g1_hand misses 0.1 mm of height at station 0.38. At 780 mm it builds there.

**Files:**
- Modify: `src/tools/fabrication/kit_pod.py:122-198,223-291`, `kit_gate.py:80-133`,
  `src/tools/as_built/pod_growth.py:37-117`, `src/tools/aero_cad/payload_fit.py`,
  `src/tools/as_built/closure.py:202-217` (call shape), `scripts/gust_flutter_margins.py:37,115`
- Test: `tests/test_kit_pod_flat.py`

**Interfaces:**
- Consumes: Tasks 5, 8a, 8b.
- Produces: `KitPod(pod: PodShape, joint: Optional[WingJoint])`; `kit_pod(sizing, bom, settings=DEFAULT_FABRICATION,
  anchor_m=None, *, fit_overwrap=True) -> KitPod` (replaces `kit_fuselage_diameter_m`); `pod_fits_kit(sizing, bom, pod,
  settings) -> bool`; `kit_refusal(sizing, bom, pod, settings, *, fit_overwrap=True)`; `KitUnavailable.grows:
  Literal["width", "height", "length"]`, default `"width"`; `overwrap_free_pod(...) -> PodShape`; `PodSize = PodShape`
  in `payload_fit.py`.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_search_keeps_the_contents_pod_when_the_kit_builds(): ...           # g1: 111.3 x 103.2, joint 14 mm sleeve
def test_the_wraps_least_width_is_taken_in_one_step(): ...                      # g1_hand: 121.9 -> 122.8, no 2 % ladder
def test_sizing_given_the_joint_finds_the_same_pod_as_the_kit(): ...            # best_pod(min_width_m=least_pod_width_m(joint)).width
def test_a_shallow_tail_cone_refusal_makes_the_pod_taller(): ...                # "BM-1: the tail cone is too thin"
def test_the_avionics_pass_under_the_tubes_at_every_station_that_builds(): ...  # STRUCTURE_CLEARANCE_M; EPP has 8.8 mm, needs 5
def test_the_battery_needs_a_place_beside_the_tubes_not_under_them(): ...       # no growth in height for it
def test_a_wing_box_off_the_section_never_widens_the_pod(): ...                 # grows == "length": returned, not searched here
def test_growth_stops_at_the_cap_with_the_kits_own_reason(): ...                # MAX_POD_GROWTH, each axis
def test_the_closures_kit_books_the_hatches(): ...                              # its ledger has LID-1 before any battery is placed
def test_a_round_sizing_still_searches_a_round_pod(kit_designs): ...            # same diameter as today to 1e-9
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** The flat search starts at the contents' pod, settles the joint, and
  widens at once to `least_pod_width_m`. After that one variable at a time: step or bisect the axis the refusal names,
  recompute the other from the contents, keep `POD_GROWTH_STEP`, `MAX_POD_GROWTH` and the 0.5 mm tolerance. The pack
  arrangement and bay lanes are held (ruling, 2026-12-23). The floor rule for the battery is round-only; on a flat pod
  it applies to the bay. Station 0.30, where the gate builds the kit, is inside all four designs' ranges. The gate gets
  a stand-in battery at the first place beside the tubes that holds it, so that the closure books the hatch's mass and
  the CAD does not find it as a surprise. The kit cache is keyed by the four pod numbers. Refusals that mean "too
  shallow" (boom mounts, crutch reach, firewall) get `grows="height"`. `kit_gate.py:85` and `kit_pod.py:144,163` stop
  hard-coding `round_pod`.
- [ ] **Step 4: Run** the new tests, `GOLDENS`, `HOST tests/test_kit_gate.py tests/test_pod_search_mt11.py tests/test_overwrap_pod_growth.py tests/test_payload_pod_closure.py`, `SAMPLE` — PASS.
- [ ] **Step 5: Commit** `feat: the kit pod search grows width or height, whichever the kit needs`

### Task 10: Belly pad and nose block for a flat pod

> **As built (2026-12-24, after fix round 1)**
> - The pod is Task 9's, 110.7 x 102.1 x 643 mm. **The pad is not a slab but two short foam runners**, 60 x 15 x 40 mm, at the
>   back end of the full section (`structures/flat_landing.py`), and a 10 mm strip ahead of them that only keeps the ground
>   off. Their area sets the peak: 23 g at the foam's upper crush stress, level to 7 degrees nose-up. A slab stopped in 8 to
>   9 mm at 49 to 60 g, and with 180 g when it landed level.
> - **Plywood behind them** (`belly_backing.py`): a panel of two 3 mm sheets, bent across the pod under the trays, corner
>   blocks, and a 3 mm board on each side of the pod. `landing_checks.py` follows the load to the pod's sides and bends the pod
>   along its length. A kit where this fails or has no room is not ready.
> - Everything behind the pod counts for the belly clearance, from the parts as cut (`foam_checks.hanging_behind`). The
>   motor's plate hangs 4 mm lower than the boom. Longest arms with the 40 mm pad, in chords, at 0.30 / 0.34 / 0.38 / 0.41 /
>   0.44: 2.11 / 2.01 / 1.91 / 1.83 / 1.75; with the boom raised by 12 mm 2.67 / 2.56 / 2.46 / 2.38 / 2.30.
> - **For Task 11a:** the battery's tray and strap, the avionics' and the camera's mount take the full peak, and nothing
>   checks them; a sideways skid can fold the runners. **For Task 11b:** the boom's root and mounts: about 200 to 250 N and 43
>   to 57 N m where the boom leaves the pod. The flat foam kit is not ready until then (`landing_checks._boom_fault`).
> - The wing's joint takes half the peak on a flat pod (`wing_joint_loads.WING_RESPONSE`, our own estimate).
> - A refusal for a strike (`foam_checks.BellyTailStrike`) names no side, so the search keeps the slim pod.
> - `PodShape.breaks` and `.stations` own the profile's break stations. `pad_crushed_volume_m3` stays as it was, for round
>   pods only: its `section` argument was dropped again.

**Files:**
- Modify: `src/tools/structures/foam_impact.py:81-135`, `src/tools/aero_cad/belly_landing.py:129-186`,
  `src/tools/fabrication/foam_parts.py:436-442,498-505,581-640`, `foam_checks.py:366-419`, `foam_export.py:50-56`,
  `src/tools/sizing/epp_mass.py:103-128`
- Test: `tests/test_flat_foam_blocks.py`

**Interfaces:**
- Consumes: `PodShape`, Task 4's solids.
- Produces: `nose_frontal_area_m2(pod, pad_thickness_m, is_pusher)`;
  `pad_crushed_volume_m3(pad, width_m, stroke_m, attitude_deg=..., holes=(), section: Optional[PodSection] = None)`
  (None: today's round pad); `pad_width_m(pod) -> float`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_flat_pad_touches_over_its_whole_width_at_once():
    ...  # 58 mm wide pad, level attitude, 10 mm stroke, 0.30 m long: 0.30 * 0.058 * 0.010 m3
def test_a_round_pad_is_unchanged(): ...                           # the pinned volume of tests/test_foam_checks.py
def test_the_pusher_nose_block_is_the_pods_rounded_rectangle(): ...  # area = section area grown by the pad
def test_sizing_and_the_kit_book_the_same_blocks_on_a_flat_pod(): ... # block_note returns ()
def test_the_flat_epp_kit_builds_its_blocks(): ...                 # FB-NOSE, FB-BELLY each one solid, clear of the pod
    # the first flat EPP kit: 110.1 x 102.1 x 643 mm, station 0.41, its wing box, tabs (6 mm, two former sheets) and hatches too
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** The pad is a slab under the flat belly, `BLOCK_WIDTH_FRACTION` of the
  width, never wider than the flat between the corners. Stroke, crush and step rules do not change. The profile's break
  stations get one owner: `foam_parts.py:442` and `skin.py:63` hold them twice (ledger). Option B changes nothing else here.
- [ ] **Step 4: Run** the new tests, `HOST tests/test_foam_checks.py tests/test_foam_parts.py tests/test_epp_sizing.py`, `GOLDENS`, `SAMPLE` — PASS.
- [ ] **Step 5: Commit** `feat: belly pad and nose block for a flat-sided pod`

### Task 11: Packing a flat pod round the tubes

**Files:**
- Modify: `src/tools/aero_cad/cad_packer.py:140-222,325-362`, `placed.py:81-87`, `components.py:117-138`,
  `src/tools/fabrication/kit_structure.py:20-60`, `src/tools/electrical/placement.py:223-275`,
  `src/tools/fabrication/kit_pod.py:71-84` (`seat_low`)
- Create: `src/tools/aero_cad/sliders.py` (first commit, a pure move of `cad_packer.py:123-222,324-362`: that file has
  37 lines left)
- Test: `tests/test_flat_packing.py`

**Interfaces:**
- Consumes: Tasks 3, 5, 8b, 8c, 9.
- Produces: `chin_payload(bom, layout, hand_launched: bool = False) -> PlacedComponent`; sliders built from
  `SizingOutput.battery_box_m`; `Keepout(x0_m, x1_m, what)` and `battery_keepouts(kit, layout) -> tuple[Keepout, ...]`:
  bands the battery may not enter in x, whatever its height, for a flat pod.

- [ ] **Step 1: Move** the slider solver, run `HOST tests/test_payload_balance.py tests/test_aero_cad.py tests/test_aero_cad_kit.py`, commit
  `refactor: the slider solver leaves the packer`.
- [ ] **Step 2: Write the failing tests** (synthetic aero and OML from `tests/cad_helpers.py`)

```python
def test_the_battery_stands_ahead_of_or_behind_the_tubes_never_under(case): ...
    # flat g1, g1_vtail, g1_hand over the scan: x-clear of sleeve + wrap by 5 mm, and of every sheet of the fore former by 5 mm
def test_the_battery_may_stand_across_the_pin_former(): ...          # g1 aft: the only place that balances it
def test_the_avionics_pass_under_the_tubes(): ...
def test_both_orders_are_tried(): ...                                # one synthetic neutral point needs each; both are found
def test_the_hatch_is_over_the_packed_battery(): ...                 # Review Focus 3: hatch x band == battery x band + 2 mm
def test_a_tall_camera_hangs_below_a_runway_aircraft(): ...
    # 85x85x129 camera, 111x103x687 pod: top inside the local section; bottom below -height/2
def test_a_hand_launched_camera_stays_flush_with_the_belly(): ...    # Review Focus 2: bottom == -height/2, no foam strike
@pytest.mark.parametrize("case", ["g1", "g1_vtail", "g1_hand", "g1_epp_hand"])
def test_a_flat_reference_packs_without_collisions(case): ...        # interference_count == 0 at a scan station, on Task 13's length
def test_the_gps_mast_stands_on_the_flat_top_off_wing_and_hatches(): ...
def test_a_station_without_a_place_for_the_gps_says_so(): ...
def test_inertia_is_positive_and_iyy_grows_with_a_longer_boom(): ...
```

- [ ] **Step 3: Run** — FAIL. **Step 4: Implement.**
  - The solver already tries every order: it scans the bay's place and, for each, every free interval of the battery.
    The keep-outs only shape the intervals. The side plates and bolt heads stand clear of the battery sideways (g1: 44.6
    mm against 38.2), so they stay ordinary structure boxes.
  - The hanging camera's top sits at the bay-centre section's half-height less cover and web.
  - The GPS mast's blocked bands gain the hatches. On g1_hand the wing root covers most of the full section, so the mast
    may have no place at some stations (pre-flight M1). If a design balances at none that has one, allow the mast on the
    forward taper, its foot on the local top; don't lengthen the pod for it.
  - Record in the task report, per design: the stations that pack, and the battery's side of the tubes. Expected (E, by
    hand): g1 0.34-0.39 behind; g1_vtail 0.43-0.45 behind at 780 mm; g1_epp_hand 0.38-0.44 ahead, arm 2-2.25 chords;
    g1_hand 0.38-0.39 ahead at 780 mm.
- [ ] **Step 5: Run** the new tests, `HOST tests/test_payload_balance.py tests/test_payload_invariant.py tests/test_avionics_placement.py tests/test_aero_cad_pusher.py tests/test_kit_structure.py`,
  `GOLDENS`, `SAMPLE` — PASS.
- [ ] **Step 6: Commit** `feat: pack the parts in a flat-sided pod, the battery beside the tubes`

> **Split 2026-12-24: 11a, the packing, is built; 11b, the pod's two ends, follows.** Differences from the text above:
> - `battery_keepouts(kit, layout, battery, settings)` gives `BatteryKeepouts`: the wing box's band for the battery's box,
>   and bands for its middle in which no hatch could open over it. The solver also looks at every place where a part just
>   touches something, because the pod has only a few millimetres to spare.
> - The kit gets the battery group and the avionics bay as one part each, so each has one tray. The lower formers' openings
>   end right under the trays, which are glued on them; a tray over fewer than two formers gets one more.
> - New `slider_mounts.py`: the battery's strap, rails, end strips and trays, checked every way; on the foam aircraft also
>   for the landing, with stand-ins of 59 and 85 g. New `boom_end.py`: the boom's two mounts, which fail on all four, so
>   every flat kit is not ready until 11b. New `camera_fit.py`: how far a camera stands out, in words.
> - The one place that decides the hand-launched camera is `placed.HAND_LAUNCHED_CAMERA_HANGS`.
> - The wing does not block a flat pod's top. Where the lids leave no place for the whole GPS puck its mast stands between
>   them, and where that fails on the taper from 0.15 to 0.25 of the pod's length. `joint_access` checks that every lid
>   and the battery come out under the puck.
> - New `tray_floor.py`: the strip of a lower former under a tray, 7 mm deep and 4 at a stringer. The wooden kits get up
>   to two more sheets on a former where one is too weak. On the foam aircraft the strips fail in a belly landing.
> - **For Task 11b:** the nose wheel's leg (0.12 of the pod's length) stands inside the camera on both runway aircraft.
>   The packer counts it as a collision and the kit is not ready. Today's round g1 and g1_vtail have the same clash and
>   say nothing.
> - **For Task 13b, by the code's own neutral point** (VSPAERO in Docker, 2026-12-24, plus the pod's share of
>   `stability.py`, in chords behind the quarter chord: g1 0.157, g1_vtail 0.173, g1_hand 0.131, g1_epp_hand 0.157 with
>   an arm of 1.8 chords and 0.197 with its own 2.07). Our rule of thumb had 0.21 to 0.23, too far back: do not use it
>   for balance. The band is 0.08 to 0.14.
>   - g1 balances at 0.41 to 0.425 on 687 mm (0.090 to 0.135).
>   - g1_vtail needs 860 mm at 0.48 to 0.49 (0.091 to 0.109). At 840 mm and 0.48 it has 0.078.
>   - g1_hand balances nowhere on today's nose. With the battery behind the tubes it has -0.03 at most, ahead of them
>     0.145 at least (0.391 on 780 mm), 0.005 too much.
>   - g1_epp_hand with an arm of 1.8 chords needs 880 mm at 0.46 to 0.48 (0.093 to 0.118).

### Task 11b: The blunt nose, the motor's mount and room for the nose wheel's leg

**Files:**
- Create: `src/tools/fabrication/nose_mount.py` (the parts), `nose_loads.py`, `nose_leg_strength.py`, `nose_checks.py`,
  `nose_extras.py` (what is bought or shaped by hand),
  `src/tools/aero_cad/nose_gear.py`; tests `tests/test_blunt_nose.py`, `tests/test_nose_mount.py`
- Modify: `pod_shape.py`, `pod_contents.py`, `aero_model.py`, `gear.py`, `placed.py`, `components.py`, `camera_fit.py`,
  `placement.py`, `crutch.py`, `formers.py`, `fuselage_parts.py`, `motor_mount.py`, `joint_assembly.py`, `openvsp_builder.py`

> **As built (2026-12-24)**
> - `PodShape.nose_length_m`: 0 is the pointed nose, 60 mm the blunt one, a foam cowl whose outline is an ellipse
>   (`NOSE_LENGTH_M`, the one setting). `PodShape.profile` is its only owner. One rule gives it: a flat pod with a camera
>   outside it and wheels (`components.pod_contents`, `has_nose_camera_on_wheels`). **Task 13a** has to pass that flag
>   where sizing builds its own `PodContents` (`pod_contents.pod_options` does not), and the camera's open area to
>   `parasite_drag_coefficient(camera_open_m2=...)`.
> - Stations from the cowl's front: firewall 60 to 66 mm, camera 76 to 161, first former 60 mm behind the start of the
>   crutch. A blunt pod is 38 mm longer than the contents alone ask, so all behind the firewall keeps its room.
> - **Drag:** the nose's pressure drag follows its length (`pod_shape.NOSE_DRAG`, a stand-in read off measured noses):
>   1.7 to 2.2 cm2. A camera in the open counts at 0.30 of its area on flat pods, less a quarter of sizing's 15 %.
> - g1's motor stands on a plywood box (`MB-F`, `MB-R`, `MB-L`) ahead of the firewall, behind a 40 mm spinner; its speed
>   controller beside the box, in the cooling air. The kit bounds thrust and torque from the matched climb point.
> - **The nose wheel's leg** is a straight wire that slides 35 mm up in two blocks on the firewall, against a spring the
>   kit sizes from the packed masses (`nose_leg_strength`). The kit picks the wire: 5 mm on g1, 6 on g1_vtail. A servo on
>   a shelf in the cowl steers it.
> - The camera hangs under a plate on four hangers on the cheeks. Its screws go in through the top cover, so the GPS mast
>   keeps off it. On a blunt pod the mast stands as far forward as it can. The sandbag test takes it off first.
> - **Balance, by the code's own neutral point** (checked in OpenVSP at 0.37 and 0.42): g1 on 725 mm at 0.365 to 0.40
>   (0.083 to 0.102). g1_vtail on 838 mm at 0.42 to 0.45 (0.096 to 0.104), on 798 mm at 0.44 to 0.45 (0.100 to 0.109).
> - **For Task 11c:** at 0.37 g1's lid ends at 541 mm; the root wants 548 (105 mm of overlap) to 572 (80). At 0.42
>   g1_vtail's lid ends at 616 mm; the root wants 649 to 674.
> - Only the boom's mounts keep both kits from being ready (Task 11c).

### Task 11c: The tail boom's root and mounts

**Files:**
- Create: `src/tools/fabrication/boom_mounts.py` (the parts), `boom_loads.py`, `boom_stiffness.py`, `boom_words.py` (the
  build sheet's note); tests `tests/test_boom_root.py`, `tests/test_boom_mounts.py`
- Rewrite: `src/tools/fabrication/boom_end.py`, `tests/test_boom_end.py`
- Modify: `layouts.py`, `mass_model.py`, `kit_structure.py` (sizing), `layout.py`, `crutch.py`, `formers.py`,
  `fuselage_parts.py`, `build_kit.py`, `joint_assembly.py`, `flat_wing_box.py`, `wing_load_test.py`, `belly_backing.py`

> **As built (2026-12-24)**
> - `layouts.tail_boom_root_m(pod)` is the one owner of the boom's start. Round pods: 0.9 of the length, as before. Flat
>   pods: 17 mm ahead of the end of the full section, 90 mm (g1) and 101 mm (g1_vtail) further in. The tail, the boom's
>   end and the propeller stay.
> - `BM-2`, a bulkhead of the full section, takes the last former's place there. The crutch runs through it on two
>   fingers; the collar `BM-C1` to `BM-C4` on its front holds the glued boom. `BM-1` stays in the tail cone with four glue
>   strips, `BM-S1` to `BM-S4`; the boom slides in it. The old `BM-2` is gone.
> - `boom_end.hold_of` measures it as cut and refuses what is missing or loose. Every flat kit goes through it. The
>   hand-launched pair's fail (1.8 to 3.3 times the limit) and stay not ready.
> - **The lighter tube.** The longer boom took g1_vtail's margin to 0.077. `layouts.pod_boom_diameter_m` gives flat pods a
>   boom of 0.22 of the pod's diameter instead of 0.25: 25 x 23 mm tube, not 28 x 24. That saves 54 and 60 g behind the
>   balance point and leaves the boom 0.4 of its stiffness. **Task 12** replaces it with its choice of tube.
> - **Balance, by the code's own neutral point:** g1 at 0.36 to 0.38 (0.097 to 0.105), g1_vtail at 0.40 to 0.45 (0.080 to
>   0.119). Pods 20 to 40 mm shorter balance too: g1 on 705 mm at 0.37, g1_vtail on 798 at 0.43.
> - **For Task 12 and 13b:** `Kit.boom.stiffness` is the root as one spring in bending and one in twist, at `BM-1`, with
>   the hatch open; as much as 0.2 to 0.25 m more of free boom. `Kit.boom.strike`: the boom's end touches at 14.0 degrees
>   nose-up on g1, the propeller at 14.7 on g1_vtail, against the 12 the gear is made for. With the plan's arm of 4.5
>   chords `BM-2` on g1_vtail reaches 1.1 times its limit when the nose slaps down (a stand-in for how stiff the sheet is);
>   a thicker tube cures it.
> - **With the nose's second fix round** (branch `feat/pod-boom-nose`) the stations move: g1 at 0.365 has 0.108 (0.35 to
>   0.38 balance), g1_vtail at 0.44 has 0.111 (0.435 to 0.445). The battery's solver runs before trays and lids are
>   weighed and lands up to 0.03 short of its target.
> - A pointed flat pod's length still counts its contents alone, without the boom's front end: g1's 687 mm and
>   g1_epp_hand's 643 no longer pack. Only blunt pods have the room (`pod_contents.pod_for`).
> - Both kits read ready. The review took that back: the tail's own hold on the boom was only listed as unchecked.

> **Fix round 1 (2026-12-24), with the nose's branch merged (`49e4f9a2`)**
> - **The tail's joint** (`tail_joint.py`, checked by `tail_measure.py` and `tail_hold.py`, worded by `tail_words.py`;
>   `tail_loads.py` lets `tail_spars.py` choose spars that can be joined).
>   Each panel's spar goes right through the boom and is glued in both walls, one behind the other, with a rod in its bore
>   (`TJ-`) and a 3 mm pin behind it (`TP-`). A 3 mm plate on the root rib (`-RP`) brings the twist from the spar to the
>   pin. No `VR-1` and no `TM-1` on flat pods. Ribs stand at most 100 mm apart: g1's tail halves had one rib at the root,
>   and their spars touched nothing beyond it. It is sized from the panels' loads, not by design. Foam tails still butt on
>   the boom, so foam kits on flat pods stay not ready (**Task 13** needs a joint for them).
> - **The tail's angle** (`aero_cad/tail_trim.py`): 2.2 degrees leading edge down on g1, 2.3 on g1_vtail (1.6 a panel).
>   The root ribs' holes for the pin hold it. The flight model takes that angle for granted; OpenVSP still draws the tail
>   level.
> - **Balance:** the control servos weigh where they sit (`electrical/servo_masses.py`), and the battery is placed again by
>   the finished kit's weights. Both on flat pods only. g1: 725 mm at 0.38, margin 0.110 (0.37: 0.103, 0.365: 0.084, 0.36
>   is out). g1_vtail: 838 mm at 0.44, 0.110 (0.107 to 0.112 from 0.42 to 0.45). No longer nose or pod was needed.
> - The build sheet gives the balance point and its band, the holes in the boom, a load test of each tail panel, blocks
>   under the boom until the cover is on, the landing angles, and that the flutter of the tail on its boom is **not
>   checked**, with a tap test and stepwise speeds.
> - **For Task 12:** the boom at the holes for its tail stands at 0.98 of its limit on g1_vtail, mostly twist, with four
>   times the stress at a hole's edge; a thinner tube would fail there. `boom_stiffness.tap_hz` has the first swing (116
>   and 41 a second). The flutter estimate is still to be made, for the new arm.

> **Fix round 2 (2026-12-24)**
> - **A servo for each moving half** on flat pods, for nothing in a kit joins two halves: g1's elevator has two. Run set,
>   leads, masses, shopping list and the controller's outputs follow one rule (`wiring.servo_stations`,
>   `control_channels.servo_outputs`); each servo has an output of its own. `control_servos.py` holds the moving parts as
>   cut against the servos: a half without one makes the kit not ready. Round pods keep one servo and one output for an
>   elevator, and **every round design with a horizontal tail has the same fault** (g1, g1_hand, g2 and Group 3; the
>   V-tails do not).
> - g1's two halves share one pin (`TP-H`), and 4 mm of wall stay between its spars' holes. The servos' leads leave the
>   boom 30 mm ahead of the tail's holes. The battery's stops go on last, after balancing, everywhere on the sheet, and a
>   test holds every name on every flat kit's sheet to a part of that kit.
> - The load test ends with both panels at once, one down and one up, the pod held.
> - **For Task 12:** `tail_hold.ONE_PLACE_BASIS`: the check of the boom at the tail's holes counts all of them at one
>   station. That is about a fifth on the safe side.
> - `wing_parts.py` has lost its tail to `tail_parts.py` (a pure move).

### Task 11d: The fin and the V-tail the right way round

The user, 2026-12-24: "The rudder should be vertical on the back end and slanting on the front end."

> **As built (2026-12-24)**
> - On flat pods the fin and both V-tail panels have an upright trailing edge (square to the boom, in the panel's own plane)
>   and a leading edge that slants back. Area, span, taper and the aerodynamic centre at the arm stay. Horizontal tail,
>   wing and every round pod's design are as they were, byte for byte.
> - **One rule:** `layouts.tail_sweep_deg(pod, dihedral, ...)`. **One reader's door:** `SurfacePlanform.x_le_at(s)`; no code
>   may add a chord to `x_le_root_m` at any station but the root.
> - The hinge stays at 65 % of the chord, as OpenVSP has it: one straight line, 6.7 degrees off upright on g1's rudder and
>   5.0 on the V-tail.
> - The boom ends sooner, 3 mm behind the edge (`BOOM_PAST_TAIL_M`): with its end in the plane of the edge OpenVSP loses
>   fin and horizontal tail when it trims the hull.
> - **A fin thicker than its boom** (g1_hand): OpenVSP could not trim the hull any more. `ensure_whole_oml` now asks again
>   with the fin 1 mm deeper in the boom, for the hull alone (`FIN_SUNK_BASIS`). It also saves the older g1_hand on a 4.5
>   chord arm, which was refused before. Task 12's long arm needs this.
> - g1: wing at 0.385, boom 362 mm (392), margin 0.110. g1_vtail: 0.44, 412 mm (446), 0.110. Both ready. OpenVSP's stored
>   neutral points: g1 0.2055 chords and 5.70 a radian (0.206, 5.70), g1_vtail 0.226 and 5.83 (0.237, 5.86).
> - **For Task 12:** the smaller tail with its longer arm goes through the same rule. On g1 the fin's root now starts right
>   behind the pod (1 mm): the longer arm gives the wires' hole its room back (4 mm of way are left for it now).
> - The lift slope and the flutter formulas know no sweep. By Helmbold's with the half chord's sweep it is under 0.5 %.

### Task 12: Tail arm by chord, tube choice and tail ground clearance

> **As built (2026-12-25)**
> - `layouts.tail_arm_by_chord_m` and the rule-only override `tail_arm_chords` (4.5, 2.0 to 6.0). Sizing reads neither yet.
> - **The tube:** `fabrication/boom_choice.tail_boom_choice(sizing, layout, settings, tip_mass, build)` tries the stock from
>   the lightest up. `build` makes the kit on a layout; the kit's own reports judge the tube as cut (root, both mounts,
>   wires' holes, the holes at the tail). It returns a `BoomChoice`: tube, worst check, and why each lighter one failed.
>   No tube: `TailBoomRefusal`. A kit refused in the same words with every tube keeps its own refusal, so that Task 14
>   does not shorten an arm for a wing pin.
> - The design carries `tail_boom_od_m` and `tail_boom_id_m` (`boom_choice.with_tube`); `Boom.bore_m`, `BoomSet.bore_m` and
>   `Geometry.tail_boom_tube_m` hand them on, and `tubes.tail_boom_tube` is the one door to the stock.
> - **The gear** (`GearInputs.tail_point`, `AircraftLayout.tail_point`, `CADArtifacts.tail_point_m`; flat pods only): at 12
>   degrees nose-up, the main legs bent 30 mm, the boom's end and a pusher's propeller just clear the ground. The kit's
>   strike check counts the bent legs too.
> - **Flutter of the tail on its boom:** `structures/boom_flutter.py`, a rough estimate, reported and never a gate.
> - **For Task 13a:** the closure's `build` has to put battery and avionics in, for their masses load the boom in a landing.
>   Pass the tube to `size_geometry`'s result as well, or sizing books today's rule.
> - **Fix round (2026-12-25): longer arms build too.** The tail's spars make way for its servos (`tail_joint`, 1 mm to
>   spare, 10 mm off their line at most). The nose leg gets a 7 mm wire where 6 mm does not hold (igus GFM-0709-06, its
>   flange cut beside the steering pin). g1 is ready up to 5.0 chords on its 725 mm pod, g1_vtail at 4.0 on its 838 mm pod
>   and at 4.5 on 908 mm; at 5.0 its firewall's glue is at 1.06.
> - The choice also asks for 40 N at the boom's end (`HANDLING_PUSH_N`, a stand-in), as far as the tube decides it. On g1
>   the cone's cover holds 38 N at 4.5 chords and 33 at 5.0 with every tube.
> - `TabCheck.by_tube` says how the tube enters a check. From one kit the choice works out most other tubes: 1 to 3 kits.
>   For the closure: `BoomChoice.kit` is the kit built with the tube chosen, and it need not be ready.
> - What a longer arm brings is damping, not flight time: +20 % at 4.0 chords and +35 % at 4.5 on g1, +24 % and +39 % on
>   g1_vtail. Recommended: 4.0 for both. **The user picks before Task 13b.**

**Files:**
- Create: `src/tools/fabrication/boom_choice.py`
- Modify: `src/tools/sizing/layouts.py:46,95-99,112-136`, `src/schemas/knobs.py`,
  `src/tools/fabrication/build_kit.py:620-624`, `fuselage_parts.py:210-234,417-429`,
  `src/tools/aero_cad/layout.py:269-289`, `src/tools/sizing/kit_structure.py:64-74`, `src/tools/gear.py:40-99`,
  `src/schemas/state.py` (`tail_arm_chords`, `tail_boom_od_m`, `tail_boom_id_m`, `tail_arm_note`, each `exclude_if`
  None)
- Test: `tests/test_boom_choice.py`, `tests/test_gear.py`

**Interfaces:**
- Consumes: `tail_boom_ratio` (`tail_boom.py:111`), `cantilever_deflection_m`; the tube booms merged in Task 6b.
- Produces:
  - `TAIL_ARM_CHORDS = 4.5` (basis: the approved design, 2026-12-22; the trial found about 3 to 5 chords nearly
    weight-neutral on the main G1; `docs/research/2026-12-23-reference-aircraft-proportions.md`: real single-boom
    aircraft have 2.7 to 4.7 chords); `tail_arm_by_chord_m(spec, mean_chord_m, chords) -> float`
  - `TAIL_ARM_CHORDS_KEY = "tail_arm_chords"`: rule-only override, default 4.5, bounds (2.0, 6.0), hidden from the LLM and
    the user like `GUST_RATING_KEY`
  - `tail_boom_choice(sizing, layout, settings, tip_mass) -> TubeStock`, or `TailBoomRefusal(KitUnavailable,
    cause="tail_boom")`
  - `boom_tip_deflection_m(tube, sizing, layout, settings, tip_mass) -> float`
  - `GearInputs.tail_point: Optional[tuple[float, float]] = None` (x, z of the boom end's underside)

- [ ] **Step 1: Write the failing tests**

```python
def test_the_arm_is_four_and_a_half_chords(): assert tail_arm_by_chord_m(spec, 0.146, 4.5) == pytest.approx(0.657)
def test_the_lightest_passing_tube_is_chosen_not_the_largest(): ...
def test_no_passing_tube_names_the_loads_and_the_arm(): ...           # Review Focus 5
def test_a_tube_too_fat_for_the_tail_cone_is_skipped(): ...
def test_the_chosen_tube_is_the_one_built(): ...                      # H1: 20x16 chosen is 20x16 in layout, kit model and kit, not 20x18
def test_a_record_without_a_tube_keeps_todays_boom(): ...             # old runs, and Group 3: a quarter of the reference diameter
def test_gear_clears_the_boom_end_at_rotation():                      # Review Focus 4
    ...  # x_main 0.29, boom end (1.03, -0.011): leg height >= (1.03 - 0.29) * tan(12 deg) + 0.011, within 1 mm
def test_gear_without_a_tail_point_is_unchanged(): ...
def test_the_arm_key_is_not_an_agent_knob(): ...                      # not in agent_schemas.Knob nor the change set
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement**, unused by sizing until Task 13. The design stores the tube's OD and
  ID; layout, kit model and kit read it; none means today's rule (pre-flight H1). Gear takes the tallest of base,
  propeller and tail; a boom that just clears is enough, because no sourced margin exists. Runway launches only.
- [ ] **Step 4: Run** the new tests, `HOST tests/test_fabrication_tubes.py tests/test_tail_gust_cases.py tests/test_layouts.py tests/test_kit_structure.py`, `GOLDENS`, `SAMPLE` — PASS.
- [ ] **Step 5: Commit** `feat: tail arm by wing chord, tail-boom tube choice and tail ground clearance`

### Task 13a: Sizing switches to the new shape

**Files:**
- Create: `src/tools/sizing/pod_pass.py`, `docs/superpowers/plans/2026-12-22-pod-boom-shape-notes.md`
- Modify: `src/tools/sizing/mission_solver.py:124-160,224-275,326-334,350-392,490-560,585-646`,
  `mass_model.py:147-168,207-285,316-345`, `src/tools/as_built/closure.py:148-325,392-493,545-660`,
  `src/pipeline.py:343-348` and its `DESIGN_ERRORS`, `src/agent/wing_levers.py:133,150,396-409`,
  `src/agent/critic.py:469-480`, `src/agent/evaluator.py:106`, `src/schemas/state.py`
- Test: `tests/test_pod_switch.py`

**Interfaces:**
- Consumes: everything above.
- Produces: every `SizingOutput` carries `pod`, `battery_box_m`, `avionics_lanes`, `tail_arm_chords` and, with a kit,
  `wing_joint`, the tail boom's tube and `contents_pod_width_m` (`exclude_if` None: the width before the wrap's). The
  old `fuselage_diameter_m` and `built_pod_diameter_m` hold the equivalent diameter, so older readers still get a
  number.
- Produces: `pod_pass.pod_for_pass(design, energy_j, fuel_m3, joint) -> PodPass(pod, option)`, the one place that calls
  `best_pod`.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("case", sorted(CASES))
def test_every_reference_is_sized_with_a_flat_pod_and_the_default_arm(case): ...
    # not sized_pod(s).is_round; s.tail_arm_m == pytest.approx(4.5 * s.mean_chord_m) unless s.tail_arm_note is set
def test_the_pod_depends_on_the_contents_not_the_weight(): ...  # one electric pass, one fixed pack, two trial MTOWs: same pod
def test_a_heavier_pack_changes_the_pod_only_through_its_box(): ...
def test_sizing_and_the_kit_agree_on_battery_box_and_pod(): ...
    # select_bom's battery dims == sizing.battery_box_m; settled: sized_pod width and height == built_pod's to 0.5 mm
def test_the_wraps_width_reaches_sizing_in_the_second_pass(): ...  # g1_hand: 122.8 mm or more, and still reported as the wrap's growth
def test_g1_is_slimmer_than_today(): ...                        # width < 0.162 and length < 0.809
def test_sizing_is_deterministic_and_settles(): ...             # two runs equal; pack passes <= MAX_PACK_PASSES
def test_a_flat_designs_rerun_stays_flat_and_keeps_its_joint(): ...   # H2: _cad_seed, needs_rerun, size_from_cad pass PodShape
def test_a_pack_no_box_can_hold_reaches_the_user_as_a_design_error(): ...   # NoPackArrangementError in DESIGN_ERRORS
def test_no_stale_round_pod_survives_in_a_record(): ...          # built_pod set and cleared wherever built_pod_diameter_m is
def test_no_reader_uses_the_old_diameter(): ...                 # src/ has fuselage_diameter_m only in an allow-list
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
  - The contents, the fuel volume, the group, the joint and `best_pod`'s two weight rates are fields of the frozen
    `_Design`: held through one `_converge` and updated outside it, by an outer loop with a pass limit and a tolerance,
    as the airfoil loop does (pre-flight H4). Nothing inside the mass iteration changes the pod, so two equal calls give
    equal results.
  - **The joint's way round:** the kit pod search settles it (Task 9); the closure puts it in `BuiltMass.wing_joint`;
    the next sizing pass gives `max(min_pod_diameter_m, least_pod_width_m(joint))` to `best_pod` and writes the joint to
    its record, from which the layout takes the tubes' height. The first pass has none and sizes on the contents alone.
    The closure's repeat key gains the joint and the tail boom's tube, and uses the pod's width, height and length.
  - The overwrap's growth is measured from `contents_pod_width_m`, not from the sized pod, which now includes it;
    otherwise the critic's root-scale step loses its signal.
  - A pass without a pack takes its contents from `pack_envelope` of the previous pass's energy; a pass with one takes
    the booked pack's arrangements, with the pack's own box as `default`. Fuel volume is the previous pass's.
  - Group 1-2 designs use `KIT_MARGINS`, Group 3 uses `SHELL_FIT_FRACTION`. The group is the previous pass's, held once
    it has changed.
  - `fuselage_length_factor` multiplies the contents' length. Below 1 it no longer shortens the pod; it still lowers the
    weight-based reference that limits the propeller. `min_pod_diameter_m` is the minimum width, and every lever reads a
    width (`wing_levers.py:133`).
  - `_wiring_geometry` uses the arranged box's length (pre-flight M5). The closure chooses the tail boom's tube on each
    pass and feeds it to the next.
  - `closure.py:319,578,603` set and clear `built_pod` with the old fields; `:407,:620` stop building round pods.
  - Delete `FUSELAGE_LENGTH_COEFF`'s use for geometry (it stays in `prop_reference_diameter_m`) and `TAIL_ARM_FRACTION`.
- [ ] **Step 4: Run** the new tests — PASS — then `HOST tests/test_sizing.py tests/test_as_built_closure.py tests/test_cad_rerun.py tests/test_overwrap_pod_growth.py tests/test_wing_capacity_gate.py tests/test_epp_sizing.py`,
  `GOLDENS` and `SAMPLE`. Many now fail for the new shape: list each in the notes with its cause; fix the rest.
- [ ] **Step 5: Record** in the notes, per reference: MTOW, pod W x H x L, joint, arm, tube, pack box, kit or refusal,
  closure passes, before and after. If any reference is heavier than before, say so and why.
- [ ] **Step 6: Commit** `feat: size every design with a flat-sided pod and a 4.5-chord tail arm`

### Task 13b: The CAD balance switches, with a longer pod when it needs one

**Files:**
- Modify: `src/tools/aero_cad/build.py:103-220,303-343`, `cad_packer.py:306-322,596-637,740-746`, `src/schemas/state.py`
  (`CADArtifacts.pod_length_note`)
- Create: `src/tools/aero_cad/pod_length.py`
- Test: `tests/test_pod_length_retry.py`

**Interfaces:**
- Consumes: `WingBoxOffSection` (8b), `kit_pod` (9), the keep-outs (11), Task 13a's records.
- Produces: `POD_LENGTH_RETRIES = 1`, `POD_LENGTH_RETRY_CAP = 1.25` (basis: controller's call, 2026-12-22);
  `longer_pod_m(search: Sequence[BalancedDesign], pod: PodShape) -> Optional[tuple[float, str]]`, the length and its reason;
  `PackingResult.kit_refusal: Optional[KitUnavailable]`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_wing_box_that_runs_into_the_tail_cone_gets_the_length_it_misses(): ...
    # the box ends 313 mm behind the root's leading edge, balanced at 0.39: 0.313 / (0.80 - 0.39) = 763 mm
def test_a_design_that_balances_nowhere_gets_its_cg_shortfall(): ...      # shortfall x total mass / battery mass, capped at x1.25
def test_a_balanced_design_with_a_kit_never_retries(): ...                # evaluation count unchanged
def test_a_balanced_station_without_a_kit_is_not_enough(): ...            # g1_hand's case: retried, not returned kitless
def test_the_longer_pod_is_what_sizing_flies_after_the_cad_rerun(): ...   # and the re-run starts on it (pre-flight M6)
def test_still_unbalanced_keeps_the_first_searchs_best_and_says_so(): ...
def test_a_design_outside_the_kits_groups_is_lengthened_for_balance_only(): ...
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
  - **The rule that picks a longer pod over a shorter arm (ruling 15).** When the search ends without a balanced station
    that also builds the kit: if a station balances and its kit was refused with `WingBoxOffSection`, the new length is
    `box end behind the root's leading edge / (0.80 - station)`, 0.80 being where the full section ends, at the foremost
    such station; else lengthen by the CG shortfall x total mass / battery mass. At most x1.25, once, then search again.
    The arm is not touched. The reason goes to `pod_length_note`: "pod lengthened from 687 to 770 mm: the long tail puts
    the wing where its side plates would run into the tail cone".
  - Expected (E): g1 none; g1_vtail to 740-780 mm; g1_hand to 750-780. **g1_epp_hand is expected to stay unbalanced
    here:** 4.5 chords would need about 880 mm, past the cap. Task 14's belly rule shortens its arm to about 2-2.5
    chords, which fits 643 mm. Record it; don't work round it.
  - After a longer-pod retry the re-run's search takes the flown pod's length as its floor. `build.py:114,206-220` stop
    building round pods.
  - Still unbalanced: the critic's existing `fuselage_length_factor` rule (`critic.py:380-388`) acts as before.
- [ ] **Step 4: Run** the new tests and `HOST tests/test_balance_kit_search.py tests/test_cad_rerun.py tests/test_payload_balance.py` — PASS, or listed.
- [ ] **Step 5: The switch's one full host suite**, 7 files at a time. Every failing test id goes into the notes with a
  cause, or is fixed. FPV tests and the golden digest are green (old runs: ruling R3, not kept).
- [ ] **Step 6: Docker CAD runs** (no flight) of g1, g1_epp_hand, g2_vtail, and g1_hand and g1_vtail for the known risk
  of balance. Notes: station, pod, reason, battery's side, kit or refusal, lightest and heaviest. A refusal is recorded,
  not hidden. If no Group 1 design balances with a kit, STOP and show the user.
- [ ] **Step 7: Commit** `feat: the CAD balance packs the flat pod, and lengthens it once when it must`

### Task 14: Shorten the arm, and say why

**Files:**
- Create: `src/tools/as_built/tail_arm.py`
- Modify: `src/tools/as_built/closure.py:474-520,613-634` (`size_from_cad` too: pre-flight H3),
  `src/tools/fabrication/foam_checks.py:408-433`, `src/tools/as_built/gust_rating.py:80-90` (it sizes once per rating),
  `closure.py:279-289` (`budget_note`)
- Test: `tests/test_tail_arm.py`

**Interfaces:**
- Consumes: `TailBoomRefusal`, `TAIL_ARM_CHORDS_KEY`.
- Produces: `ARM_STEP_CHORDS = 0.25`, `ARM_FLOOR_CHORDS = 2.0` (basis: controller's call; the shortest arms built today
  are 1.68 and 2.07 chords); `BellyTailStrike(KitUnavailable, cause="belly_tail_strike")`; `longest_belly_arm_m(layout,
  pad_thickness_m) -> float`; `close_with_arm(close: Callable[[float], ClosedDesign]) -> ClosedDesign`.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_arm_steps_down_until_a_tube_passes(): ...        # a stand-in close() that refuses above 3.6: 3.5, note set
def test_other_refusals_do_not_touch_the_arm(): ...           # wing spar, side-plate tabs, wing box off the section: one close, 4.5 chords
def test_nothing_passing_at_the_floor_keeps_the_default_arm_and_the_refusal(): ...
def test_an_epp_tail_that_would_land_first_shortens_the_arm(): ...    # Review Focus 4: note says "belly landing"
def test_a_design_without_a_kit_keeps_the_default_arm_unchecked(): ...  # Group 3
def test_a_shortened_arm_and_its_note_survive_the_cad_rerun(): ...      # H3
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
  - For EPP, start at `longest_belly_arm_m` rounded down to the grid, so most designs need one extra closure.
  - Notes read, for example: "tail arm shortened from 4.5 to 2.25 wing chords: a longer boom would touch the ground before
    the belly pad at 5° nose-up (belly landing)".
  - Built-up hand-launched designs (g1_hand) have no belly check today. They keep 4.5 chords, and a warning says when
    the tail would touch first. Balance is not a cause here: Task 13b handled it with the pod's length.
  - `budget_note` states the new budget; record the closures each reference took (pre-flight M7).
- [ ] **Step 4: Run** the new tests, `HOST tests/test_as_built_closure.py tests/test_cad_rerun.py tests/test_gust_rating.py`, `SAMPLE`, and the
  Docker CAD run of g1_epp_hand again. Every failure is on the notes' list, or gets a cause there.
- [ ] **Step 5: Commit** `feat: shorten the tail arm when a check needs it, and report why`

### Task 15: Words, drawings, viewer and old runs

**Files:**
- Modify: `src/ui/presenters.py:187`, `src/ui/electrical_presenters.py:155-170`, `src/ui/field_help.py:56-67`,
  `src/agent/report.py:304-385`, `src/agent/prompts.py:42`, `src/agent/critic.py:74,225-230,382`,
  `src/agent/wing_levers.py`, `src/tools/aero_cad/payload_fit.py:230-288`, `src/tools/as_built/agreement.py:99-107`,
  `src/agent/critic_node.py:62-65`, `src/agent/drag_correction.py:55`, `src/api/scene_payload.py:107-114`,
  `src/tools/fabrication/foam_export.py:50-56`, `README.md`,
  `web/src/test/fixtures/*` (via `scripts/dump_web_fixtures.py`)
- Test: `tests/test_old_round_runs.py`, `tests/test_avionics_report.py`, `tests/test_run_folder.py`

**Interfaces:**
- Consumes: `sized_pod`, `built_pod`, `cad_pod`, `tail_arm_note`, `pod_length_note`, `Kit.tabs`, `Kit.hatches`,
  `side_plate_tabs.NOT_CHECKED`.
- Produces: `pod_size_text(pod: PodShape) -> str` in `pod_record.py`: `"111 × 103 × 687 mm (W × H × L)"`, or
  `"162 mm round × 809 mm"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_pod_text_names_width_height_and_length(): ...
def test_the_report_states_arm_tube_deflection_joint_and_reasons(): ...
    # arm in chords and mm; the tube; "tip deflection ... reported, not gated"; the tubes' height, the side plates' governing
    # check with its ratio and sheets; which side of the tubes the battery is; hatches; both notes
def test_the_report_states_what_is_not_modelled(): ...  # decision 9's four items; `NOT_CHECKED`; the load test before flight
def test_the_pod_growth_line_names_the_dimension_that_grew_and_why(): ...   # payload, wrap, or balance; height alone too (agreement.py:105)

# Review Focus 1: a run folder built in tmp_path from tests/data/flight_control/{g1,g1_vtail,g2,legacy_g1,legacy_g2}
@pytest.mark.parametrize("case", OLD_CASES)
def test_an_old_round_run_reopens_unchanged(case): ...     # load_run_view, report, API detail and scene render; "round" shown
def test_an_old_run_can_be_reflown(case): ...              # build_flight_model equals the stored params golden
def test_an_old_run_edited_and_rerun_gets_the_new_shape(): ...
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** The prompt line (`prompts.py:42`) becomes "longer pod gives
  internal parts room; below 1 the pod gets no shorter, since its contents would not fit" (it no longer lengthens the
  tail arm). The viewer needs no code change: it draws the exported mesh, so check it by loading a new and an old run in
  both UIs. Grep `src web/src docs/*.md README.md` for "diameter", "D x L" and "D × L" about the pod.
- [ ] **Step 4: Run** the new tests, `HOST tests/test_history.py tests/test_run_folder.py tests/test_not_converged_wording.py`,
  `SAMPLE` and `npm --prefix web test` — PASS, or on the notes' list.
- [ ] **Step 5: Commit** `feat: report the pod's shape, wing joint and tail arm; old round runs still open`

### Task 16: Retire the round kit (not the wing box)

**Files:**
- Modify: `src/tools/fabrication/kit_pod.py`, `kit_gate.py`, `side_plate_tabs.py`, `build_kit.py`, `foam_parts.py`,
  `formers.py`, `crutch.py`, `skin.py`; `tests/conftest.py`, `tests/cad_helpers.py`, `tests/reference_designs.py`, and
  the kit tests that assert round-pod parts
- Test: the full kit test set

**Interfaces:**
- Consumes: `flat_design` (Task 8b).
- Produces: `build_kit` refuses every round pod with `RERUN_HINT`; `saved_kit_design(case)` returns the saved design with
  its contents' flat pod; `saved_round_design(case)` returns it raw, for the reopening tests. The JSON fixtures are not
  edited.

- [ ] **Step 1: List** each test that builds a round kit, and mark it "same rule, flat pod" (convert) or "a rule that no
  longer exists" (delete, with the reason in the notes). No rule loses its test: the notes map each deleted test to the
  flat-pod test that covers its purpose.
- [ ] **Step 2: Convert the tests** and add `test_rebuilding_an_old_round_kit_asks_for_a_rerun` (the `KitUnavailable` text
  contains "re-run it to build a kit") to `tests/test_old_round_runs.py`. Run them — the new test and those that pin round
  geometry FAIL.
- [ ] **Step 3: Delete the round branches**: the diameter search in `kit_pod.py`, the round outlines and stringers,
  `round_geometry` and the round kit's tab note (Task 7b). **The wing box stays**: `_mount`, `_plate_holes`, the bosses,
  `wing_box_floor_m` and the pin and bolt station search now build the flat pods. `PodShape.round_pod`, the round seat
  and the round flight-model path stay, for old runs. The re-run message comes before anything calls `grown_to`, which
  raises on a round and a flat pod together.
- [ ] **Step 4: Run** every `tests/test_fabrication_*.py`, `test_kit_*.py`, `test_foam_*.py`, `test_old_round_runs.py` and
  `SAMPLE` — PASS except moves listed in the notes. Check no file is over 800 lines.
- [ ] **Step 5: Commit** `refactor: the kit is built on flat-sided pods only`

### Task 17: The one re-baseline, and acceptance

**Files:**
- Modify: `tests/data/golden/propulsion_matching/**` (via `scripts/regenerate_layout_golden.py`),
  `src/tools/sizing/kit_structure.py:31-40`, `tests/test_fpv_isolation.py` (`FIXED_WING_GOLDEN_DIGEST`), every pin the
  notes list, `tests/reference_designs.py` (knobs), `tests/golden.py` (`LAYOUT_FIELDS` gains `pod`; docstring),
  `docs/images/` (new drawing), `README.md` (its G1 rows, drag-correction example and results table), the web fixtures
  again, `tests/data/flight_control/*` (stored aero, CG and inertias from before the boom fix), the notes file

- [ ] **Step 1: Full host suite**, 7 files at a time: the branch's second and last. Every failure must be in "Expected
  moves"; fix anything else first.
- [ ] **Step 2: Re-derive `KIT_POD_AREAL_DENSITY_KG_M2`** with `scripts/derive_kit_pod_density.py` until the rounded value
  reproduces itself, as before, and record each iteration.
- [ ] **Step 3: Re-find the test knobs** (`DESIGN_KNOBS`, `LEVER_END_KNOBS`, `KIT_VARIANT_KNOBS`, the EPP gust ratings) with
  the product's own searches, never by hand.
- [ ] **Step 4: Regenerate** on the host, then `vsp_geometry` in Docker. In the notes, one row per moved value: old,
  new, cause (pod from contents / corner drag / wing joint / hatches / longer pod / arm / tube choice / gear / density).
  FPV goldens must not move.
- [ ] **Step 5: Run** the tests that failed in Step 1, `GOLDENS`, `SAMPLE`, the web tests, and the full Docker suite
  sharded by file — PASS. Record counts.
- [ ] **Step 6: Full-agent acceptance.** For g1, g1_vtail, g2, g2_vtail, g3, g1_hand and g1_epp_hand (also with
  `--max-iterations 20`): `python -m src.main --spec FILE` in the image with the simulated flight on, the LLM provider's
  variables passed by name (`-e NAME`). Record run id, status, iterations, MTOW sized and built, pod, arm and pod length
  with any reason, joint and its worst ratio, static margin, gates, critic moves and flight results per plant.
- [ ] **Step 7: Say plainly which converge**, beside the 2026-12-21 results: g2_vtail converged; g1, g1_vtail, g3,
  g1_hand and g1_epp_hand did not. g2 was not in that table, so record it as new. A design that got worse is reported as
  worse. If no Group 1 kit design builds its kit, or a reference that converged no longer does, STOP and show the user.
  Beside the table, say: the drag of the hatch lids is not modelled; the L/D gate compares sizing's CD0 on a wetted area
  about 17 % under OpenVSP's, as before, for round and flat alike; ParasiteDrag still runs at loiter speed and without
  the hot-day offset; sizing's pod volume factor is 0.60 against 0.77 to 0.78 built (openvsp-audit.md).
- [ ] **Step 8: Compare tail arms** for the user's choice of default (rulings of 2026-12-23): 3.5, 4.0, 4.5 and 5.0
  chords on g1 and g2_vtail, and 2.5 and 3.0 as well on g1_epp_hand. **On g1_hand also a longer pod against a shorter
  arm:** 4.5 chords on the lengthened pod, 4.0 and 3.5 on the shortest pod that balances. Table: MTOW, drag, static
  margin, tube margin, pod length. A new default is the user's call.
- [ ] **Step 9: Draw** the new shapes to the proposal's scale from the built CAD, the wing in the pod's sides, and
  compare with the approved drawing. Open one run per layout in both UIs, plus one old round run.
- [ ] **Step 10: Commit** `test: re-baseline for the flat-sided pod and longer boom (reasons in notes)`

After this task, not in it: the OpenVSP upgrade (user, 2026-12-23: once development and tests are done), the
Allegro-Lite check, and the offers listed in the ledger.

---

### Task 13d: Weight back (lane podboom-light, from fb6377c1)

**Why:** the flat g1 came out 230 g over the settled round one; an independent review found the nose leg's spring and
parts (135 g, spring 72.5 g) and the plates without lightening holes. The gear's double charge was fixed in 7ea74b3a.

**Files:**
- Modify: `src/tools/fabrication/nose_leg_strength.py` (the coil chosen with the wire, `RING_TUBES`, `fitted_kg`),
  `nose_leg_parts.py`, `nose_extras.py`, `nose_leg_words.py`, `nose_checks.py` (the weighing only grows),
  `slider_mounts.py` (`_lightest`), `src/tools/aero_cad/nose_gear.py` (a comment)
- Create: `src/tools/fabrication/tray_holes.py`
- Test: `tests/test_nose_spring_light.py`, `tests/test_tray_holes.py`

**Rules:** every check that passes today still passes; no safety factor or limit changes; the spring is the lightest of
every listed wire on every listed ring tube that holds and fits; a tray keeps holes only where every check of what holds
the contents passes as cut, its rails counted, else it stays whole. Out of bounds: `mission_solver.py`, `closure.py`,
`pod_pass.py`, the CAD balance.

- [ ] **Step 1:** tests first, seen failing; **Step 2:** the spring; **Step 3:** the trays; **Step 4:** the kit's ten
  heaviest parts per aircraft, what else is cheap, what is left and why; **Step 5: Run** the new tests, the nose and
  tray files, `GOLDENS`, `SAMPLE` (seed 134); both wheeled closures before and after.

### Task 13c: Landing gear drag (lane podboom-light, after 13d)

**Why:** the user, 2026-12-25: "Landing gear drag should be counted." No design counts it, round or flat.

**Rules:** one owner of the gear's drag area in sizing's drag model; the OpenVSP path adds the same figure. Each
coefficient has a dated primary source read, or is a labelled stand-in with its basis. Every design with wheels moves,
round ones too (decided); goldens that describe the old figures become xfail(strict) naming "Task 17"; designs without
wheels do not move by a hair (shown by exact dumps). Cheap cures are built where they pay, and each says what it saves.

- [ ] **Step 1:** sources; **Step 2:** tests first; **Step 3:** the drag area; **Step 4:** cures; **Step 5: Run** the new
  tests, `GOLDENS`, `SAMPLE`, Docker OpenVSP on both wheeled references.

## Self-review of the revision (2026-12-23)

1. **Spec coverage.** Pod from contents: 5, 9, 13a. Section: 1-4. Wing tubes through the sides: 7b, 8a, 8b. Hatches and
   hard landing: 8c. Boom and arm: 12-14. Both layouts, quadplane and both wing materials: 8b, 10, 11, 13b; a flat kit
   with lift booms is not covered (ruling 18). Balance and longer pod: 11, 13b. Group 3: 5, 8a, 13a. Camera below the
   pod: 11, question 2. Looks and re-baseline: 17. Old runs: 1, 2, 15.
2. **Rulings and carries in the ledger, and where they went.** Kept: former tabs' room (5), slim rule and held
   arrangement (9), sampling (all), aft V-tail faces and true-size boom (6b), `DESIGN_ERRORS` and lever widths (13a), 4
   mm sleeve step (8a: the real sleeve now counts), cover round the corners (8c), break stations' two owners (10),
   `agreement.py` height, drag moment (15), re-run message order (16), arm comparison and audit leftovers (17). Gone
   with the saddle: 0.85 limit, M4 minimum, washers, deck, boss under the base, nylon for Group 1 only, load tests of
   bolts. The 0.85 limit was for a joint without an example; the tab check uses 1.0 (ruling 11).
3. **Fixed on the way.** `best_pod` could not learn the wrap's width, as sizing knows no wrap: `WingJoint` in
   `BuiltMass`. The wrap's growth would have vanished from the report and the critic: `contents_pod_width_m`. A balanced
   station without a kit would have ended g1_hand's search: 13b's retry looks at the kit too. A longer pod is the wrong
   cure for the EPP design: 13b says so and Task 14 cures it. The comparison's tab ratios counted a former that can't be
   relied on: Task 7b doesn't. The former over the battery would have carried the wing with its middle cut out: ruling
   13.
4. **Type consistency.** `JointCase`, `TabGeometry` (7b) in 8b, 15; `WingJoint` (8a) in 9, 13a; `KitPod` (9) in 13a,
   13b; `WingBoxOffSection` (8b) in 9, 13b; `Hatch` (8c) in 11, 15; `flat_design` (8b) in 9-11, 16; `TailBoomRefusal`,
   `TAIL_ARM_CHORDS_KEY` (12) in 14.
5. **Left open, on purpose.** The balance figures are by hand. The formers' glue to the shell, a former's strip beside
   an opening and the shell round a hatch have no check; the build sheet says so. OpenVSP gives g1_hand no solid until
   the boom merge proves it does.

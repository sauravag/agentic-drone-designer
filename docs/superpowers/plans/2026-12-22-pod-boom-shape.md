# Slimmer Pod and Longer Boom Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A flat-sided pod with rounded corners sized from its contents, the wing in a bolted saddle on top, and a tail
arm of 4.5 wing chords, for both pod-and-boom layouts, through sizing, CAD, kit, simulator, report and UI.

**Architecture:** One immutable `PodShape` (width, height, corner radius, length, profile) replaces every "pod diameter"
and first describes today's round pod exactly. The flat pod, saddle, kit search, foam blocks, packing and boom choice are
then built and tested on explicitly flat pods while the app still designs round ones. One task (13) switches sizing over.
Data flows one way inside a sizing pass: pack → contents → pod → mass and drag; the kit only verifies and widens the pod.

**Tech Stack:** Python 3.11 (Docker) / 3.12 (host), pydantic, build123d, aerosandbox 4.2.10, OpenVSP 3.56 (Docker),
JSBSim, ArduPlane SITL (Docker), pytest; Streamlit UI, FastAPI + TypeScript web UI.

**Spec:** `docs/superpowers/specs/2026-12-22-pod-boom-shape-design.md` (approach C approved 2026-12-22), with
`docs/images/pod-boom-proposal.png`.

## Global Constraints

- Tail arm = 4.5 wing chords by default. The pod's sizes come from its contents with today's clearances and wood margins.
- Never invent a figure. A new constant has a dated primary source in a `*_BASIS` string, or says "stand-in" there.
- **Tasks 1-12 change no design**: the goldens and pinned masses stay as they are. A moved golden before Task 13 is a bug.
- From Task 13 to Task 16, append each legitimately moved test (id, task, one-line cause) to
  `docs/superpowers/plans/2026-12-22-pod-boom-shape-notes.md`, "Expected moves", and leave it for Task 17, the ONE
  re-baseline. Any other failure is a bug in the task.
- No new design-loop lever: the critic and the LLM gain no knob. Non-convergence is reported honestly. Gust and flutter
  limits do not change. Recovery times are reported, not gated. EPP designs are hand-launched only. No moulded foam.
- The LLM never does the maths. FPV code and FPV goldens do not change.
- No Python 3.12-only syntax. Files stay under 800 lines, `src/ui` modules under 400.
- Tests first. Frozen dataclasses, type hints, no mutation, no swallowed errors.
- `HOST <files>` = `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables /Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`
- `DOCKER <files>` = `docker run --rm --user root -v "$PWD":/app -w /app isr-forge:latest sh -c 'pip install -q --root-user-action=ignore "fastapi>=0.115" "httpx>=0.27" && runuser -u forge -- env PATH="$PATH" python -m pytest -q -p no:cacheprovider <files>'`
- `GOLDENS` = `HOST tests/test_layout_golden.py tests/test_fpv_isolation.py tests/test_fpv_golden.py tests/test_as_built_closure.py tests/test_reference_agreement.py`
- Commits: `<type>: <description>`, ending with `Co-Authored-By: WOZCODE <contact@withwoz.com>` and
  `Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G`.

## Review Focus

1. **An old run saved with a round pod**: it opens, shows its old sizes, and its flight model puts the lift rotors where
   they were (Tasks 1, 2, 15).
2. **A tall camera on a hand-launched aircraft**: it must not become the first thing to hit the ground (Task 11).
3. **An internal payload wider or taller than the battery**: the pod grows in that dimension only, and says why (Tasks 5,
   9, 15).
4. **A long boom that lets the tail hit the ground** at rotation, or at belly landing: the gear is taller, or the arm is
   shorter, with the reason reported (Tasks 12, 14).
5. **Custom tube or sheet stock**, where a socket is fatter than the seat allows or no tube carries the boom: a readable
   refusal, never a traceback or an overlap (Tasks 6, 8, 12).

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
- **OpenVSP 3.56 spike** (117×95×650 mm rounded-rectangle pod, 194 mm root sd7037 wing, tail boom). Wing chord line 0 to
  12 mm below the pod's top: one valid solid. 4, 8 and 12 mm above it: two valid solids. A separate fairing body between
  them gave no solid at one of four heights. So the wing stands clear of the pod with no fairing body.
- build123d fuses two separate plain boxes correctly, but not two of OpenVSP's surfaces: the fuse left an invalid face on
  the pod and lost about 0.7 % of its volume (Task 3). The OML loader (`aero_cad/oml.py`) fuses only solids that overlap.
- Section parameters in OpenVSP: `RoundedRect_Width`, `RoundedRect_Height`, `RoundRectXSec_Radius`.

## Decisions this plan makes

1. **Saddle.** The wing-box plates move out of the pod into a removable box: plates `WM-L/R`, end frames `SF-1/2`, base
   `SB-1`. Four vertical nylon bolts clamp it to a ply deck `DK-1` in the pod's top. The heads are reached from above with
   the wings off, and the nuts are captive under the deck. No load path relies on glue alone. Shear tabs on the end
   frames take the loads along and across the pod (coordinator's ruling, 2026-12-23), so the bolts see tension only.
2. **Saddle width = pod width.** The centreline overwrap and spar insertion can therefore still widen the pod, as today.
   The report keeps saying so.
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
9. **Not modelled, and stated in the report**: the drag of the exposed saddle box, and the wing-position part of dihedral
   effect (VSPAERO's lift set excludes the pod, as today).

## Open question for the user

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
- `tools/sizing/wing_seat.py` — wing height and joint station for a pod.
- `tools/fabrication/formers.py`, `crutch.py` — moved out of `fuselage_parts.py` (800 lines, at the limit).
- `tools/fabrication/saddle_checks.py`, `saddle.py` — saddle loads and checks; saddle parts.
- `tools/fabrication/boom_choice.py` — tail-boom tube choice.
- `tools/as_built/tail_arm.py` — the arm-shortening search.

New elsewhere: `tests/pod_fixtures.py`; `tests/test_{pod_shape,pod_record,pod_contents,wing_seat,saddle_checks,saddle_parts,flat_pod_kit,kit_pod_flat,flat_foam_blocks,flat_packing,boom_choice,tail_arm,pod_switch,pod_length_retry,old_round_runs}.py`,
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
    sheet 3 + the deeper of the M5 nut 4 and its plate 3 + the bolt's end past the nut 2 = 9.0 mm;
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

### Task 6: The wing's seat

**Files:**
- Create: `src/tools/sizing/wing_seat.py`
- Modify: `src/tools/aero_cad/layout.py:204-211,284-300`, `src/tools/fabrication/spar_choice.py:115-122`, `epp_kit.py:76-79`,
  `src/tools/sizing/epp_mass.py:131-160`, `src/agent/nodes.py:52,205`, `src/tools/sizing/errors.py`,
  `src/tools/structures/spar_tube.py` (pre-flight H5)
- Test: `tests/test_wing_seat.py`

**Interfaces:**
- Consumes: `PodShape`.
- Produces: `SADDLE_BASE_M = 0.003`; `SOCKET_OD_STEP_MAX_M = 0.004` (the largest OD step from a root tube to its socket in
  the default stock, pinned by a test); `wing_z_root_m(pod, root_thickness_m, camber_z_m) -> float`;
  `wing_joint_y_m(section: PodSection, pod: PodShape) -> float`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_round_pod_keeps_todays_wing_height_and_joint():
    pod = PodShape.round_pod(0.2, 1.0)
    assert wing_z_root_m(pod, 0.018, 0.005) == 0.25 * 0.2
    assert wing_joint_y_m(pod.section_at(0.5), pod) == math.sqrt(0.1**2 - 0.05**2)

def test_a_flat_pod_carries_the_socket_above_its_top():
    pod = PodShape.flat(0.116, 0.097, 0.68)
    # axis = top 48.5 + base 3 + web 2 + half of (18 + 4) = 64.5 mm; the chord line is 5 mm of camber below it
    assert wing_z_root_m(pod, 0.018, 0.005) == pytest.approx(0.0595)
    assert wing_joint_y_m(pod.section_at(0.3), pod) == pytest.approx(0.058)

def test_the_socket_step_covers_the_default_stock(): ...   # every root's pick_socket OD - root OD <= SOCKET_OD_STEP_MAX_M
def test_lift_rotors_keep_their_clearance_from_the_flat_sides(): ...
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement**; the `WING_Z_FRACTION` / `joint_y_m` pairs become calls to these two
  functions. `epp_mass.pod_diameter_for_joint_m` goes: the spar refusal carries the width of its pod
  (`SparTubeError.pod_width_m`, H5), because no pod is at hand where sizing failed.
- [ ] **Step 4: Run** the new tests, `GOLDENS`, `HOST tests/test_epp_sizing.py tests/test_min_pod_width.py tests/test_wing_capacity_gate.py` — PASS.
- [ ] **Step 5: Commit** `refactor: one rule for where the wing meets the pod`

### Task 7: Saddle loads and strength checks

**Files:**
- Create: `src/tools/fabrication/saddle_checks.py`
- Modify: `src/tools/fabrication/load_case_basis.py` (three sources, `figures()`), `yaw_inertia.py` (`wing_shares`), the
  sources note (section "Saddle")
- Test: `tests/test_saddle_checks.py`, `tests/test_saddle_layout.py`

**Interfaces:**
- Consumes: `PlateLoads`, `SparPlan.centre_moment_nm`, `root_torque_nm` (`tubes.py`), `BoltSize` (`bolt_stock.py`),
  `PA66_COND_YIELD_PA`, `PLY_TENSILE_ALLOW_PA`.
- Produces:
  - `UNSYMMETRICAL_WING_LOAD_FRACTION = 0.75` in `load_case_basis.py`. Basis: 14 CFR 23.349(a)(2), 1-1-11 edition
    (historical, govinfo CFR-2011-title14-vol1-sec23-349, read 2026-12-23): "100 percent of the semispan wing airload acts
    on one side of the airplane and 75 percent of this load acts on the other side". US rule text; the CS-VLA 349 text
    could not be retrieved.
  - `PLY_ROLLING_SHEAR_ALLOW_PA` = 540 psi (ANC-18 tables 2-12 and 2-6) and `GROUND_FRICTION_COEFFICIENT = 0.5`
    (14 CFR 23.561(c)(3)(ii)), also in `load_case_basis.py`
  - `PLY_COMPRESSION_ALLOW_PA`, `PLY_FACE_CRUSH_ALLOW_PA` (1,380 psi) and the deck's bending figures along the grain, all ANC-18
  - `SaddleCase(name, lift_n, pitch_nm, roll_nm, fore_aft_n=0, side_n=0, yaw_nm=0)`;
    `saddle_cases(sizing, layout, spar, settings) -> tuple[SaddleCase, ...]`; `bolt_tension_n(case, geometry) -> float`
  - `SaddleGeometry`: everything Task 8 draws. Frame gap, bolt spacing and size, side plates' spacing, frame depth, deck
    thickness and grain, deck tab width, the former's head and post, shear tab width; `depth_below_top_m`
  - `RATIO_LIMIT = 0.85` and `SADDLE_BOLTS = (M4, M5)` (rulings, 2026-12-23: the joint has no known example; nylon weakens when
    hot); `NOT_CHECKED`, the list for the build sheet and the report
  - `SaddleCheck(name, ratio, case, load_n, load_on)`; `saddle_checks(geometry, cases, settings) -> tuple[SaddleCheck, ...]`;
    `bolts_without_shear_tabs(geometry, cases, settings) -> SaddleCheck`, reported and never gated
  - `SaddleSeat(section, headroom_m)`; `choose_saddle(frame_gap_m, seat, cases, settings) -> SaddleGeometry`: the thinnest
    deck, then the smallest bolt, with the bolt spacing that leaves most to spare, and all parts side by side across the pod;
    else `SaddleRefusal(KitUnavailable, cause="saddle")` naming the check, the case, its load and the pod width that would do
  - `design_saddle(sizing, layout, spar, settings) -> SaddleGeometry`: the one call Task 8 needs. Refuses Group 2 (ruling,
    2026-12-23) and a saddle that leaves the pod's full section, by its place
  - For drawing: `saddle_frames_m`, `saddle_band_m(frames_m, settings)`, `pair_half_thickness_m`, `bolt_to_former_m(bolt,
    settings)`, `nut_ring_diameter_m(bolt)`, `FRAME_SLITS_M`; `LARGE_WASHERS` (ISO 7093-1, steel) in `bolt_stock.py`

- [ ] **Step 1: Write the failing tests**

```python
def test_bolt_tension_by_hand():
    g = SaddleGeometry(frame_gap_m=0.120, bolt_span_m=0.080, bolt=M4, ...)
    # fore frame 200/2 + 6/0.120 = 150 N, two bolts: 75 N; roll 5/(2 x 0.080) = 31.25 N
    assert bolt_tension_n(SaddleCase("x", 200.0, 6.0, 5.0), g) == pytest.approx(106.25)

def test_m4_carries_that_load():
    ratios = {c.name: c.ratio for c in saddle_checks(g, (case,), DEFAULT_FABRICATION)}
    assert ratios["bolt tension"] == pytest.approx(106.25 / 273.8, rel=1e-3)   # 7.750 mm2 x 53 MPa / 1.5
    assert ratios["frame bearing under the washer"] == pytest.approx(106.25 / 509.2, rel=1e-3)  # 50.92 mm2 x 10 MPa

def test_the_cases_are_lift_download_unsymmetrical_and_hover(): ...  # and the shear cases
def test_one_shear_tab_carries_the_whole_fore_and_aft_load(): ...
def test_the_end_frames_bending_by_hand(): ...
def test_everything_across_the_pod_fits_together(): ...  # g1, g1_vtail, g1_epp_hand, g1_hand
def test_every_ratio_keeps_the_margin_an_unproven_joint_needs(): ...
def test_the_bolts_alone_by_hand(): ...
def test_unsymmetrical_lift_rolls_the_saddle_by_a_quarter_of_the_centre_moment(): ...
def test_a_refusal_names_the_check_the_case_and_its_own_load(): ...
def test_a_pod_too_narrow_says_what_width_would_do(): ...
@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan])
def test_non_physical_spans_are_refused(bad): ...
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** Loads:
  - Lift = both wings' `shear_n` (it already covers manoeuvre, gust and hover); download = 2 × `down_n`.
  - Pitch = both wings' root torque, plus lift × its offset from mid-saddle.
  - Roll = (1 − 0.75) × centre moment. In hover: one rotor out with three at full thrust, full roll and full pitch command,
    from the rotors' positions.
  - Along the pod: the lift's forward lean at the stall (drag points the other way and is smaller); for EPP designs, the
    wing's inertia in the belly landing the foam checks already use, with friction. Across: the tail's side load shared by
    inertia, with its yaw. A wingtip touching first is a labelled stand-in. No kit design has a cruise motor on its wing.
  - One shear tab takes all of the fore-and-aft load; sideways load and yaw go on one frame's two tabs.
  - Fore frame = lift/2 + pitch/gap. Download is carried by contact of frames on deck, so its bolts see pitch and roll only.

  **Layout** (fix round 1). Each end frame is two 3 mm sheets with the bolts between them, 4.5 mm (M4) or 6 mm (M5) apart on
  plywood spacers: one 3 mm sheet would be cut in two by its own bolt. Washers bear on both sheets' edges. The deck is one to
  three 3 mm sheets glued. A large steel washer lies between nut and deck; a plywood ring holds both. One 30 mm shear tab in
  the foot of each sheet. A deck tab centred on each bolt in each former, whose near face stands 5.45 mm (M4) or 6.2 mm
  (M5) from the bolt.

  Checks, each at its allowable / `safety_factor`, and at most 0.85. T: the bolt's tension; P: a side plate's pull; a: bolt to
  the former's middle; b: the deck tab's width, no more than the washer's + 2a; t: a sheet; D: the deck. Shear is the peak,
  1.5 times the average.

  | Check | Stress | Allowable |
  |---|---|---|
  | bolt tension | T / thread root area | `PA66_COND_YIELD_PA`, 53 MPa |
  | frame bearing under the washer | T / washer's area on the two sheets | `ply_bearing_allow_pa` |
  | frame bending | 6 P (half the plates' less half the bolts' spacing) / (2t × depth²) | the lower of `PLY_TENSILE_ALLOW_PA` and `PLY_COMPRESSION_ALLOW_PA` |
  | frame shear | 1.5 P / (2t × depth) | `ply_shear_allow_pa` |
  | deck crushing under the nut's washer | T / (washer less hole) | `PLY_FACE_CRUSH_ALLOW_PA`, 9.51 MPa |
  | nut-washer punch-through | 1.5 T / (π × washer × D) | `PLY_ROLLING_SHEAR_ALLOW_PA`, 3.72 MPa |
  | deck bending | 6 T a / ((b − hole) D²) | along the grain: 40.1 MPa at the limit load, 79.8 MPa at rupture |
  | deck tabs in the formers | 1.5 T / (b D) | `PLY_ROLLING_SHEAR_ALLOW_PA` |
  | former over the deck's tabs | 6 (T × tab / 8) / (t × head²) | as frame bending |
  | former beside the deck's tabs | (T / 2) / (t × post) | `PLY_TENSILE_ALLOW_PA` |
  | shear-tab bearing | the larger of X / (width × D) and Y / (2t × D) | `ply_bearing_allow_pa` |
  | shear-tab shear | 1.5 X / (width × t), and 1.5 Y / (2 width × t), added | rolling shear for X, panel shear for Y |

  `NOT_CHECKED` lists the rest; the build sheet and the report print it (Tasks 8 and 15).
- [ ] **Step 4: Run** `HOST tests/test_saddle_checks.py tests/test_saddle_layout.py tests/test_fabrication_retention.py` — PASS.
- [ ] **Step 5: Commit** `feat: wing saddle loads and strength checks`

### Task 8: Saddle parts and the kit on a flat pod

**Files:**
- Create: `src/tools/fabrication/saddle.py`, `tests/pod_fixtures.py`
- Modify: `src/tools/fabrication/fuselage_parts.py` (stations, dispatch), `build_kit.py:571-584,667-724`,
  `kit_structure.py:23`, `pin_station.py:213-243`, `overwrap.py` (text), `src/tools/as_built/ledger.py`,
  `kit_export.py:78-105`, `kit_labels.py`
- Test: `tests/test_saddle_parts.py`, `tests/test_flat_pod_kit.py`

**Interfaces:**
- Consumes: Tasks 4, 6, 7.
- Produces: `saddle_parts(layout, spar, settings, loads, cases) -> tuple[KitPart, ...]` with labels `WM-L`, `WM-R`,
  `SF-1a/b`, `SF-2a/b` (two sheets each) with their spacers, `SB-1`, `DK-1a/b/c` (its sheets), `NP-S1`..`NP-S4` (the rings);
  `pod_ceiling_m(layout, settings) -> float` (the deck's nuts' lowest z); `Kit.saddle: Optional[SaddleGeometry]`.
- Produces for tests: `flat_design(sizing, bom, pod=None) -> SizingOutput` (the sizing with its contents' flat pod) and
  `flat_layout(sizing, bom, station=0.30) -> AircraftLayout`.

- [ ] **Step 1: Write the failing tests** (on `flat_design` of the saved g1 at its lever end, and of the closed
  g1_vtail for a V-tail pusher; not g2_vtail: Group 2 has no saddle, ruling 2026-12-23, so no flat kit has lift booms until
  metal fasteners exist)

```python
def test_a_flat_kit_builds_with_its_saddle(): ...            # every label above present; no WM plate below the pod's top
def test_the_wing_box_no_longer_crosses_the_pod(): ...       # no saddle solid's z_min below height/2 except DK-1, NP-S*
def test_saddle_parts_do_not_overlap_each_other_or_the_pod(): ...   # pairwise common volume <= 1e-10 m3 outside slots
def test_plates_reach_the_frames_through_closed_slots(): ...
def test_the_shear_tabs_fill_their_slots_in_the_deck(): ...           # width, count and full depth as `SaddleGeometry` says
@pytest.mark.parametrize("case", ["g1", "g1_vtail", "g1_hand", "g1_epp_hand"])   # 111, 116, 122 and 110 mm wide
def test_real_plates_build_at_the_pods_width(case): ...
    # Proves the widths the user was shown: Task 7 found them with the old wing box patched out. Real solids: pin and bolt
    # holes with their edge distances, washer seats, no collision with a former or the overwrap, frames no deeper than the
    # wing leaves, the wrap between the plates, and every web at least MIN_WEB_M
def test_bolt_heads_are_reached_from_above_with_the_wings_off(): ...  # a washer-wide column above each head is clear
def test_a_saddle_off_the_full_section_is_refused_readably(): ...     # wing station 0.10
def test_a_socket_fatter_than_the_seat_is_refused_readably(): ...     # Review Focus 5: custom stock with an 8 mm OD step
def test_saddle_parts_are_booked_as_fuselage_mass(): ...
def test_the_build_sheet_says_how_to_bolt_the_saddle_down(): ...
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
  - Plates keep today's socket, pin and wing-bolt holes, bosses and doublers (`fuselage_parts.py:389-565`), on the seat's
    axis. Their end tabs sit in closed slots of `SF-1/2`. The outer face is at the joint, since no cover is outside it.
  - `SB-1` joins the side plates between the end frames and is open under the overwrap; the frames stand on the deck itself.
    `DK-1` replaces the top cover between two pod formers placed just outside the saddle, tabbed into both in closed slots.
  - The saddle is `design_saddle`'s: draw `SaddleGeometry`, nothing else. `DK-1` is `deck_thickness_m` thick, of 3 mm sheets
    glued with their face grain along the pod. Its DXF carries a grain arrow; the build sheet states the grain, the glue and
    the eight steel ISO 7093-1 washers.
  - `SF-1` and `SF-2` are two sheets each, held `FRAME_SLITS_M` apart by plywood spacers that also hold the bolts sideways. A
    notch open at the top leaves `frame_depth_m` of wood under each washer. Needed at station 0.30: 15.0 (g1), 15.5
    (g1_vtail), 19.5 (g1_epp_hand) and 24.5 mm (g1_hand), in any grain. The wing leaves 16.2, 16.7, 22.3 and 25.6 mm.
  - Each sheet has one shear tab in the middle of its foot, through the full thickness of the deck in a closed slot.
  - The formers' near faces stand `bolt_to_former_m` from the bolts. They rise `former_head_m` above the deck (9.5 to 16 mm),
    beside the end frames, with `former_post_m` of wood outside the slots, and are notched below the deck for the nut rings.
  - Under the deck: washer, then nut, in a ring `nut_ring_diameter_m` across (a 1.5 mm layer round the washer, a 3 mm one with
    the nut's hexagon). `depth_below_top_m` is 12.2 (M4), 13.0 (M5) and 16.0 mm (M5 on a 9 mm deck), against the 9.0 mm that
    `KIT_MARGINS.top_m` allows for: `pod_ceiling_m` uses it, and the pod's height grows by the difference where the battery
    lies under the nuts.
  - The spar chain must stop building the round pod's wing box on a flat pod: `wing_box_plate_gap_m`, and
    `fuselage_parts(plates_only=True)` in `spar_choice` and `pin_station`, use the saddle's plates at the pod's sides
    instead (today they refuse every flat pod).
  - **Where the wing may stand.** The saddle has to stand on the full section, which leaves these stations: g1 0.25-0.55,
    g1_vtail 0.25-0.60, g1_epp_hand 0.20-0.40, g1_hand 0.15-0.30. The hand-launched pair's aft limit comes from the frame gap
    (173 and 236 mm), which `mount_stations` sets as for the old wing box: 10 mm behind the pin at 65 to 70 % of a long root
    chord. The saddle does not need that. Give it its own frame stations: try the pin and the wing bolt further forward
    (`pin_station` takes the aftmost pin that works), or let the side plates run past the aft frame. A shorter gap raises
    the bolts' load, so `design_saddle` decides. Report the stations each design is left with; Task 13's balance needs them.
  - `STRUCTURE_PART_PREFIXES` gains `SB-`, `SF-`, `DK-`, `NP-S`.
  - `build_kit` uses the saddle for a flat pod and today's wing box for a round one until Task 16.
  - Build-sheet notes: bolt the saddle down before fitting the wings; undo four bolts for transport and battery access;
    everything in `saddle_checks.NOT_CHECKED`; the saddle is unproven, so load-test it before flight; what the bolts alone
    hold if the shear tabs fail (`bolts_without_shear_tabs`).
- [ ] **Step 4: Run** the new tests, `HOST tests/test_fabrication_kit.py tests/test_fabrication_fuselage.py tests/test_pin_station.py tests/test_kit_quantities.py`, `GOLDENS` — PASS.
- [ ] **Step 5: Commit** `feat: a bolted wing saddle on a flat-sided kit pod`

### Task 9: The kit pod search in width and height

**Files:**
- Modify: `src/tools/fabrication/kit_pod.py`, `kit_gate.py:80-124`, `src/tools/as_built/pod_growth.py`,
  `src/tools/aero_cad/payload_fit.py`
- Test: `tests/test_kit_pod_flat.py`

**Interfaces:**
- Consumes: Tasks 5, 8.
- Produces: `kit_pod(sizing, bom, settings=DEFAULT_FABRICATION, anchor_m=None, *, fit_overwrap=True) -> PodShape`
  (replaces `kit_fuselage_diameter_m`); `pod_fits_kit(sizing, bom, pod, settings) -> bool`;
  `kit_refusal(sizing, bom, pod, settings, *, fit_overwrap=True)`; `KitUnavailable.grows: Literal["width", "height"]`,
  default `"width"`; `overwrap_free_pod(...) -> PodShape`; `PodSize = PodShape` in `payload_fit.py`.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_search_starts_at_the_contents_pod_and_keeps_it_when_the_kit_builds(): ...
def test_a_wing_joint_refusal_widens_the_pod_and_leaves_its_height(): ...    # OverwrapGap
def test_a_shallow_tail_cone_refusal_makes_the_pod_taller(): ...             # "BM-1: the tail cone is too thin"
def test_growth_stops_at_the_cap_with_the_kits_own_reason(): ...             # MAX_POD_GROWTH, each axis
def test_the_battery_passes_under_the_deck_at_every_wing_station(): ...      # pod_ceiling_m, STRUCTURE_CLEARANCE_M
def test_a_round_sizing_still_searches_a_round_pod(kit_designs): ...         # same diameter as today to 1e-9
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** One search variable at a time: step or bisect the axis the refusal
  names, recompute the other from the contents, keep `POD_GROWTH_STEP`, `MAX_POD_GROWTH` and the 0.5 mm tolerance. The
  pack arrangement and the bay lanes are held during the search, so a widened pod cannot jump to another pick. The kit
  cache is keyed by all four pod numbers. Refusals that mean "too shallow" (boom mounts, crutch reach, firewall) get
  `grows="height"`.
- [ ] **Step 4: Run** the new tests, `GOLDENS`, `HOST tests/test_kit_gate.py tests/test_pod_search_mt11.py tests/test_overwrap_pod_growth.py tests/test_payload_pod_closure.py` — PASS.
- [ ] **Step 5: Commit** `feat: the kit pod search grows width or height, whichever the kit needs`

### Task 10: Belly pad and nose block for a flat pod

**Files:**
- Modify: `src/tools/structures/foam_impact.py:81-135`, `src/tools/aero_cad/belly_landing.py:129-186`,
  `src/tools/fabrication/foam_parts.py:498-505,581-640`, `foam_checks.py:351-419`, `foam_export.py:50-56`,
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
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** The pad is a slab under the flat belly, `BLOCK_WIDTH_FRACTION` of the
  width, never wider than the flat between the corners. Stroke, crush and step rules do not change.
- [ ] **Step 4: Run** the new tests, `HOST tests/test_foam_checks.py tests/test_foam_parts.py tests/test_epp_sizing.py`, `GOLDENS` — PASS.
- [ ] **Step 5: Commit** `feat: belly pad and nose block for a flat-sided pod`

### Task 11: Packing a flat pod

**Files:**
- Modify: `src/tools/aero_cad/placed.py:81-87`, `cad_packer.py:347-379`, `components.py:117-138`,
  `src/tools/electrical/placement.py:290-356`, `src/tools/fabrication/kit_pod.py` (`seat_low`)
- Test: `tests/test_flat_packing.py`

**Interfaces:**
- Consumes: Tasks 3, 5, 8, 9.
- Produces: `chin_payload(bom, layout, hand_launched: bool = False) -> PlacedComponent`; sliders built from
  `SizingOutput.battery_box_m`.

- [ ] **Step 1: Write the failing tests** (synthetic aero and OML from `tests/cad_helpers.py`)

```python
def test_a_tall_camera_hangs_below_a_runway_aircraft(): ...
    # 85x85x129 camera, 111x106x687 pod: top inside the local section; bottom below -height/2
def test_a_hand_launched_camera_stays_flush_with_the_belly(): ...  # Review Focus 2: bottom == -height/2, no foam strike
def test_the_battery_may_slide_under_the_wing(): ...               # wing-station slots include the saddle's x band
@pytest.mark.parametrize("case", ["g1", "g1_vtail", "g2", "g3", "g1_epp_hand"])
def test_a_flat_reference_packs_without_collisions(case): ...      # interference_count == 0 at some scan station
def test_the_gps_mast_stands_on_the_flat_top_clear_of_the_saddle(): ...
def test_inertia_is_positive_and_iyy_grows_with_a_longer_boom(): ...
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** The hanging camera's top sits at the bay-centre section's half-height
  less cover and web. The wing box is now above the ceiling, so it no longer limits the sliders' height. If the GPS finds
  no spot fore or aft of the wing, the station stays infeasible with today's message.
- [ ] **Step 4: Run** the new tests, `HOST tests/test_payload_balance.py tests/test_payload_invariant.py tests/test_avionics_placement.py tests/test_aero_cad_pusher.py`, `GOLDENS` — PASS.
- [ ] **Step 5: Commit** `feat: pack the parts in a flat-sided pod`

### Task 12: Tail arm by chord, tube choice and tail ground clearance

**Files:**
- Create: `src/tools/fabrication/boom_choice.py`
- Modify: `src/tools/sizing/layouts.py:46,94-98,111-136`, `src/schemas/knobs.py`, `src/tools/fabrication/build_kit.py:603-607`,
  `fuselage_parts.py:364-385`, `src/tools/gear.py:40-99`, `src/schemas/state.py` (`tail_arm_chords`, `tail_boom_od_m`,
  `tail_arm_note`, each `exclude_if` None)
- Test: `tests/test_boom_choice.py`, `tests/test_gear.py`

**Interfaces:**
- Consumes: `tail_boom_ratio` (`tail_boom.py:111`), `cantilever_deflection_m`.
- Produces:
  - `TAIL_ARM_CHORDS = 4.5` (basis: the approved design, 2026-12-22; the trial found about 3 to 5 chords nearly
    weight-neutral on the main G1); `tail_arm_by_chord_m(spec, mean_chord_m, chords) -> float`
  - `TAIL_ARM_CHORDS_KEY = "tail_arm_chords"`: rule-only override, default 4.5, bounds (2.0, 6.0), hidden from the LLM and
    the user like `GUST_RATING_KEY`
  - `tail_boom_choice(sizing, layout, settings, tip_mass) -> TubeStock`, or `TailBoomRefusal(KitUnavailable, cause="tail_boom")`
  - `boom_tip_deflection_m(tube, sizing, layout, settings, tip_mass) -> float`
  - `GearInputs.tail_point: Optional[tuple[float, float]] = None` (x, z of the boom end's underside)

- [ ] **Step 1: Write the failing tests**

```python
def test_the_arm_is_four_and_a_half_chords(): assert tail_arm_by_chord_m(spec, 0.146, 4.5) == pytest.approx(0.657)
def test_the_lightest_passing_tube_is_chosen_not_the_largest(): ...
def test_no_passing_tube_names_the_loads_and_the_arm(): ...           # Review Focus 5
def test_a_tube_too_fat_for_the_tail_cone_is_skipped(): ...
def test_gear_clears_the_boom_end_at_rotation():                      # Review Focus 4
    ...  # x_main 0.29, boom end (1.03, -0.011): leg height >= (1.03 - 0.29) * tan(12 deg) + 0.011, within 1 mm
def test_gear_without_a_tail_point_is_unchanged(): ...
def test_the_arm_key_is_not_an_agent_knob(): ...                      # not in agent_schemas.Knob nor the change set
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement**, unused by sizing until Task 13. Gear takes the tallest of base,
  propeller and tail; a boom that just clears is enough, because no sourced margin exists. Runway launches only.
- [ ] **Step 4: Run** the new tests, `HOST tests/test_fabrication_tubes.py tests/test_tail_gust_cases.py tests/test_layouts.py`, `GOLDENS` — PASS.
- [ ] **Step 5: Commit** `feat: tail arm by wing chord, tail-boom tube choice and tail ground clearance`

### Task 13: Switch every design to the new shape

**Files:**
- Modify: `src/tools/sizing/mission_solver.py:245-275,501-537,581-644`, `mass_model.py:147-168,207-285,316-345`,
  `src/tools/as_built/closure.py`, `src/tools/aero_cad/build.py:102-149`, `src/agent/wing_levers.py:396-409`,
  `src/agent/critic.py:469-480`
- Create: `docs/superpowers/plans/2026-12-22-pod-boom-shape-notes.md`
- Test: `tests/test_pod_switch.py`

**Interfaces:**
- Consumes: everything above.
- Produces: every `SizingOutput` carries `pod`, `battery_box_m`, `avionics_lanes` (the packer builds the bay in the lanes
  sizing chose) and `tail_arm_chords`. The old `fuselage_diameter_m` and
  `built_pod_diameter_m` hold the equivalent diameter, so older readers still get a number.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("case", sorted(CASES))
def test_every_reference_is_sized_with_a_flat_pod_and_the_default_arm(case): ...
    # not sized_pod(s).is_round; s.tail_arm_m == pytest.approx(4.5 * s.mean_chord_m) unless s.tail_arm_note is set
def test_the_pod_depends_on_the_contents_not_the_weight(): ...  # one electric pass, one fixed pack, two trial MTOWs: same pod
def test_a_heavier_pack_changes_the_pod_only_through_its_box(): ...
def test_sizing_and_the_kit_agree_on_the_battery_box(): ...     # select_bom's battery dims == sizing.battery_box_m
def test_g1_is_slimmer_than_today(): ...                        # width < 0.162 and length < 0.809
def test_sizing_is_deterministic_and_settles(): ...             # two runs equal; pack passes <= MAX_PACK_PASSES
def test_no_reader_uses_the_old_diameter(): ...                 # src/ has fuselage_diameter_m only in an allow-list
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
  - The contents, the fuel volume, the group and `best_pod`'s two weight rates (shell and drag) are fields of the frozen
    `_Design`: held through one `_converge` and updated outside it, by an outer loop with a pass limit and a tolerance, as
    the airfoil loop does (pre-flight H4). Nothing inside the mass iteration changes the pod, so two equal calls give
    equal results.
  - A pass without a pack takes its contents from `pack_envelope` of the previous pass's energy; a pass with one takes the
    booked pack's arrangements through `best_pod`, with the pack's own box as `default`. Fuel volume is the previous
    pass's. `NoPackArrangementError` must reach the user as a design error (`pipeline.DESIGN_ERRORS`), not a traceback.
  - The pack arrangement and the bay lanes are also held while a kit width search widens the pod (Task 9).
  - Group 1-2 designs use `KIT_MARGINS`, Group 3 uses `SHELL_FIT_FRACTION`. The group is the previous pass's, held once it
    has changed, so a design at the Group 2 line cannot alternate.
  - `fuselage_length_factor` multiplies the contents' length. Below 1 it no longer shortens the pod, because the contents
    would not fit (`pod_for`); it still lowers the weight-based reference that limits the propeller. The LLM's text for the
    knob (`prompts.py:42`) must say so: Task 15 corrects it. `min_pod_diameter_m` is the minimum width.
  - The longer-pod retry of Task 14 is built here (ruling 2026-12-23): the new pods have no spare length, so the battery
    cannot slide and a design may not balance without it. Its files, tests and rules are listed under Task 14.
  - The closure's repeat key uses the pod's width, height and length. `CAD_POD_RERUN_TOL_M` applies to each.
  - Delete `FUSELAGE_LENGTH_COEFF`'s use for geometry (it stays in `prop_reference_diameter_m`) and `TAIL_ARM_FRACTION`.
- [ ] **Step 4: Run** the new tests — PASS. Run the full host suite 7 files at a time. List each legitimately moved test in
  the notes; fix the rest.
- [ ] **Step 5: Record** in the notes, per reference: MTOW, pod W × H × L, arm, pack box, kit or refusal, closure passes,
  before and after. If any reference is heavier than before, say so and why.
- [ ] **Step 6: Commit** `feat: size every design with a flat-sided pod and a 4.5-chord tail arm`

### Task 14: Shorten the arm, lengthen the pod, and say why

**Split (ruling 2026-12-23):** the longer-pod retry (`POD_LENGTH_RETRIES`, `POD_LENGTH_RETRY_CAP`, `pod_length_note`,
`tests/test_pod_length_retry.py`, the `build.py` and `cad_packer.py` edits, and the last three tests of Step 1) is built in
Task 13. Task 14 keeps the shorter arm.

**Files:**
- Create: `src/tools/as_built/tail_arm.py`
- Modify: `src/tools/as_built/closure.py:471-494`, `src/tools/fabrication/foam_checks.py:408-433`,
  `src/tools/aero_cad/build.py:317-358`, `cad_packer.py:726-756`, `src/schemas/state.py` (`CADArtifacts.pod_length_note`)
- Test: `tests/test_tail_arm.py`, `tests/test_pod_length_retry.py`

**Interfaces:**
- Consumes: `TailBoomRefusal`, `TAIL_ARM_CHORDS_KEY`.
- Produces: `ARM_STEP_CHORDS = 0.25`, `ARM_FLOOR_CHORDS = 2.0` (basis: controller's call; the shortest arms built today are
  1.68 and 2.07 chords); `BellyTailStrike(KitUnavailable, cause="belly_tail_strike")`;
  `longest_belly_arm_m(layout, pad_thickness_m) -> float`;
  `close_with_arm(close: Callable[[float], ClosedDesign]) -> ClosedDesign`; `POD_LENGTH_RETRIES = 1`,
  `POD_LENGTH_RETRY_CAP = 1.25`.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_arm_steps_down_until_a_tube_passes(): ...        # a stand-in close() that refuses above 3.6: 3.5, note set
def test_other_refusals_do_not_touch_the_arm(): ...           # wing spar refusal: one close, 4.5 chords
def test_nothing_passing_at_the_floor_keeps_the_default_arm_and_the_refusal(): ...
def test_an_epp_tail_that_would_land_first_shortens_the_arm(): ...    # Review Focus 4: note says "belly landing"
def test_a_design_without_a_kit_keeps_the_default_arm_unchecked(): ...  # Group 3
def test_an_unbalanced_design_gets_one_longer_pod_with_its_reason(): ...
def test_a_balanced_design_never_retries(): ...               # evaluation count unchanged
def test_the_longer_pod_is_what_sizing_flies_after_the_cad_rerun(): ...
```

- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.**
  - For EPP, start at `longest_belly_arm_m` rounded down to the grid, so most designs need one extra closure.
  - Notes read, for example: "tail arm shortened from 4.5 to 2.75 wing chords: a longer boom would touch the ground before
    the belly pad at 5° nose-up (belly landing)".
  - Built-up hand-launched designs have no belly check today. They keep 4.5 chords, and a warning says when the tail would
    touch first.
  - Pod length: when no station balances, or none has a free slot, lengthen by the CG shortfall × total mass / battery
    mass, capped at ×1.25, and search once more. Still unbalanced: the first search's best design stands, and the critic's
    existing `fuselage_length_factor` rule (`critic.py:380-388`) acts as before.
- [ ] **Step 4: Run** the new tests and `HOST tests/test_as_built_closure.py tests/test_cad_rerun.py tests/test_gust_rating.py`;
  add moved pins to the notes.
- [ ] **Step 5: Commit** `feat: shorten the tail arm or lengthen the pod when a check needs it, and report why`

### Task 15: Words, drawings, viewer and old runs

**Files:**
- Modify: `src/ui/presenters.py:187`, `src/ui/electrical_presenters.py:155-170`, `src/ui/field_help.py:56-67`,
  `src/agent/report.py:304-385`, `src/agent/prompts.py:42`, `src/agent/critic.py:74,225-230,382`,
  `src/agent/wing_levers.py`, `src/tools/aero_cad/payload_fit.py:230-288`, `src/tools/as_built/agreement.py:99-107`,
  `src/api/scene_payload.py:107-114`, `src/tools/fabrication/foam_export.py:50-56`, `README.md`,
  `web/src/test/fixtures/*` (via `scripts/dump_web_fixtures.py`)
- Test: `tests/test_old_round_runs.py`, `tests/test_avionics_report.py`, `tests/test_run_folder.py`

**Interfaces:**
- Consumes: `sized_pod`, `built_pod`, `cad_pod`, `tail_arm_note`, `pod_length_note`, `Kit.saddle`.
- Produces: `pod_size_text(pod: PodShape) -> str` in `pod_record.py`: `"111 × 106 × 687 mm (W × H × L)"`, or
  `"162 mm round × 809 mm"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_pod_text_names_width_height_and_length(): ...
def test_the_report_states_arm_tube_deflection_saddle_and_reasons(): ...
    # arm in chords and mm; the tube; "tip deflection ... reported, not gated"; saddle bolts and governing check; both notes
def test_the_report_states_what_is_not_modelled(): ...  # saddle box drag; wing-position dihedral effect; `NOT_CHECKED`
def test_the_pod_growth_line_names_the_dimension_that_grew(): ...   # Review Focus 3

# Review Focus 1: a run folder built in tmp_path from tests/data/flight_control/{g1,g1_vtail,g2,legacy_g1,legacy_g2}
@pytest.mark.parametrize("case", OLD_CASES)
def test_an_old_round_run_reopens_unchanged(case): ...     # load_run_view, report, API detail and scene render; "round" shown
def test_an_old_run_can_be_reflown(case): ...              # build_flight_model equals the stored params golden
def test_an_old_run_edited_and_rerun_gets_the_new_shape(): ...
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** The prompt line (`prompts.py:42`) becomes "longer pod gives internal parts room;
  below 1 the pod gets no shorter, since its contents would not fit" (it no longer lengthens the tail arm). The viewer needs no code change: it draws the exported mesh, so check it by loading a new
  and an old run in both UIs. Grep `src web/src docs/*.md README.md` for "diameter", "D x L" and "D × L" about the pod.
- [ ] **Step 4: Run** the new tests, `HOST tests/test_history.py tests/test_run_folder.py tests/test_not_converged_wording.py`,
  and `npm --prefix web test` — PASS.
- [ ] **Step 5: Commit** `feat: report the pod's shape, saddle and tail arm; old round runs still open`

### Task 16: Retire the round kit

**Files:**
- Modify: `src/tools/fabrication/fuselage_parts.py`, `kit_pod.py`, `build_kit.py`, `foam_parts.py`; `tests/conftest.py`,
  `tests/cad_helpers.py`, `tests/reference_designs.py`, and the kit tests that assert round-pod parts
- Test: the full kit test set

**Interfaces:**
- Consumes: `flat_design` (Task 8).
- Produces: `build_kit` refuses every round pod with `RERUN_HINT`; `saved_kit_design(case)` returns the saved design with
  its contents' flat pod; `saved_round_design(case)` returns it raw, for the reopening tests. The JSON fixtures are not
  edited.

- [ ] **Step 1: List** each test that builds a round kit, and mark it "same rule, flat pod" (convert) or "a rule that no
  longer exists" (delete, with the reason in the notes). No rule loses its test: the notes map each deleted test to the
  saddle or flat-pod test that covers its purpose.
- [ ] **Step 2: Convert the tests** and add `test_rebuilding_an_old_round_kit_asks_for_a_rerun` (the `KitUnavailable` text
  contains "re-run it to build a kit") to `tests/test_old_round_runs.py`. Run them — the new test and those that pin round
  geometry FAIL.
- [ ] **Step 3: Delete the round wing box**, `wing_box_floor_m`'s in-pod floor and the round branches of the kit modules.
  `PodShape.round_pod`, the round seat and the round flight-model path stay, for old runs.
- [ ] **Step 4: Run** every `tests/test_fabrication_*.py`, `test_kit_*.py`, `test_foam_*.py` and
  `test_old_round_runs.py` — PASS except moves listed in the notes. Check no file is over 800 lines.
- [ ] **Step 5: Commit** `refactor: the kit is built on flat-sided pods only`

### Task 17: The one re-baseline, and acceptance

**Files:**
- Modify: `tests/data/golden/propulsion_matching/**` (via `scripts/regenerate_layout_golden.py`),
  `src/tools/sizing/kit_structure.py:31-40`, `tests/test_fpv_isolation.py` (`FIXED_WING_GOLDEN_DIGEST`), every pin the
  notes list, `tests/reference_designs.py` (knobs), `tests/golden.py` (`LAYOUT_FIELDS` gains `pod`; docstring),
  `docs/images/` (new drawing), the notes file

- [ ] **Step 1: Full host suite**, 7 files at a time. Every failure must be in "Expected moves"; fix anything else first.
- [ ] **Step 2: Re-derive `KIT_POD_AREAL_DENSITY_KG_M2`** with `scripts/derive_kit_pod_density.py` until the rounded value
  reproduces itself, as before, and record each iteration.
- [ ] **Step 3: Re-find the test knobs** (`DESIGN_KNOBS`, `LEVER_END_KNOBS`, `KIT_VARIANT_KNOBS`, the EPP gust ratings) with
  the product's own searches, never by hand.
- [ ] **Step 4: Regenerate** on the host, then `vsp_geometry` in Docker. In the notes, one row per moved value: old, new,
  cause (pod from contents / corner drag / saddle / arm / tube choice / gear / density). FPV goldens must not move.
- [ ] **Step 5: Run** the full host suite, the web tests, and the full Docker suite sharded by file — PASS. Record counts.
- [ ] **Step 6: Full-agent acceptance.** For g1, g1_vtail, g2, g2_vtail, g3, g1_hand and g1_epp_hand (also with
  `--max-iterations 20`): `python -m src.main --spec FILE` in the image with the simulated flight on, the LLM provider's
  variables passed by name (`-e NAME`). Record run id, status, iterations, MTOW sized and built, pod, arm with any reason,
  static margin, gates, critic moves and flight results per plant.
- [ ] **Step 7: Say plainly which converge**, beside the 2026-12-21 results: g2_vtail converged; g1, g1_vtail, g3, g1_hand
  and g1_epp_hand did not. g2 was not in that table, so record it as new. A design that got worse is reported as worse. If
  no Group 1 kit design builds its kit, or a reference that converged no longer does, STOP and show the user.
- [ ] **Step 8: Draw** the new shapes to the proposal's scale from the built CAD and compare with the approved drawing. Open
  one run per layout in both UIs, plus one old round run.
- [ ] **Step 9: Commit** `test: re-baseline for the flat-sided pod and longer boom (reasons in notes)`

---

## Self-review

1. **Spec coverage.**
   - Pod from contents and pack arrangement: Tasks 5, 9, 13. Section: 1-4. Wing on top and its strength checks: 6-8.
   - Arm, tube choice and shortening: 12-14. Both layouts, quadplane and both wing materials: 8, 10, 11, 13.
   - Balance and longer pod: 11, 14. Group 3: 5, 13, 14. Camera below the pod: 11, with the open question above.
   - Reference designs look like the drawing: 17. One re-baseline, host, Docker and flight: 17. Old runs: 1, 2, 15.
   - Out of scope and absent: new layouts, moulded foam, changed gust or flutter limits.
2. **Step scan.** Each step names its file, signature and values. The STOP in Task 17 names its trigger.
3. **Type consistency.** `PodShape` / `PodSection` (1) are used in 2-15; `PodContents` / `pod_for` / `best_pod` (5) in 9 and
   13; `SaddleGeometry` (7) in 8 and 15; `flat_design` (8) in 9-11 and 16; `TailBoomRefusal` and `TAIL_ARM_CHORDS_KEY` (12)
   in 14; `kit_pod` (9) replaces `kit_fuselage_diameter_m` in 13.
4. **Review Focus.** Five lines, each with tests in the tasks it names.
5. **Proportion.** Signatures, values, assertions and the checks table; no function bodies.

# EPP Foam Wing and Tail Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a hand-launched Group 1 fixed-wing use bare EPP foam wing and tail panels on the existing carbon spars,
sized, analysed, kitted, checked and output end to end, plus editable hand-launch limits for every hand launch.

**Architecture:** A mission field `wing_material` ("built_up" | "epp") is validated on the requirements and carried
on `SizingOutput` (with the foam densities and hand-launch values sizing used), because the kit, VSPAERO, the flight
model and SITL only see `SizingOutput`. Sizing swaps the wing/tail structural mass for foam volume × density plus a
spar allowance and multiplies wing/tail profile drag by a bare-foam factor. The kit gets a separate EPP path in new
modules (`foam_parts.py`, `foam_checks.py`, `belly_landing.py`, `foam_export.py`) so the built-up path is untouched.

**Tech Stack:** Python 3.11, pydantic v2, build123d (STEP), the project's existing DXF writer, pytest;
OpenVSP/VSPAERO, ArduPilot SITL + JSBSim in Docker for the gate.

**Spec:** `docs/superpowers/specs/2026-11-24-epp-foam-wing-design.md` (all sections, incl. 6.9).

## Global Constraints

- Branch `feat/epp-foam-wing`. Host: `.venv/bin/python -m pytest -q -p no:cacheprovider`. Docker:
  `docker run --rm -v "$PWD":/app -w /app isr-forge:latest python -m pytest -q -p no:cacheprovider`. Warm propeller
  tables first: `.venv/bin/python -m src.tools.propulsion.prop_tables --warm`.
- **Built-up designs must not move**: golden snapshots (tests/golden.py, tests/data/golden/) and reference outputs stay
  byte-identical. New `SizingOutput` keys go into `tests/golden.py` `NEW_SIZING_KEYS` (excluded from snapshots while at
  their defaults); `empty_mass_breakdown` keys unchanged for built_up.
- `wing_material: Literal["built_up", "epp"] = "built_up"`. "epp" only for: fixed wing, launch resolving to "hand",
  layouts `pod_boom_tractor` and `single_boom_vtail_pusher` (`EPP_LAYOUTS`, defined in requirements — requirements
  cannot import build_kit). Error text: "EPP wings are for hand-launched Group 1 fixed-wings".
- Hand-launch limits (every hand launch): `hand_launch_max_mtow_kg` default `HAND_LAUNCH_MAX_MTOW_KG` (9.07), must be
  `0 < x <= 9.07`; `hand_launch_max_stall_speed_ms` default `HAND_LAUNCH_SPEED_MS / HAND_LAUNCH_STALL_MARGIN` (8.33).
  Effective stall cap = min(max_stall_speed_ms, hand-launch cap). SITL throw = `HAND_LAUNCH_STALL_MARGIN × cap`.
- Foam values (estimates, flagged): panel density 45 kg/m³, block density 60 kg/m³ (both in `DesignAssumptions`,
  ruling P1), panel crush 0.21 MPa, block crush 0.30 MPa, shear/bond 0.30 MPa, `epp_max_panel_length_m` 1.0,
  `epp_belly_pad_thickness_m` 0.015, `epp_nose_block_length_m` 0.040 (these six in `FabricationSettings`). Loads use
  safety factor 1.5 and n_limit 4 (existing constants).
- `EPP_SURFACE_DRAG_FACTOR = 1.15` on wing and tail profile drag, in sizing AND the VSPAERO parasite build-up.
- No foam bending or torsion credit, ever. EPP stiffness: step up the tube stock from the strength-sized tube until
  R43 and R44 pass; no D-box on EPP; largest tube failing → no kit with the reason. Built-up path unchanged.
- Belly landing (controller's calls, flagged): sink 1.5 m/s at MTOW, stroke 50 % of pad thickness, 5° nose-up;
  nose-in at the stall speed, stroke 50 % of block length.
- Every failure takes the readable "no kit" path naming the part and the check; no raw exceptions.
- Plan-level rulings: (P1) foam densities live in `DesignAssumptions` (sizing must see them; spec 6.3 put them in
  fabrication settings) and are copied onto `SizingOutput` so the kit uses exactly what sizing used; (P2) the foam
  crush and bond checks are new checks — the code has no plywood bearing check on rib spar holes to replace (root-rib
  pin/socket checks R27/R31-R33 stay); (P3) the belly-landing geometry is new (today only the prop tip vs belly line).
- Files ≤ 800 lines, functions < 50 lines, type hints, frozen models, named constants. `fuselage_parts.py` (797
  lines) must not grow. Commits end with:
  `Co-Authored-By: WOZCODE <contact@withwoz.com>` and
  `Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G`.

## Review Focus

1. EPP asked for a runway/quadplane/non-hand launch, a Group 2+ mass, or a layout without built kit parts → readable
   validation error, UI select disabled. Pinned in Task 1.
2. Hand-launch mass limit edited above 9.07 kg → rejected; edited below what the mission sizes to → readable sizing
   failure naming both masses. Pinned in Tasks 1 and 2.
3. Largest stock tube still fails R43/R44 for an EPP wing → readable no-kit naming the check. Pinned in Task 3.
4. Belly landing where the turret, propeller or tail strikes before the pad → readable refusal naming what strikes.
   Pinned in Task 5.
5. Saved records (requirements, SizingOutput, assumptions, fabrication settings) without the new fields still load
   and re-run unchanged. Pinned in Task 1.

---

### Task 1: Requirements, hand-launch limits, plumbing, UI

**Files:**
- Modify: `src/schemas/requirements.py` (fields, `EPP_LAYOUTS`, validator), `src/schemas/state.py` (`SizingOutput`
  fields), `src/schemas/assumptions.py` (foam densities), `src/tools/sizing/topology.py` (helper),
  `src/tools/sizing/mission_solver.py` (effective stall cap, MTOW check, copy fields to `SizingOutput`),
  `src/tools/flight_control/flight_model.py` + `sitl_bridge.py` (throw speed), `src/schemas/changes.py`,
  the requirements parser + parse summary in `src/agent/`, `src/ui/` (Wing material select, hand-launch inputs),
  `tests/golden.py` (`NEW_SIZING_KEYS`)
- Test: `tests/test_epp_requirements.py`, `tests/test_ui_requirements.py`, `tests/test_schemas.py`

**Interfaces:**
- Produces: `OperationalRequirements.wing_material`, `.hand_launch_max_mtow_kg: Optional[float] = None`,
  `.hand_launch_max_stall_speed_ms: Optional[float] = None` (None = the default constants);
  `topology.hand_launch_limits(req) -> HandLaunchLimits(max_mtow_kg: float, max_stall_speed_ms: float,
  throw_speed_ms: float)`; `SizingOutput.wing_material = "built_up"`, `.hand_launch_throw_speed_ms:
  Optional[float] = None`, `.epp_panel_density_kg_m3: Optional[float] = None`,
  `.epp_block_density_kg_m3: Optional[float] = None`; `DesignAssumptions.epp_panel_density_kg_m3 = 45.0`,
  `.epp_block_density_kg_m3 = 60.0`; `FlightModel.throw_speed_ms`.

- [ ] **Step 1: Write the failing tests**

```python
def test_epp_requires_hand_launched_fixed_wing():        # runway / quadplane -> ValueError match "hand-launched Group 1"
def test_epp_rejected_on_layouts_without_kit_parts():    # e.g. twin-boom -> ValueError
def test_hand_launch_mtow_limit_bounds():                # 9.5 -> ValueError; 0 -> ValueError; 7.0 ok
def test_default_limits_equal_todays_constants():        # hand_launch_limits(G1_HAND_LAUNCH) == (9.07, 8.33, 10.0) approx
def test_effective_stall_cap_is_the_lower_one():
def test_sizing_failure_names_both_masses_when_over_the_edited_limit():
def test_sitl_throw_speed_follows_the_stall_cap():       # cap 7.0 -> throw 8.4
def test_parser_maps_epp_and_foam_wing():                # "EPP wing", "foam wing" -> wing_material "epp"
def test_wing_material_select_disabled_unless_hand_and_built_layout():
def test_legacy_records_without_new_fields_load():       # requirements, SizingOutput, assumptions JSON from master
def test_built_up_goldens_unchanged():                   # existing golden test passes untouched
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_epp_requirements.py -q` — Expected: FAIL.
- [ ] **Step 3: Implement.** Replace every use of `HAND_LAUNCH_MAX_MTOW_KG` / the derived stall cap / `HAND_LAUNCH_SPEED_MS`
  in sizing and SITL with `hand_launch_limits(req)` (SITL reads `sizing.hand_launch_throw_speed_ms`, falling back to
  the constant for legacy records). Add the new keys to `NEW_SIZING_KEYS`.
- [ ] **Step 4: Run** the new tests plus `tests/test_layout_golden.py tests/test_sizing.py tests/test_schemas.py` — PASS.
- [ ] **Step 5: Commit** `feat: wing_material choice and editable hand-launch limits`.

### Task 2: Sizing — foam mass and bare-foam drag

**Files:**
- Create: `src/tools/sizing/epp_mass.py`
- Modify: `src/tools/sizing/mass_model.py` (wing/tail structure branch), `src/tools/sizing/mission_solver.py`
  (profile_cd × factor at ~195-197), `src/tools/aero_cad/openvsp_builder.py` (wing/tail CD0 × factor in the parasite
  build-up ~351-376), `src/tools/sizing/aero_model.py` (`EPP_SURFACE_DRAG_FACTOR`)
- Test: `tests/test_epp_sizing.py`

**Interfaces:**
- Consumes: Task 1 fields.
- Produces: `epp_surface_mass_kg(area_m2: float, mean_chord_m: float, thickness_ratio: float, density_kg_m3: float)
  -> float` (≈ 0.68 × t/c × chord × area × density, research 6.1); `epp_spar_allowance_kg(span_m: float,
  mtow_kg: float) -> float` (builder's choice, must agree with the kit within `MASS_CONVERGENCE_TOLERANCE`);
  `surface_drag_factor(wing_material: str) -> float` (1.15 for "epp", 1.0 otherwise).

- [ ] **Step 1: Write the failing tests**

```python
def test_epp_wing_mass_is_foam_volume_times_density():
def test_epp_mass_breakdown_has_no_film_rib_or_dbox_share():
def test_drag_factor_multiplies_wing_and_tail_profile_drag_in_sizing():
def test_drag_factor_applied_in_vspaero_parasite_build_up():  # same CD0 ratio on wing and tail components
def test_ld_gate_compares_like_with_like_for_epp():           # same-CL gate within ±15 % for G1_EPP_HAND
def test_built_up_sizing_unchanged():                          # G1 / G1_HAND bit-identical
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** new tests + `tests/test_sizing.py tests/test_aero_cad.py`
  — PASS. **Step 5: Commit** `feat: EPP foam mass and bare-foam drag in sizing and VSPAERO`.

### Task 3: Kit — EPP spar stiffness step

**Files:**
- Modify: `src/tools/fabrication/build_kit.py` (`stiffened_spar_plan` ~427-443: EPP branch), `src/tools/fabrication/
  tubes.py` (a next-size helper on the stock list; a `usable_depth_m` variant without the 2 mm wood web for a foam
  channel)
- Test: `tests/test_epp_stiffness.py`

**Interfaces:**
- Produces: `epp_stiffened_spar(spar: SparPlan, ...) -> SparPlan` — from the R24-R25 strength-sized tube, step up the
  stock until R43 (tip deflection ≤ 5 % semi-span at 1 g) and R44 (aileron reversal > 1.15 × V_NE) pass with the tube
  alone; `KitUnavailable("EPP wing: no stock tube passes <R43|R44> …")` when the largest fails.

- [ ] **Step 1: Write the failing tests**

```python
def test_epp_steps_up_until_stiffness_passes():          # chosen OD >= strength OD; R43 and R44 pass, no D-box
def test_epp_never_uses_the_dbox():
def test_epp_largest_tube_failing_is_a_readable_no_kit():
def test_built_up_spar_plan_unchanged():
```

- [ ] **Step 2: Run** — FAIL. **Steps 3-4:** implement, PASS (+ `tests/test_wing_stiffness.py tests/test_fabrication_tubes.py`).
- [ ] **Step 5: Commit** `feat: EPP spar stiffness step-up`.

### Task 4: Kit — foam panels, control surfaces, blocks

**Files:**
- Create: `src/tools/fabrication/foam_parts.py`
- Modify: `src/tools/fabrication/build_kit.py` (EPP branch: no ribs/stringers/LE/TE/film/D-box on foam surfaces; keep
  the plywood root rib and V-tail root block VR-1), `src/tools/fabrication/kit_mass.py` (foam parts from solid volume
  × density)
- Test: `tests/test_foam_parts.py`

**Interfaces:**
- Produces: `FoamPart` (frozen: `label`, `kind: Literal["panel","control_surface","nose_block","belly_pad"]`,
  `solid: bd.Solid`, `density_kg_m3`, `root_profile`, `tip_profile`, `span_m`, `root_chord_m`, `tip_chord_m`,
  `channel_od_m`); `foam_panels(...) -> tuple[FoamPart, ...]` — one core per wing half split into equal segments
  ≤ `epp_max_panel_length_m`, spar channel at the spar station sized to tube OD + glue clearance, servo pockets,
  control surfaces cut at the hinge line (`AILERON_HINGE_FRACTION`, `TAIL_HINGE_FRACTION`); `foam_blocks(...)` —
  nose block (pusher: conformal pod nose ahead of the gimbal bay; tractor: chin bumper under the motor mount) and
  belly pad (gimbal bay aft to the wing TE, `epp_belly_pad_thickness_m`).

- [ ] **Step 1: Write the failing tests**

```python
def test_panels_split_into_equal_segments_no_longer_than_limit():   # 1.4 m half -> 2 x 0.7 m
def test_spar_channel_matches_tube_od_plus_clearance():
def test_control_surfaces_cut_at_hinge_line():
def test_no_ribs_stringers_film_or_dbox_on_epp_surfaces():
def test_root_rib_and_vtail_root_block_kept():
def test_foam_mass_is_solid_volume_times_density():
def test_kit_mass_agrees_with_sizing_within_tolerance():            # G1_EPP_HAND, MASS_CONVERGENCE_TOLERANCE
def test_pusher_and_tractor_nose_block_placement():
```

- [ ] **Step 2: Run** — FAIL. **Steps 3-4:** implement, PASS (+ `tests/test_fabrication_kit.py`).
- [ ] **Step 5: Commit** `feat: EPP foam panels, control surfaces and blocks in the kit`.

### Task 5: Foam checks and belly landing

**Files:**
- Create: `src/tools/fabrication/foam_checks.py`, `src/tools/aero_cad/belly_landing.py`
- Modify: `src/tools/fabrication/build_kit.py` (run the checks on the EPP path), `src/tools/aero_cad/clearance.py`
  (an EPP tractor always carries the folding-prop requirement; a folded prop counts as clear)
- Test: `tests/test_foam_checks.py`, `tests/test_belly_landing.py`

**Interfaces:**
- Produces: `panel_crush_check(...)` — w(y)/d at n_limit × SF ≤ panel crush allowable; `bond_length_check(...)` — limit
  lift + pitching moment (Cm0 + control deflection) over channel perimeter × bonded length ≤ shear allowable;
  `belly_pad_energy_check(...)` — ½ m v² at 1.5 m/s absorbed within 50 % pad stroke over the contact patch at 5°
  without exceeding the block crush allowable; `nose_block_energy_check(...)` — nose-in at stall speed over the
  block's frontal area, stroke 50 % of length; `belly_landing_clearance(...) -> BellyContact` (pad touches first;
  turret, prop (folded for a tractor, tip for a pusher) and tail clear; else names what strikes). Constants
  `BELLY_SINK_MS = 1.5`, `PAD_STROKE_FRACTION = 0.5`, `BELLY_ATTITUDE_DEG = 5.0`, `NOSE_STROKE_FRACTION = 0.5`.

- [ ] **Step 1: Write the failing tests**

```python
def test_panel_crush_passes_for_g1_epp_and_fails_when_allowable_cut():
def test_bond_length_check_uses_lift_and_pitching_moment():
def test_belly_pad_energy_check():
def test_nose_block_energy_check():
def test_turret_strike_is_named():                        # pad too thin -> "gimbal turret strikes before the belly pad"
def test_pusher_prop_tip_strike_is_named():
def test_folded_tractor_prop_counts_as_clear():
def test_each_failure_is_a_readable_no_kit():
```

- [ ] **Step 2: Run** — FAIL. **Steps 3-4:** implement, PASS. **Step 5: Commit** `feat: EPP foam checks and belly landing`.

### Task 6: Route-neutral outputs and report

**Files:**
- Create: `src/tools/fabrication/foam_export.py`
- Modify: `src/tools/fabrication/kit_export.py` (call foam export; build-sheet foam-parts table, assembly steps,
  flagged assumptions, folding-prop note), `remove_kit_files` (clean `kit/foam/`), the viewer export (a foam group),
  `src/agent/report.py` (EPP estimates list like `PROPULSION_ESTIMATES`: densities, crush/shear allowables, drag
  factor, belly-landing conditions, hand-launch limits)
- Test: `tests/test_foam_export.py`, `tests/test_agent_outputs.py`

**Interfaces:**
- Produces: `kit/foam/<label>.step` per foam part (aircraft frame, with channel and pockets); `kit/foam/<label>-root.dxf`
  and `-tip.dxf` (mm; section outline, spar channel, hinge line, chord reference line); build-sheet columns: label,
  density, volume, mass, span, root/tip chord, channel size.

- [ ] **Step 1: Write the failing tests**

```python
def test_one_step_file_per_foam_part():
def test_root_and_tip_dxf_in_millimetres_with_channel_hinge_and_chord_line():
def test_build_sheet_foam_table_columns():
def test_report_lists_epp_estimates_and_hand_launch_limits():
def test_rerun_removes_stale_foam_files():
```

- [ ] **Step 2: Run** — FAIL. **Steps 3-4:** implement, PASS. **Step 5: Commit** `feat: EPP route-neutral outputs and report`.

### Task 7: Reference design and full gate

**Files:**
- Modify: `src/ui/examples.py` (`G1_EPP_HAND`: the `G1_HAND_LAUNCH` mission plus `wing_material="epp"`, tractor with
  folding prop), `tests/reference_designs.py` (`CASES`); golden data only for the new design if the golden machinery
  covers it (built-up goldens stay byte-identical)
- Create: `docs/superpowers/plans/2026-11-25-epp-results.md` (MTOW, wing mass, tube, foam parts, check margins, SITL)

- [ ] **Step 1:** Run `G1_EPP_HAND` through the full `--spec` pipeline (host): converges, kit builds, SITL passes.
- [ ] **Step 2:** If the kit is blocked by a pre-existing kit limit unrelated to EPP (spec 6.9), stop and report it
  (BLOCKED) — do not change kit limits.
- [ ] **Step 3:** Host suite — all pass; Docker suite — all pass; built-up goldens unchanged
  (`git diff --stat e544ea0..HEAD -- tests/data/golden` shows only new-design files, if any).
- [ ] **Step 4: Commit** `test: G1 EPP hand-launch reference design`.

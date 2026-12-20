# Payload Placement Phase A (Internal Payloads) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put every payload whose sensor type is internal inside the pod: placed in the constant section, sized into the pod, checked by containment, seen out of a belly window in the kit, chosen by a sensor-type input for Custom payloads. The pod growth this causes is reported.

**Architecture:** A `PayloadMount` (`external` / `internal` / `internal_window`) is derived from the payload's sensor type. It lives in a new schemas module, and the booked Custom part carries an explicit override. `placed.payload` branches on it. The external branch is today's chin turret, kept unchanged and marked as the Phase B seam. The internal branch places the box on the axis in the constant section. The pod sizing (`required_fuselage_*`), the packer, the kit gate, the GPS band, the wiring estimate, the kit (tray-as-frame, cover cut-out, view column, split stringers) and the EPP blocks all read the placed part. A pure `payload_fit` module measures the pod growth for the report, the results row and the warnings.

**Tech Stack:** Python 3, pydantic v2, build123d/OCP, numpy, OpenVSP (Docker only), pytest, Streamlit (sheet) and FastAPI (web API).

**Spec:** `docs/superpowers/specs/2026-12-15-payload-placement-design.md` (Decisions 1, 2 and 4, and every "Call made without asking" bind; Phase B is out of scope here).

## Global Constraints

- Never invent a figure: every number has a dated primary source or is a flagged estimate.
- Golden changes only where this feature legitimately changes the design, each recorded with its reason.
- The LLM never does the maths.
- The LLM model/keys only from the environment.
- Streamlit app and web API keep working (the API returns text verbatim; clients render text nodes).
- Host tests: `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables /Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python -m pytest -q -p no:cacheprovider <files>` (abbreviated `HOST_PYTEST <files>` below).
- Docker tests: `docker run --rm --user root -v "$PWD":/app -w /app isr-forge:latest sh -c 'pip install -q --root-user-action=ignore "fastapi>=0.115" "httpx>=0.27" && runuser -u forge -- env PATH="$PATH" python -m pytest -q -p no:cacheprovider <files>'` (abbreviated `DOCKER_PYTEST <files>`).
- Every commit ends with the two trailer lines:
  `Co-Authored-By: WOZCODE <contact@withwoz.com>`
  `Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G`
- Commit format `<type>: <description>` (feat, fix, refactor, docs, test, chore).
- The golden gate (`tests/test_layout_golden.py`, `tests/test_fpv_isolation.py` digest, `tests/test_avionics.py` baseline) is expected to be red from Task 3 until Task 11. Do not regenerate any golden before Task 11. Every other suite named in a task must be green at that task's commit.

## Review Focus

1. **An untyped Custom payload that matches a big class envelope.** For example G3: 20 kg Custom, matched to the "Long-range MWIR turret 28 kg" envelope, 0.38 × 0.38 × 0.52 m. Under Decision 2 it now goes inside, and the pod grows about ×1.37. The run must finish, and the growth must appear in the report and warnings, not crash or clip. Pinned in Task 3 (`test_untyped_heavy_custom_goes_inside_and_sets_the_pod`) and Task 8 (`test_g3_pod_growth_is_reported_past_the_kit_cap`).
2. **A Custom payload stated as `eo` / `eo_ir`.** It keeps today's chin turret exactly, and neither pod requirement includes it. Pinned in Task 3 (`test_external_payload_keeps_the_chin_turret_until_phase_b`, `test_external_payload_does_not_size_the_pod`).
3. **Switching the sheet from Custom with a sensor type to a named model.** The stale type must not reach the requirements or change the named model's mount. Pinned in Task 9 (`test_named_model_drops_a_stale_sensor_type`).
4. **A crowded constant section.** Examples: a hybrid tank on the neutral point, or a long battery. The payload station leaves the centre so that the sliders keep one contiguous run. When even that is impossible, the overlap is counted as a collision, never hidden. Pinned in Task 3 (`test_crowded_section_moves_the_payload_off_centre`, `test_no_clear_station_is_left_to_the_collision_count`).
5. **Records saved before this feature.** This covers a `bom.json` without `mount`, needs without `payload_stated_sensor_type`, requirements without `payload_sensor_type`, and a version-21 catalogue DB. They load, the mount is derived from the sensor type, and the DB is rebuilt. Pinned in Task 1 (`test_saved_bom_without_mount_derives_it`) and Task 2 (`test_requirements_saved_before_sensor_type_load`).

---

## Survey corrections (read before Task 1)

Every path the earlier survey named exists. These details differ from what the spec implies:

- `src/schemas/components.py:157` holds `SensorType`. `Payload` is at `:174`, and there is no mount. `ComponentNeeds.payload_sensor_type` (`:287`) exists, but `mission_solver.component_needs` never sets it. `matcher.payload_part` filters the class match by it, so a stated type must **not** be routed there: a typed match can find no class, for example a 5 kg LiDAR.
- `src/schemas/requirements.py` has no sensor-type field. `components.py` imports `requirements`, so `SensorType` must move to `requirements.py` and be re-exported from `components.py`.
- `src/agent/agent_schemas.py:68` `RequirementsDraft.payload_sensor` already exists. Today it is used only for the power fallback and the named-model note (`parsing.py:84-127`), and `parse_preview.RULES` has no rule for it.
- `src/tools/electrical/placement.py:290-298`: the payload's x band blocks the GPS mast on the pod top.
- `src/tools/electrical/wiring_estimate.py:112`: the payload's nominal position is at `NOSE_BAY_START_FRACTION·L`. The callers are `mission_solver._wiring_geometry` (`:301`) and `cost/wiring_runs.py:79`.
- `src/tools/fabrication/foam_parts.py:425-548`: the EPP nose block and belly pad are anchored on the placed payload ("gimbal bay", `gimbal_of`).
- `src/tools/fabrication/kit_pod.py`: `MAX_POD_GROWTH = 1.5` caps the search at `pod_search_start_m × 1.5`. The start is `max(required_fuselage_diameter_m, anchor)`. Once the payload is in `required_fuselage_diameter_m`, growth for the payload is uncapped with no logic change (Decision 4). The same holds for `as_built/closure.py:_anchor_m`.
- **The kit has no belly panel.** The pod is the crutch, half-formers, 8 balsa stringers (`fuselage_parts.py:105-107`, none on the bottom centreline: the lowest pair is at ±22.5° from it) and a 1.5 mm balsa cover (`build_kit._fuselage_cover`). `fittings.component_plates` puts a tray `P-<name>` directly under **every internal component**, so a payload made internal gets a tray that would blind it. The window is therefore built from parts that already exist:
  - the tray becomes the frame (an aperture cut in it);
  - a zero-mass "view column" below the payload makes the existing opening logic notch the formers and cut the EPP pad;
  - the cover's area loses the window;
  - stringers that cross the window are split.
- Also touched, though not in the survey's list: `fittings.py`, `build_kit.py`, `kit.py`, `aero_model.py` (helper extraction), `report.py`, `results_summary.py`, `pipeline.payload_warnings`, `seed_data.CATALOG_VERSION` (21 → 22: `Payload` gains a column), `tests/cad_helpers.real_components`, `tests/golden.py`.
- The goldens: `params` and `jsbsim` are built from the **saved** `tests/data/flight_control/<case>/` fixtures (their `cad.json`), so they are not expected to move. `g1/kit` and `g1_kit/kit` move (the live kit path), as do `sizing`, `layout` and `vsp_geometry` for g1/g2/g3. `tests/data/avionics_baseline.json` may move (the wiring estimate).

## File Structure

| File | Responsibility |
|---|---|
| `src/schemas/payload_mount.py` (new) | Sensor type → mount table, `mount_of`, `custom_mount`, `requirement_mount`, `is_internal_mount`, `mount_has_window`. Must not import `src.tools`. |
| `src/schemas/components.py` | `PayloadMount` Literal; `Payload.mount` override; `ComponentNeeds.payload_stated_sensor_type`; re-export `SensorType`. |
| `src/schemas/requirements.py` | `SensorType` (moved here); `OperationalRequirements.payload_sensor_type`. |
| `src/schemas/payload_catalog.py` | The SAR/GMTI pod row carries `mount="external"`. |
| `src/tools/database/matcher.py`, `seed_data.py`, `sizing/mission_solver.py` | The booked Custom part carries the stated type and mount; `CATALOG_VERSION` 22. |
| `src/tools/aero_cad/placed.py` | `PlacedComponent.has_window`; `payload()` branches on the mount; `chin_payload` (Phase B seam); `internal_payload_x_m`. |
| `src/tools/aero_cad/components.py` | `slider_run_m`; `required_fuselage_diameter_m` and `_length_m` include an internal payload. |
| `src/tools/aero_cad/cad_packer.py`, `src/tools/fabrication/kit_gate.py`, `src/tools/electrical/placement.py`, `tests/cad_helpers.py` | Place the payload clear of the fixed internal parts with the slider reserve; the GPS band applies only to a payload that reaches the mast base. |
| `src/tools/electrical/wiring_estimate.py`, `src/tools/cost/wiring_runs.py` | The internal payload's nominal station. |
| `src/tools/fabrication/belly_window.py` (new) | `BellyWindow`, view columns, cover area, stringer split, build-sheet note. |
| `src/tools/fabrication/fittings.py`, `build_kit.py`, `kit.py` | Tray aperture; columns into the kit components; `Kit.windows`. |
| `src/tools/fabrication/foam_parts.py` | EPP blocks anchored on the nose bay, not on an internal payload. |
| `src/tools/sizing/aero_model.py` | `fuselage_drag_area_m2` extracted (behaviour-neutral). |
| `src/tools/aero_cad/payload_fit.py` (new) | `PodGrowth`, `payload_pod_growth`, `pod_growth_text`. |
| `src/agent/report.py`, `src/ui/results_summary.py`, `src/pipeline.py`, `src/agent/nodes.py` | Pod growth line, payload row, warning. |
| `src/ui/form_choices.py`, `plain_labels.py`, `field_help.py`, `presenters.py`, `requirements_form.py`, `src/api/schema_payload.py`, `src/agent/parsing.py`, `parse_preview.py` | Sensor-type input (sheet, API schema, parser). |
| `tests/golden.py`, `tests/test_fpv_isolation.py`, `scripts/regenerate_layout_golden.py`, `docs/superpowers/plans/2026-12-15-payload-placement-rebaseline-notes.md` (new) | Re-baseline with reasons and the acceptance run record. |

---

### Task 1: Mount model (sensor type → mount)

**Files:**
- Create: `src/schemas/payload_mount.py`
- Modify: `src/schemas/components.py:157-182`, `src/schemas/requirements.py` (receive `SensorType`), `src/schemas/payload_catalog.py:66-102`, `src/tools/database/seed_data.py:62`
- Test: `tests/test_payload_mount.py` (new)

**Interfaces:**
- Produces:
  - `src/schemas/requirements.py`: `SensorType = Literal["eo", "eo_ir", "sar", "lidar", "multispectral", "hyperspectral", "sigint", "comms_relay"]`, re-exported from `components` (`from src.schemas.requirements import SensorType  # noqa: F401`).
  - `src/schemas/components.py`: `PayloadMount = Literal["external", "internal", "internal_window"]`, and `Payload.mount: Optional[PayloadMount] = None` (None: derived from `sensor_type`).
  - `src/schemas/payload_mount.py`:
    - `SENSOR_MOUNTS: Final[dict[SensorType, PayloadMount]]` = eo, eo_ir → external; lidar, multispectral, hyperspectral → internal_window; sar, sigint, comms_relay → internal (RF sensors: no optical window; radomes are a spec non-goal).
    - `UNSTATED_CUSTOM_MOUNT: Final[PayloadMount] = "internal_window"` (Decision 2: an internal nadir box).
    - `mount_of(payload: Payload) -> PayloadMount`
    - `custom_mount(stated: Optional[SensorType]) -> PayloadMount`
    - `is_internal_mount(mount: PayloadMount) -> bool`
    - `mount_has_window(mount: PayloadMount) -> bool`
  - `payload_catalog`: `EXTERNAL_GENERIC: Final[frozenset[str]] = frozenset({"SAR/GMTI pod"})`. `_generic` sets `mount="external"` for these rows (Decision 1 names the SAR/GMTI pod external, while Mini SAR shares its `sar` type).
  - `seed_data.CATALOG_VERSION = 22`.

- [ ] **Step 1: Write the failing tests** in `tests/test_payload_mount.py`.
  - `test_every_sensor_type_has_a_mount`: `set(SENSOR_MOUNTS) == set(get_args(SensorType))`.
  - `test_catalogue_mounts_follow_decision_1`: for p in PAYLOADS, `mount_of(p) == "external"` iff `p.sensor_type in ("eo", "eo_ir") or p.name == "SAR/GMTI pod"`. Also `mount_of(payload_spec("Mini SAR")) == "internal"`, `mount_of(payload_spec("LiDAR mapping unit")) == "internal_window"` and `mount_of(payload_spec("SIGINT receiver")) == "internal"`.
  - `test_unstated_custom_is_an_internal_nadir_box`: `custom_mount(None) == "internal_window"`, `custom_mount("eo_ir") == "external"`, `custom_mount("sar") == "internal"`.
  - `test_saved_bom_without_mount_derives_it`: load `tests/data/kit_designs/g1/bom.json` as `SelectedBOM`. Assert `bom.built_payload.mount is None` and `mount_of(bom.built_payload) == "internal_window"` (the saved LiDAR).
  - `test_catalogue_db_carries_the_mount_column`: seed into tmp_path, `load_catalog(db, "payloads")`, and the SAR/GMTI pod row has `mount == "external"`.
- [ ] **Step 2: Run** `HOST_PYTEST tests/test_payload_mount.py`. Expected: FAIL, `ModuleNotFoundError: src.schemas.payload_mount`.
- [ ] **Step 3: Implement** the Interfaces above. Moving `SensorType` keeps every existing import working through the re-export.
- [ ] **Step 4: Run** `HOST_PYTEST tests/test_payload_mount.py tests/test_payload_catalog.py tests/test_schemas.py tests/test_database.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: payload mount derived from sensor type` (with the trailers).

### Task 2: Sensor type in requirements, needs and the booked Custom part

**Files:**
- Modify: `src/schemas/requirements.py:68-117`, `src/schemas/components.py:278-300`, `src/tools/sizing/mission_solver.py:727-748`, `src/tools/database/matcher.py:227-233`
- Test: `tests/test_payload_mount.py`

**Interfaces:**
- Consumes: Task 1 (`custom_mount`, `mount_of`).
- Produces:
  - `OperationalRequirements.payload_sensor_type: Optional[SensorType] = None` (read for Custom only; a named model's catalogue row wins).
  - `ComponentNeeds.payload_stated_sensor_type: Optional[SensorType] = None`. `component_needs` sets it to `req.payload_sensor_type` for Custom and None for a named model. `payload_sensor_type` (the class-match filter) stays unset.
  - `booked_payload_part(line, needs)` returns the class envelope with `mass_kg` and `power_w` as before, plus `sensor_type = needs.payload_stated_sensor_type or line.sensor_type` and `mount = custom_mount(needs.payload_stated_sensor_type)`.
  - `payload_mount.requirement_mount(req: OperationalRequirements) -> PayloadMount`: named model → `mount_of(payload_spec(...))`; Custom → `custom_mount(req.payload_sensor_type)`.

- [ ] **Step 1: Write the failing tests.**
  - `test_requirements_saved_before_sensor_type_load`: `OperationalRequirements.model_validate_json` of `tests/data/kit_designs/g1/requirements.json` has `.payload_sensor_type is None`.
  - `test_stated_type_rides_to_the_booked_part`: G1_ELECTRIC_FW with `payload_sensor_type="multispectral"`, sized with `size_aircraft`, then `select_bom` on a tmp DB. Assert `bom.payload_booked.sensor_type == "multispectral"`, `bom.payload_booked.mount == "internal_window"` and `bom.payload.name == "LiDAR mapping unit"` (the class match is unchanged: mass only).
  - `test_unstated_custom_books_an_internal_nadir_box`: G1_ELECTRIC_FW → `bom.payload_booked.mount == "internal_window"`.
  - `test_named_model_needs_no_stated_type`: `component_needs(sizing, G1_EPP_HAND).payload_stated_sensor_type is None` and `bom.payload_booked is None`.
  - `test_requirement_mount`: G1_ELECTRIC_FW → internal_window; G1_EPP_HAND (NightHawk2-UZ) → external; G1 with `payload_sensor_type="eo_ir"` → external.
- [ ] **Step 2: Run** `HOST_PYTEST tests/test_payload_mount.py`. Expected: FAIL (`extra_forbidden` on `payload_sensor_type`).
- [ ] **Step 3: Implement** the Interfaces above.
- [ ] **Step 4: Run** `HOST_PYTEST tests/test_payload_mount.py tests/test_payload_booking.py tests/test_built_payload.py tests/test_schemas.py tests/test_sizing.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: Custom payload sensor type reaches the booked part`.

### Task 3: Internal placement and pod sizing for the payload

**Files:**
- Modify: `src/tools/aero_cad/placed.py:19-75`, `src/tools/aero_cad/components.py:1-10,125-150`, `src/tools/fabrication/kit_pod.py` (docstring only: the COTS-fit start includes an internal payload, so its growth is not capped by MAX_POD_GROWTH, Decision 4)
- Test: `tests/test_payload_placement.py` (new); update pins in `tests/test_aero_cad.py` (`test_pod_is_widened_to_house_the_cots_parts`), `tests/test_built_payload.py`, `tests/test_fabrication_fuselage.py:323`, `tests/test_foam_parts.py:555` only where they encode the chin placement of an internal-type payload. Name each changed test in the notes file (Task 11).

**Interfaces:**
- Consumes: `mount_of`, `is_internal_mount`, `mount_has_window` (Task 1).
- Produces:
  - `PlacedComponent.has_window: bool = False` (an internal part that looks out through a belly window).
  - `PAYLOAD_SCAN_POINTS: Final[int] = 200`.
  - `chin_payload(bom: SelectedBOM, layout: AircraftLayout) -> PlacedComponent`: today's body, byte for byte, with a `# PHASE B SEAM: the external turret placement replaces this` comment.
  - `internal_payload_x_m(length_m: float, layout: AircraftLayout, keep_clear: Sequence[PlacedComponent], reserve_m: float) -> float`
  - `payload(bom: SelectedBOM, layout: AircraftLayout, keep_clear: Sequence[PlacedComponent] = (), reserve_m: float = 0.0) -> PlacedComponent`. Internal: the box on the axis `(x, 0, 0)`, `is_internal=True`, `has_window=mount_has_window(mount)`. External: `chin_payload`.
  - `components.slider_run_m(sizing: SizingOutput, bom: SelectedBOM) -> float`: the battery group's length plus the bay envelope's, plus 3 × COMPONENT_GAP_M.
  - `required_fuselage_diameter_m(sizing, bom, include_payload: bool = True) -> float` and `required_fuselage_length_m(sizing, bom, fuselage_diameter_m, include_payload: bool = True) -> float`. An internal payload adds its axis-centred box to the radial set and its length to the end-to-end lengths.

`internal_payload_x_m` is the station choice the spec leaves to the builder:

```
x0, x1 = FUSELAGE_CONSTANT_SECTION × L; centre = (x0 + x1) / 2; half = length / 2
lo, hi = x0 + gap + half, x1 - gap - half          # gap = COMPONENT_GAP_M
if hi < lo: return centre                          # does not fit: fits_radially/containment report it
candidates = linspace(lo, hi, PAYLOAD_SCAN_POINTS) + [clip(centre, lo, hi)], sorted by (|x - centre|, x)
bands = [(o.x_min - gap, o.x_max + gap) for o in keep_clear if o.is_internal]
clear(x) = no band overlaps (x - half, x + half)
room(x) = longest run in [x0, x1] free of every band and of (x - half - gap, x + half + gap)
return first x with clear(x) and room(x) >= reserve_m, else first clear(x), else centre
```

- [ ] **Step 1: Write the failing tests** in `tests/test_payload_placement.py`. Use the `designs` fixture (`tests/conftest.py`) for the g1, g2 and g3 sizing and BOM, with `bom.model_copy(update={"payload": spec, "payload_booked": None})` to swap payloads.
  - `test_internal_payload_sits_on_the_axis_in_the_constant_section`: g1 with "LiDAR mapping unit" on `layout_from_sizing(sizing, 0.30, required_D, required_L)`. Assert `item.is_internal and item.has_window`, `item.center_m[1:] == (0.0, 0.0)`, `x0 <= item.x_min` and `item.x_max <= x1`, `item.center_m[0] == pytest.approx((x0 + x1) / 2)`, and `components.fits_radially(item, layout)`.
  - `test_rf_payload_has_no_window`: "Mini SAR" gives `is_internal and not has_window`.
  - `test_external_payload_keeps_the_chin_turret_until_phase_b`: "SIYI ZT30" gives `not item.is_internal`, `center_m == (0.04*L + l/2, 0.0, -D/2 + h/2)` and `item == chin_payload(bom, layout)`.
  - `test_external_payload_does_not_size_the_pod`: for "SIYI ZT30", `required_fuselage_diameter_m(sizing, bom)` equals the value with `include_payload=False`, and the same for length.
  - `test_internal_payload_sets_the_pod_when_it_is_the_widest_part`: for "Hyperspectral imager" on g1, `required_fuselage_diameter_m == pytest.approx(2 * math.hypot(0.15, 0.15) / 2 / RADIAL_FIT_MARGIN)`, and the length grows by `0.25 / CONSTANT_SECTION_FRACTION` plus one gap's share.
  - `test_untyped_heavy_custom_goes_inside_and_sets_the_pod`: g3's own BOM (Custom 20 kg). `mount_of(bom.built_payload) == "internal_window"`, and `required_fuselage_diameter_m(sizing, bom) > sizing.fuselage_diameter_m * MAX_POD_GROWTH`.
  - `test_crowded_section_moves_the_payload_off_centre`: a synthetic internal keep-clear box over the middle third of the constant section. The result is clear of it with `room >= reserve`, and `!= centre`.
  - `test_no_clear_station_is_left_to_the_collision_count`: a keep-clear box covering the whole constant section returns `centre`, and `count_collisions((item, blocker)) == 1`.
- [ ] **Step 2: Run** `HOST_PYTEST tests/test_payload_placement.py`. Expected: FAIL, `ImportError: chin_payload`.
- [ ] **Step 3: Implement** the Interfaces and the station rule above. Update the `components.py` module docstring (an internal payload: centred in the constant section; an external one: the chin turret).
- [ ] **Step 4: Run** `HOST_PYTEST tests/test_payload_placement.py tests/test_aero_cad.py tests/test_built_payload.py tests/test_fabrication_fuselage.py tests/test_foam_parts.py tests/test_fabrication_pod.py`. Expected: PASS once only the chin-placement pins named above have been updated.
- [ ] **Step 5: Commit** `feat: internal payloads placed in the constant section and sized into the pod`.

### Task 4: Packer, kit gate, GPS band and test helpers place the payload clear of the fixed parts

**Files:**
- Modify: `src/tools/aero_cad/cad_packer.py:486-499`, `src/tools/fabrication/kit_gate.py:31-39`, `src/tools/electrical/placement.py:290-298`, `tests/cad_helpers.py:47-51`
- Test: `tests/test_payload_placement.py`, `tests/test_avionics_placement.py`

**Interfaces:**
- Consumes: `payload(bom, layout, keep_clear, reserve_m)`, `slider_run_m` (Task 3).
- Produces:
  - In both `_pack_parts` and `kit_gate._fixed_parts`: `hybrid = parts.hybrid_parts(...)` first, then `parts.payload(bom, layout, keep_clear=hybrid, reserve_m=parts.slider_run_m(sizing, bom))`.
  - `placement._blocked_bands`: the payload band is added only when `not item.is_internal or item.center_m[2] + item.size_m[2] / 2 + COMPONENT_GAP_M > base_z_m` (an external turret keeps its band exactly).
  - `real_components` places the test battery first and passes it as `keep_clear`.

- [ ] **Step 1: Write the failing tests.**
  - `test_packed_lidar_is_inside_and_contained` (`tests/test_payload_placement.py`): pack the saved kit design `kit_designs["g1"]` (its LiDAR) on the synthetic OML, the same way `tests/test_aero_cad.py::test_balancing_hits_static_margin_without_collisions` does. The packed `payload` has `is_internal`, `result.containment_violations == 0` and `result.collision_count == 0`, and the battery and bay are x-clear of the payload.
  - `test_kit_gate_places_the_payload_clear_of_the_hybrid_stack`: g3 `_fixed_parts` on `default_station_layout(...)`. The payload is x-clear (COMPONENT_GAP_M) of `fuel_tank` and `generator`.
  - `test_internal_payload_does_not_block_the_gps_mast` (`tests/test_avionics_placement.py`): g1 with the LiDAR has no `"payload"` entry in `_blocked_bands(bom, layout, base_z)`; with "SIYI ZT30" the entry is present.
- [ ] **Step 2: Run** `HOST_PYTEST tests/test_payload_placement.py tests/test_avionics_placement.py`. Expected: FAIL (collision with the tank; the payload band present).
- [ ] **Step 3: Implement** the Interfaces above.
- [ ] **Step 4: Run** `HOST_PYTEST tests/test_payload_placement.py tests/test_avionics_placement.py tests/test_aero_cad.py tests/test_kit_gate.py tests/test_balance_kit_search.py tests/test_fabrication_fittings.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: packer and kit gate place the internal payload around the fixed parts`.

### Task 5: Wiring estimate uses the internal station

**Files:**
- Modify: `src/tools/electrical/wiring_estimate.py:44-121`, `src/tools/sizing/mission_solver.py:301-305`, `src/tools/cost/wiring_runs.py:70-82`
- Test: `tests/test_wiring.py`

**Interfaces:**
- Consumes: `requirement_mount`, `is_internal_mount` (Tasks 1–2).
- Produces:
  - `INTERNAL_PAYLOAD_FRACTION: Final[float] = sum(FUSELAGE_CONSTANT_SECTION) / 2` (0.525: where `internal_payload_x_m` prefers to place it).
  - `WiringGeometry.payload_x_m: Optional[float] = None` (None: the nose bay, as before).
  - `wiring_geometry(..., pack_length_m: float = 0.0, payload_internal: bool = False) -> WiringGeometry`
  - `nominal_positions` puts `"payload"` at `(g.payload_x_m, 0, 0)` when it is set.
  - Both callers pass `payload_internal=is_internal_mount(requirement_mount(req))`. Update the module docstring sentence "the payload at the nose bay" accordingly.

- [ ] **Step 1: Write the failing test** `test_internal_payload_wires_from_the_constant_section_centre`: on a `WiringGeometry` of length 1.0, `nominal_positions(...)["payload"][0] == pytest.approx(0.525)` when `payload_x_m=0.525`, and `== pytest.approx(NOSE_BAY_START_FRACTION)` when None. `wiring_geometry(..., payload_internal=True).payload_x_m == pytest.approx(0.525 * geom.fuselage_length_m)`.
- [ ] **Step 2: Run** `HOST_PYTEST tests/test_wiring.py`. Expected: FAIL (`unexpected keyword payload_internal`).
- [ ] **Step 3: Implement** the Interfaces above.
- [ ] **Step 4: Run** `HOST_PYTEST tests/test_wiring.py tests/test_cost_wiring.py tests/test_sizing.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: wiring estimate runs to the internal payload station`.

### Task 6: Belly window in the kit

**Files:**
- Create: `src/tools/fabrication/belly_window.py`
- Modify: `src/tools/fabrication/fittings.py:144-157`, `src/tools/fabrication/build_kit.py:574-612` (and its docstring), `src/tools/fabrication/kit.py:147-158`
- Test: `tests/test_belly_window.py` (new)

**Interfaces:**
- Consumes: `PlacedComponent.has_window` (Task 3); `MIN_WEB_M` (`tubes.py`, 2 mm).
- Produces, in `belly_window.py`:
  - `WINDOW_LEDGE_M: Final[float] = MIN_WEB_M`. The frame's ledge the sensor rests on, each side. Flagged design estimate: the kit's own minimum web rule, with no sourced mounting figure.
  - `VIEW_COLUMN_SUFFIX: Final[str] = "_view"`
  - `@dataclass(frozen=True) class BellyWindow: label: str; component: str; x0_m: float; x1_m: float; half_width_m: float`. The aperture is the component footprint less WINDOW_LEDGE_M each side, and the cover cut-out is the same rectangle. `area_m2` is a property.
  - `belly_windows(components: Sequence[PlacedComponent]) -> tuple[BellyWindow, ...]`. One per `has_window` part, labelled `BW-1`, `BW-2`, …
  - `view_columns(components: Sequence[PlacedComponent], layout: AircraftLayout) -> tuple[PlacedComponent, ...]`. A zero-mass `box` named `<name>_view`, `is_internal=False`, with the aperture's x and y, running from the part's bottom face down to `z = -layout.fuselage_diameter_m`: below the skin and any EPP belly pad (the pad is thinner than D/2).
  - `cover_with_windows(covering: Sequence[CoverSurface], windows: Sequence[BellyWindow]) -> tuple[CoverSurface, ...]`. The `"fuselage"` cover's `area_m2` is reduced by Σ `area_m2` (the flat projection: it removes less than the curved patch, so the mass is conservative).
  - `split_stringers(stringers: Sequence[LinearStock], windows: Sequence[BellyWindow], side_m: float) -> list[LinearStock]`. A stringer whose y at the window's mid-x is within `half_width_m + side_m / 2`, and whose span covers the window, becomes `<label>a` (start → x0) and `<label>b` (x1 → end), interpolated along its straight segment.
  - `window_note(window: BellyWindow, split: Sequence[str]) -> str`. Exact copy: `f"Belly window {w.label}: cut {Lx:.0f} x {Ly:.0f} mm in the fuselage cover under the {w.component} (x = {x0:.0f}-{x1:.0f} mm); P-{w.component} is its frame ({ledge:.0f} mm ledge, an estimate); stringers {', '.join(split) or 'none'} end at the window; window mounting and the stringer load path are not checked."`
- Elsewhere:
  - `fittings._tray`: for `c.has_window`, the outline has the aperture (the window rectangle about the component centre) cut out. A single face with one inner wire, or `KitUnavailable(f"{label}: the window frame ...")`.
  - `build_kit.build_kit`: as the first statement after the eligibility checks, `columns = view_columns(components, layout)`, `kit_components = (*components, *columns)`, `windows = belly_windows(components)`. Use `kit_components` everywhere `components` was used below. `linear` uses `split_stringers(_stringers(...), windows, settings.stringer_side_m)`, `covering=cover_with_windows(surfaces.covering, windows)`, and the notes gain `window_note(...)`.
  - `Kit.windows: tuple[BellyWindow, ...] = ()`.

- [ ] **Step 1: Write the failing tests** in `tests/test_belly_window.py`. The fixture is the g1 sizing and BOM with "LiDAR mapping unit", the layout `_fitted_layout`, `real_components` plus `vtol_motors`, and `build_kit` as `tests/golden.py:_kit_text` does.
  - `test_lidar_kit_has_one_belly_window`: `kit.windows[0].label == "BW-1"`, its width is `0.10 - 2 * WINDOW_LEDGE_M` and its length is `0.15 - 2 * WINDOW_LEDGE_M`.
  - `test_payload_tray_is_the_window_frame`: the part `P-payload` has `len(part.outline.inner_wires()) == 1`, and the inner wire's bounding box equals the aperture to 1e-6.
  - `test_no_ply_part_or_stringer_blocks_the_view`: no kit part solid (`part_solid`) overlaps `view_columns(...)[0].solid()` by more than `VOLUME_EPS_M3`, and every stringer segment's x-range misses `(x0, x1)` or its |y| clears the half-width.
  - `test_cover_area_loses_the_window`: fuselage cover `area_m2` equals the windowless kit's minus `windows[0].area_m2` (to 1e-9).
  - `test_window_note_is_on_the_build_sheet`: one note starts with `"Belly window BW-1:"` and contains `"not checked"`.
  - `test_no_window_for_rf_or_external_payloads`: "Mini SAR" and "SIYI ZT30" give `kit.windows == ()`, and `P-payload` exists for Mini SAR with no inner wire.
- [ ] **Step 2: Run** `HOST_PYTEST tests/test_belly_window.py`. Expected: FAIL, `ModuleNotFoundError: belly_window`.
- [ ] **Step 3: Implement** the Interfaces above.
- [ ] **Step 4: Run** `HOST_PYTEST tests/test_belly_window.py tests/test_fabrication_kit.py tests/test_fabrication_fittings.py tests/test_fabrication_fuselage.py tests/test_fabrication_export.py tests/test_kit_quantities.py tests/test_cost_kit.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: belly window in the kit for nadir payloads`.

### Task 7: EPP foam blocks anchored on the nose bay

**Files:**
- Modify: `src/tools/fabrication/foam_parts.py:17-25,425-548` and every caller of `gimbal_of`, `nose_length_cap_m` and `belly_pad_span_m` (grep `src/tools/fabrication` and `tests/`)
- Test: `tests/test_foam_parts.py`

**Interfaces:**
- Consumes: the placed payload (Task 3), the view column (Task 6).
- Produces:
  - `nose_bay_m(components: Sequence[PlacedComponent], layout: AircraftLayout) -> tuple[float, float]`. An external payload gives `(x_min, x_max)` (today's gimbal bay). An internal one gives `(NOSE_BAY_START_FRACTION·L,) * 2`. No payload keeps today's `KitUnavailable` text.
  - It replaces `gimbal_of`: `_BlockSite.bay_m: tuple[float, float]`, `nose_length_cap_m(layout, bay_m, components)`, `belly_pad_span_m(layout, bay_m)`. `_obstacles` excludes only an external payload, so an internal payload and its view column are obstacles and the pad gets the window hole.

- [ ] **Step 1: Write the failing tests.**
  - `test_internal_payload_leaves_the_blocks_at_the_nose_bay`: `nose_bay_m` of an internal LiDAR is `(0.04*L, 0.04*L)`.
  - `test_belly_pad_has_the_window_hole`: on the EPP fixture with the LiDAR swapped in, `FB-BELLY`'s solid does not overlap the view column (≤ 1e-12 m³).
  - `test_external_gimbal_blocks_are_unchanged`: G1_EPP_HAND (NightHawk2-UZ) gives `nose_bay_m == (gimbal.x_min, gimbal.x_max)`, and the block volumes equal the pre-change values computed in the same test through the external branch.
- [ ] **Step 2: Run** `HOST_PYTEST tests/test_foam_parts.py`. Expected: FAIL, `ImportError: nose_bay_m`.
- [ ] **Step 3: Implement** the Interfaces above and update the module docstring's "Blocks" paragraph.
- [ ] **Step 4: Run** `HOST_PYTEST tests/test_foam_parts.py tests/test_foam_checks.py tests/test_foam_export.py tests/test_epp_sizing.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: EPP blocks anchored on the nose bay for internal payloads`.

### Task 8: Pod growth measured and reported (results, report, warnings)

**Files:**
- Create: `src/tools/aero_cad/payload_fit.py`
- Modify: `src/tools/sizing/aero_model.py:154-174`, `src/agent/report.py:306-327`, `src/ui/results_summary.py:151-164`, `src/pipeline.py:242-262,459`, `src/agent/nodes.py:424`
- Test: `tests/test_payload_pod_growth.py` (new), `tests/test_results_summary.py`

**Interfaces:**
- Consumes: `required_fuselage_*` with `include_payload` (Task 3); `requirement_mount` and `mount_of` (Tasks 1–2); `MAX_POD_GROWTH` and `POD_DIAMETER_TOLERANCE_M` (`kit_pod`).
- Produces:
  - `aero_model.fuselage_drag_area_m2(length_m: float, diameter_m: float, fuselage_reynolds: float) -> float` = `turbulent_skin_friction(Re) * body_form_factor(L/D) * pi*D*L*FUSELAGE_WETTED_FACTOR`. `parasite_drag_coefficient` uses it as `fuselage_drag_area_m2(...) / wing_area_m2`, with the same operation order, so it stays golden-neutral.
  - `@dataclass(frozen=True) class PodGrowth: payload_name: str; base_m: tuple[float, float]; with_payload_m: tuple[float, float]; drag_area_ratio: float; wetted_area_ratio: float`, with the properties `diameter_ratio` and `length_ratio`.
  - `payload_pod_growth(sizing: SizingOutput, bom: SelectedBOM, req: OperationalRequirements) -> Optional[PodGrowth]`. Here `base = (max(D_req(include_payload=False), sizing.D), max(L_req(..., base D, False), sizing.L))` and `with = (max(D_req, sizing.D), max(L_req(..., with D), sizing.L))`. The Reynolds number is `reynolds_number(rho, req.cruise_speed_ms, L, mu)` with `air_properties(req.service_ceiling_m, req.isa_temperature_offset_c)` (sizing's own cruise condition, `mission_solver:234`). The result is None for an external payload, or when neither dimension grows by more than POD_DIAMETER_TOLERANCE_M.
  - `pod_growth_text(growth: PodGrowth, flown_by_closure: bool) -> str`. Exact form: `"payload pod: the {name} inside needs {D}×{L} mm where the other parts and the sized pod need {Db}×{Lb} mm (diameter ×{rd:.2f}, length ×{rl:.2f}{past}); fuselage drag area {+dx:.0%}, pod skin area {+dw:.0%}; {basis}"`. `past` = `", past the 1.5× kit pod-growth cap"` when `rd > MAX_POD_GROWTH`. `basis` = `"sizing flies and weighs the built pod (kit closure)"` if flown, else `"not in sizing's drag or mass (no kit closure); the CAD and VSPAERO see the grown pod"`.
  - Report: `as_built_section` adds that text as one line when growth is not None (`flown_by_closure = sizing.built_pod_diameter_m is not None`).
  - Results: `_row_payload` "got" gains `"; inside the pod, belly window"`, `"; inside the pod"` or `"; external chin turret"`. When there is growth, it also gains `f"; pod ×{rd:.2f} for it"`.
  - `payload_warnings(req, bom, *, sizing: Optional[SizingOutput] = None)` adds `f"Payload {name}: {pod_growth_text(...)}"` when `growth.diameter_ratio > MAX_POD_GROWTH`. Both callers pass `sizing=`.

- [ ] **Step 1: Write the failing tests** in `tests/test_payload_pod_growth.py`.
  - `test_fuselage_drag_area_matches_the_cd0_buildup`: `parasite_drag_coefficient` with no booms, no rotors and zero profile drag, times `wing_area / MISC_DRAG_FACTOR`, equals `fuselage_drag_area_m2(L, D, Re)` (rel 1e-12).
  - `test_external_payload_reports_no_growth`: G1_EPP_HAND gives None.
  - `test_hyperspectral_g1_growth`: the g1 sizing with "Hyperspectral imager" (Custom booked with `payload_stated_sensor_type="hyperspectral"`) has `with_payload_m[0] == pytest.approx(2*math.hypot(.15,.15)/2/RADIAL_FIT_MARGIN)`, `diameter_ratio > MAX_POD_GROWTH`, and `drag_area_ratio > 1` and `wetted_area_ratio > 1`.
  - `test_g3_pod_growth_is_reported_past_the_kit_cap`: the g3 closure gives text containing `"past the 1.5× kit pod-growth cap"` and `"no kit closure"`, and `payload_warnings(G3_HYBRID_VTOL, bom, sizing=sizing)` holds one line starting `"Payload Custom payload:"`.
  - `test_report_as_built_section_states_the_pod_growth`: `as_built_section(ReportInputs(... g1 Custom ...))` contains `"payload pod: "`.
  - `test_payload_row_says_where_the_payload_is` (`tests/test_results_summary.py`): the g1 view's got contains `"inside the pod, belly window"`, and the EPP view's got contains `"external chin turret"`.
- [ ] **Step 2: Run** `HOST_PYTEST tests/test_payload_pod_growth.py tests/test_results_summary.py`. Expected: FAIL, `ModuleNotFoundError: payload_fit`.
- [ ] **Step 3: Implement** the Interfaces above.
- [ ] **Step 4: Run** `HOST_PYTEST tests/test_payload_pod_growth.py tests/test_results_summary.py tests/test_sizing.py tests/test_built_payload.py tests/test_payload_booking.py tests/test_agent_outputs.py tests/test_report_pdf.py tests/test_api_run_detail.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: report, results and warnings state the payload pod growth`.

### Task 9: Sensor-type input (Streamlit sheet, web API schema, chat parser)

**Files:**
- Modify: `src/ui/form_choices.py`, `src/ui/plain_labels.py:12-48`, `src/ui/field_help.py`, `src/ui/presenters.py:80-108`, `src/ui/requirements_form.py:29-44`, `src/api/schema_payload.py:48-58`, `src/agent/parsing.py:96-113`, `src/agent/parse_preview.py:51-55`, `src/agent/agent_schemas.py:68` (description only)
- Test: `tests/test_ui_requirements.py`, `tests/test_api_schema.py`, `tests/test_agent.py`, `tests/test_parse_preview.py`, `tests/test_streamlit_free.py`

**Interfaces:**
- Consumes: `OperationalRequirements.payload_sensor_type` (Task 2); `SENSOR_MOUNTS` and `UNSTATED_CUSTOM_MOUNT` (Task 1).
- Produces:
  - `form_choices.UNSTATED: Final[str] = "unstated"` and `form_choices.SENSOR_TYPES: Final[tuple[str, ...]] = (UNSTATED, *get_args(SensorType))`.
  - `plain_labels.SENSOR_TYPE_WORDS` maps each value to words that name the mount. Examples: `"unstated": "Not stated: inside the pod, looking down (default)"`, `"lidar": "LiDAR (inside, belly window)"`, `"eo_ir": "EO/IR gimbal (outside, chin turret)"`. The set is complete over SENSOR_TYPES, and it is added to `CHOICE_LABELS` under `"payload_sensor_type"`.
  - `FIELD_LABELS["payload_sensor_type"] = "Sensor type (Custom payload)"`, plus a `FIELD_HELP` entry stating the default.
  - `parse_form`: `UNSTATED` → None, and any value → None when `payload_model != CUSTOM_PAYLOAD`. `form_defaults`: None → `UNSTATED`.
  - Sheet: a `st.selectbox` keyed `payload_sensor_type` under the payload model, with `disabled` unless the model is Custom.
  - API: `_choices` adds `"payload_sensor_type": _options("payload_sensor_type", form_choices.SENSOR_TYPES)`.
  - Parser: the Custom branch of `_payload_fields` adds `"payload_sensor_type": draft.payload_sensor`, and `RULES` gains `Rule("payload_sensor", ("payload_sensor_type",), ("payload_sensor_type", _as_drafted))`.

- [ ] **Step 1: Write the failing tests.**
  - `test_sensor_type_select_round_trips` (`test_ui_requirements.py`): `parse_form({**form_defaults(G1), "payload_sensor_type": "lidar"})[0].payload_sensor_type == "lidar"`, and `form_defaults(G1)["payload_sensor_type"] == "unstated"`.
  - `test_named_model_drops_a_stale_sensor_type`: `parse_form({**form_defaults(G1_EPP_HAND), "payload_sensor_type": "lidar"})[0].payload_sensor_type is None`.
  - `test_every_sensor_type_has_plain_words`: `set(SENSOR_TYPE_WORDS) == set(SENSOR_TYPES)`, with no `"_"` in any label.
  - `test_schema_offers_the_sensor_types` (`test_api_schema.py`): `[o["value"] for o in body["choices"]["payload_sensor_type"]] == list(SENSOR_TYPES)`, and `body["defaults"]["payload_sensor_type"] == "unstated"`.
  - `test_parser_carries_a_custom_payload_sensor` (`test_agent.py`): a draft with `payload_mass=2 kg` and `payload_sensor="lidar"` gives `to_requirements(...).requirements.payload_sensor_type == "lidar"`. With `payload_model="SIYI ZT30"` it is None.
  - `test_preview_lists_the_stated_sensor` (`test_parse_preview.py`): the stated fields include `payload_sensor_type`.
  - `test_form_choices_stays_streamlit_free` (`test_streamlit_free.py`): extend the existing module list if it enumerates modules.
- [ ] **Step 2: Run** `HOST_PYTEST tests/test_ui_requirements.py tests/test_api_schema.py tests/test_agent.py tests/test_parse_preview.py tests/test_streamlit_free.py`. Expected: FAIL (`KeyError 'payload_sensor_type'`).
- [ ] **Step 3: Implement** the Interfaces above.
- [ ] **Step 4: Run** the same files plus `tests/test_ui.py tests/test_edit_panel.py tests/test_api_parse.py tests/test_api_runs.py tests/test_design_chat.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: sensor-type input for Custom payloads in the sheet, API schema and parser`.

### Task 10: Invariant tests (every catalogue payload × every enabled layout/topology)

**Files:**
- Create: `tests/test_payload_invariant.py` (host), `tests/test_payload_containment_docker.py` (`pytest.importorskip("openvsp")`)

**Interfaces:**
- Consumes: Tasks 3, 4 and 6. Reference cases per `ENABLED_LAYOUTS`: `g1` (tractor fixed-wing), `g1_vtail` (pusher fixed-wing), `g2` (tractor quadplane), `g2_vtail` (pusher quadplane), plus `g3` (the crowded hybrid). Each is `size_aircraft` and `select_bom` once per module, in a fixture.

- [ ] **Step 1: Write the tests.**
  - `test_every_internal_catalogue_payload_fits` (parametrized over case × `PAYLOADS` with an internal `mount_of`): with the payload swapped in, take `D = required_fuselage_diameter_m`, `L = required_fuselage_length_m(..., D)` and `layout = layout_from_sizing(sizing, DEFAULT_WING_STATION, D, L, propeller_diameter_m=...)`. Place `item = payload(bom, layout, keep_clear=hybrid_parts(...), reserve_m=slider_run_m(...))`. Assert:
    - `fits_radially(item, layout)` (radial);
    - `x0 <= item.x_min` and `item.x_max <= x1` in the constant section (axial);
    - the item is x-clear of the hybrid parts;
    - `room >= slider_run_m` (the sliders keep a run).
  - `test_every_external_catalogue_payload_keeps_its_chin_seat` (parametrized as above, external mounts): `item == chin_payload(bom, layout)`.
  - `test_built_skins_contain_the_internal_payload` (Docker): g1 + "LiDAR mapping unit", g2 + "Hyperspectral imager", and g1_vtail + "Mini SAR" at `kit_fuselage_diameter_m`. Then `build_model(layout, tmp)`, `export_oml(tmp)`, `_load_oml(step)`, and assert `containment_violations([item, *sliders seated at their default x], oml) == 0`.
- [ ] **Step 2: Run** `HOST_PYTEST tests/test_payload_invariant.py` (expected PASS) and `DOCKER_PYTEST tests/test_payload_containment_docker.py` (expected PASS). A failure here is a Task 3/4 bug: fix the code, not the test.
- [ ] **Step 3: Commit** `test: payload placement invariant over the catalogue and enabled layouts`.

### Task 11: Golden re-baseline with reasons

**Files:**
- Modify: `tests/data/golden/propulsion_matching/{g1,g2,g3}/{sizing,layout}.json`, `{g1,g2}/vsp_geometry.json`, `{g1,g1_kit}/kit.json` (`g2/kit.json` only if it moves), `tests/golden.py` (module docstring), `tests/test_layout_golden.py` (docstring), `scripts/regenerate_layout_golden.py` (docstring "the last:"), `tests/test_fpv_isolation.py:32` (`FIXED_WING_GOLDEN_DIGEST`), `tests/data/avionics_baseline.json` (only if `tests/test_avionics.py` fails)
- Create: `docs/superpowers/plans/2026-12-15-payload-placement-rebaseline-notes.md`

- [ ] **Step 1: List what moves.** Run `HOST_PYTEST tests/test_layout_golden.py tests/test_avionics.py tests/test_fpv_isolation.py` and `DOCKER_PYTEST tests/test_layout_golden.py`. Record every failing key. Expect sizing, layout, vsp_geometry and kit to move. If `params` or `jsbsim` move, stop: they are built from saved fixtures, so a move means a bug.
- [ ] **Step 2: Check each move is this feature.** For each moved snapshot, diff old against new. The pod (`fuselage_diameter_m`, `fuselage_length_m`, built pod), the MTOW and its drag chain, the wiring estimate and the kit parts and tubes may move. Kit labels `BW-`, a framed `P-payload`, `ST-ka/b` and `FB-BELLY` may appear. Anything else (for example the payload booking or the propulsion picks unrelated to MTOW) is a bug: fix the code.
- [ ] **Step 3: Regenerate.** On the host, run `/Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python scripts/regenerate_layout_golden.py`. Then, for vsp_geometry, run `docker run --rm --user root -v "$PWD":/app -w /app isr-forge:latest sh -c 'runuser -u forge -- env PATH="$PATH" python scripts/regenerate_layout_golden.py'`. Run `scripts/regenerate_avionics_baseline.py` only if Step 1 showed it failing. Update `FIXED_WING_GOLDEN_DIGEST` from `golden_digest()`.
- [ ] **Step 4: Record the reasons.**
  - Write the notes file in the house style of `2026-12-10-later-queue-rebaseline-notes.md`: one line per moved golden, with before → after for MTOW, pod D × L, built pod and kit pod, and the reason ("payload placement Phase A: the LiDAR/hyperspectral/untyped Custom payload is internal (Decision 1–2), sized into the pod (Decision 4), wired from the constant section, kit window"). It also lists every existing test pin changed in Tasks 3–9, with its reason.
  - Add a sentence to `tests/golden.py`'s docstring, in the house style: "…and for payload placement Phase A (2026-12-15: internal payloads inside the pod, the pod sized for them, the kit's belly window; docs/superpowers/plans/2026-12-15-payload-placement-rebaseline-notes.md)."
  - Add the same pointer to `tests/test_layout_golden.py` and to `scripts/regenerate_layout_golden.py`.
- [ ] **Step 5: Run the full gate.** Run `HOST_PYTEST tests` and `DOCKER_PYTEST tests/test_layout_golden.py tests/test_payload_containment_docker.py tests/test_api_runs_docker.py tests/test_cad_rerun_docker.py`. Expected: PASS.
- [ ] **Step 6: Commit** `test: re-baseline goldens for internal payload placement` (the notes file included).

### Task 12: Docker acceptance run (g2 hyperspectral)

User decision 2026-12-17 (spec Decisions 5-6): the LiDAR is removed and the G1 references carry the NextVision Raptor
(an external chin gimbal), so the acceptance run is G2, whose 3 kg Custom payload is booked in the Hyperspectral
imager's class envelope and rides inside the pod with a belly window.

**Files:**
- Modify: `docs/superpowers/plans/2026-12-15-payload-placement-rebaseline-notes.md` (an "Acceptance run" section)
- Run output: `outputs/payload_a/` (not committed)

- [ ] **Step 1: Write the spec.** Run `mkdir -p outputs/payload_a && chmod a+w outputs/payload_a`. Then write `outputs/payload_a/g2_hyperspectral.json` = `G2_ELECTRIC_VTOL.model_copy(update={"mission_name": "G2 hyperspectral", "payload_sensor_type": "hyperspectral"}).model_dump_json()`.
- [ ] **Step 2: Run** `docker run --rm --user root -v "$PWD":/app -w /app isr-forge:latest sh -c 'runuser -u forge -- env PATH="$PATH" python -m src.main --spec outputs/payload_a/g2_hyperspectral.json --outputs outputs/payload_a/runs'`. Expected: exit 0.
- [ ] **Step 3: Check** the run folder with a short script. Expected:
  - `viewer_model.json`: the part `"payload"`'s vertices all lie within the pod radius at their x;
  - `cad.json`: `collision_count == 0`;
  - `kit/build_sheet.md` (when the run builds a kit; otherwise the run's no-kit reason is recorded): contains
    `"Belly window BW-1:"`;
  - `design_report.md`: contains `"payload pod: the "`;
  - the results headline payload row: contains `"inside the pod, belly window"`.
- [ ] **Step 4: Record the run.** Add the run id, MTOW, sized → built pod, the window size, the growth line quoted verbatim, the SITL result and the command to the notes file. Commit `docs: payload placement Phase A acceptance run`.

---

## Self-review

- **Spec coverage.**
  - Mount from type → T1/T2.
  - Internal on the axis in the constant section, `is_internal`, containment → T3/T4/T10.
  - Pod sizing and kit-pod search → T3 (kit_pod needs no logic change: see Survey corrections).
  - Growth past MAX_POD_GROWTH, reported → T3 (uncapped start) and T8.
  - Packer re-solves → T4.
  - Window → T6/T7.
  - Sheet, API and parser input; default internal nadir box → T2/T9.
  - Invariant → T10. Goldens → T11. Acceptance → T12.
  - Phase B seam → `chin_payload` (T3), pinned by T3/T10.
  - Turret drag, landing line and gimbal station by layout are Phase B: not here.
- **Types.**
  - `PayloadMount`, `mount_of`, `custom_mount`, `requirement_mount`, `is_internal_mount`, `mount_has_window`, `payload(bom, layout, keep_clear, reserve_m)`, `slider_run_m` and `include_payload` are used with the same names in T3–T10.
  - `BellyWindow` and `view_columns` are used in T6/T7/T10.
  - `PodGrowth` and `pod_growth_text(growth, flown_by_closure)` are used in T8.
- **Figures.** Only one new number is not derived: WINDOW_LEDGE_M = MIN_WEB_M. It is flagged as an estimate in code and on the build sheet. Every other value reuses an existing sourced or ruled constant (COMPONENT_GAP_M, RADIAL_FIT_MARGIN, FUSELAGE_CONSTANT_SECTION, MAX_POD_GROWTH, the aero model).

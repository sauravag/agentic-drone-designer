# Later Queue Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the later-queue items A and C–G for ISR-Forge (item B is closed). A makes the sizing model book the
kit's own non-foam structure and moves g1_epp_hand to the NightHawk2-UZ; C closes the G1-class hybrid catalogue gap
with real parts and corrects the genset mass; D makes the root pickers choose the lightest buildable root; E fixes the
SITL trim read; F adds prices and the EPP stroke citation; G replaces two text parsers with structured fields and
fixes the `SelectedBOM` reload.

**Architecture:** Small independent fixes land first (E, G, F, D), each with its own focused tests. C adds sourced
catalogue rows and derives the genset mass from the catalogue. A adds a `sizing.kit_structure` model that the
kit/mass closure uses once, on its first pass, for kit-eligible designs. A final task re-baselines every reference on
the host, in Docker and through Docker `--spec` with SITL.

**Tech Stack:** Python 3, pydantic v2, pytest, build123d (kit), ArduPilot SITL + JSBSim (Docker image
`isr-forge:latest`).

**Spec:** `docs/superpowers/specs/2026-12-10-later-queue-design.md`

## Global Constraints

- Never invent a figure. Each new constant is either sourced (URL or citation, date read) or derived from existing sourced constants, with the derivation written in its comment.
- The LLM model can be changed only from `.env`. No task touches the provider or model settings.
- No secrets in code, data, docs or commits.
- Every golden, pinned value or reference figure that moves gets a recorded reason in `docs/superpowers/plans/2026-12-10-later-queue-rebaseline-notes.md`. The task that moves it creates the file if it is missing and appends one line per move.
- Goldens are regenerated only with `scripts/regenerate_layout_golden.py`. Whenever a golden file changes, the task updates `FIXED_WING_GOLDEN_DIGEST` in `tests/test_fpv_isolation.py`, and the comment there names this branch and the reason.
- `HOST` below means: `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables /Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python -m pytest -q -p no:cacheprovider`, run from `/Users/sauravagarwal/Engineering/agentic-drone-designer-lq`. Per-task runs use focused files; the full host suite (about 85 min) runs only in Task 15.
- `DOCKER` below means: `docker run --rm -v "$PWD":/app -w /app isr-forge:latest python -m pytest -q -p no:cacheprovider` (full suite, about 2.7 h; Task 15 only).
- Commit messages are `<type>: <description>` and end with the attribution lines the executor's session gives. Do not push.
- Ordering: E, G, F, D, then C (research → rows → genset), then A (model → swap → closure check), then the re-baseline.

## Review Focus

1. Custom `FabricationSettings` (another `glue_fraction` or other tube stock): the kit-structure model must book with the run's settings, not the defaults. Covered in Task 12, `test_kit_structure_books_with_the_runs_fabrication_settings`.
2. A kit-eligible design whose kit-structure re-size lands above the Group 2 line (24.95 kg) keeps the plain state and is reported as it is today; it must never raise. Covered in Task 12, `test_kit_model_resize_past_group2_keeps_the_plain_state`.
3. Saved records written before this branch (a `bom.json` carrying `total_hardware_mass_kg`, a `cost.json` without `price_caution`, a `sizing.json` without `power_module_gap`) load and render the same markers and notes as before. Covered in Tasks 2–4 (the `legacy` tests).
4. A SITL flight that never overspeeds keeps today's timing; one whose airspeed never comes down raises a readable `SitlFlightError`, not a stall. Covered in Task 1.
5. Stock where OD order differs from mass order: the root pickers choose the lightest buildable root, ties go to the smaller OD, and the refusal stays the OD-first message when nothing builds. Covered in Tasks 7–8.

---

### Task 1: SITL trim read after the take-off overspeed bleeds off (item E)

**Files:**
- Modify: `src/tools/flight_control/flight_test.py:33` (constants), `:269-280` (`_enter_cruise`)
- Test: `tests/test_sitl_validation.py`

**Interfaces:**
- Consumes: `SitlPilot.require(sim_seconds, until, what)`, `FlightLog`, `Sample`, `_hold_trim_in_fbwa`.
- Produces: `CRUISE_CAPTURE_TIMEOUT_S: Final[float] = TAKEOFF_TIMEOUT_S` (comment: reuses the one-phase budget, no new figure); `_cruise_captured(pilot: SitlPilot, params: Mapping[str, float]) -> Callable[[], bool]` (true once `pilot.airspeed <= params["AIRSPEED_CRUISE"]`). `_enter_cruise` requires it (what: `"airspeed down to the cruise airspeed {AIRSPEED_CRUISE} m/s after the take-off"`) after FBWB (and after the quadplane transition), then waits `CRUISE_SETTLE_S` as today.

- [ ] **Step 1: Write the failing tests**

Add a duck-typed `_ScriptedPilot` to the test file. It needs `t_s`, `airspeed`, `rc` (list of 4 ints), `log: ft.FlightLog`, `mode`; `wait(sim_seconds, until=None, what="") -> bool` and `require(...)`, which advance 0.04 s per step and append `ft.Sample` from `profile(t) -> (airspeed, throttle_pct)`, with `require` raising `ft.SitlFlightError("timed out ...")` like the real one; `set_rc(ch, pwm) -> float`; and `set_mode(name)`. The params are `{"AIRSPEED_MIN": 13.0, "AIRSPEED_MAX": 21.4, "AIRSPEED_CRUISE": 18.0, "PTCH_LIM_MAX_DEG": 20.0, "PTCH_LIM_MIN_DEG": 20.0}`.

```python
def test_trim_throttle_is_read_after_the_take_off_overspeed_bleeds_off() -> None:
    # 25.9 m/s falling to 18.0 m/s over 40 s at 1 % throttle (TECS bleeding energy), then 18.0 m/s at 49 %
    pilot = _ScriptedPilot(lambda t: (25.9 - 7.9 * min(t, 40.0) / 40.0, 1.0 if t < 40.0 else 49.0))
    ft._enter_cruise(pilot, PARAMS, is_quadplane=False)
    ft._hold_trim_in_fbwa(pilot, PARAMS)
    assert pilot.log.trim_throttle_pct == pytest.approx(49.0, abs=0.5)

def test_a_take_off_at_cruise_speed_keeps_todays_settle_time() -> None:
    pilot = _ScriptedPilot(lambda t: (17.5, 45.0))
    ft._enter_cruise(pilot, PARAMS, is_quadplane=False)
    assert pilot.t_s == pytest.approx(ft.CRUISE_SETTLE_S, abs=0.1)

def test_cruise_capture_timeout_is_a_readable_flight_error() -> None:
    pilot = _ScriptedPilot(lambda t: (25.9, 1.0))
    with pytest.raises(ft.SitlFlightError, match="down to the cruise airspeed"):
        ft._enter_cruise(pilot, PARAMS, is_quadplane=False)
```

- [ ] **Step 2: Run them and see them fail**

Run: `HOST tests/test_sitl_validation.py -k "trim_throttle_is_read or cruise_speed_keeps or capture_timeout"`
Expected: the first test FAILS (trim about 1 %) and the third FAILS (no error raised).

- [ ] **Step 3: Implement `_cruise_captured` and the capture in `_enter_cruise`**, as in Interfaces. Update the module docstring sequence line: "FBWB → airspeed down to cruise → trim at cruise".

- [ ] **Step 4: Run the file**

Run: `HOST tests/test_sitl_validation.py tests/test_sitl_rc_loss.py`
Expected: PASS (the Docker-marked tests skip on the host).

- [ ] **Step 5: Commit**

```bash
git add src/tools/flight_control/flight_test.py tests/test_sitl_validation.py
git commit -m "fix: read SITL trim only after the take-off overspeed bleeds off"
```

### Task 2: `SelectedBOM` loads its own saved `bom.json` (item G1)

**Files:**
- Modify: `src/schemas/components.py:318-380`
- Test: `tests/test_schemas.py`

**Interfaces:**
- Produces: `HARDWARE_MASS_KEY: Final[str] = "total_hardware_mass_kg"`; `HARDWARE_MASS_REL_TOL: Final[float] = 1e-9` (comment: the JSON float round trip, the same basis as `fpv_state.AIR_MASS_REL_TOL`); a `@model_validator(mode="wrap")` `SelectedBOM._saved_hardware_mass` that mirrors `FpvBOM._saved_air_mass`.

- [ ] **Step 1: Write the failing tests**

```python
SAVED_G1_BOM = Path(__file__).parent / "data" / "flight_control" / "g1" / "bom.json"

def test_saved_bom_json_with_its_computed_total_loads_back() -> None:
    bom = SelectedBOM.model_validate_json(SAVED_G1_BOM.read_text())
    assert SelectedBOM.model_validate_json(bom.model_dump_json()) == bom

def test_saved_bom_with_a_different_total_is_refused() -> None:
    data = json.loads(SelectedBOM.model_validate_json(SAVED_G1_BOM.read_text()).model_dump_json())
    data["total_hardware_mass_kg"] += 0.1
    with pytest.raises(ValidationError, match="total_hardware_mass_kg"):
        SelectedBOM.model_validate(data)
```

- [ ] **Step 2: Run them and see them fail**

Run: `HOST tests/test_schemas.py -k saved_bom`
Expected: the first FAILS ("Extra inputs are not permitted").

- [ ] **Step 3: Implement the wrap validator.**
- [ ] **Step 4: Run** `HOST tests/test_schemas.py tests/test_fpv_isolation.py tests/test_design_archive.py`. Expected: PASS.
- [ ] **Step 5: Commit** `fix: SelectedBOM accepts its saved computed total when it matches`.

### Task 3: Structured price caution on cost lines (item G2)

**Files:**
- Modify: `src/schemas/cost.py:34-62` (`CostLine`), `src/tools/cost/rules.py:23-24, 90-112`, `src/ui/cost_presenters.py:10, 63-68`
- Test: `tests/test_cost_rules.py`, `tests/test_cost_ui.py`

**Interfaces:**
- Produces: `CAUTION_FLAG_PREFIX` moves to `src/schemas/cost.py` (`rules` imports it from there; the schema must not import `src.tools`); `CostLine.price_caution: bool = False`; `CostLine._legacy_price_caution` (`mode="before"`: a dict without the key gets `any(flag.startswith(CAUTION_FLAG_PREFIX) for flag in cost_flags)`, the only text read, for records saved before the field); `rules.row_is_cautioned(row: PriceRow) -> bool` (any `CAUTION_PHRASES` phrase in `row.notes.casefold()`), used by `source_flags`, `caution_fallback_flags` and `line`; `line(...)` sets `price_caution=any(row_is_cautioned(r) for r in total.sources)`; `cost_cell` reads `ln.price_caution`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_cost_rules.py
def test_line_from_a_cautioned_row_sets_price_caution(): ...   # a PriceRow whose notes hold a CAUTION_PHRASES phrase -> line(...).price_caution is True
def test_line_from_clean_rows_has_no_price_caution(): ...      # -> False
# tests/test_cost_ui.py
def test_cost_cell_marker_reads_the_structured_field(est, bom):
    line = next(ln for ln in est.lines if ln.bom_field == "cruise_motor")
    texty = est.model_copy(update={"lines": [line.model_copy(update={"cost_flags": ("price note: x (y)",), "price_caution": False})]})
    assert PRICE_NOTE_MARKER not in cost_cell(texty, "cruise_motor")
    flagged = est.model_copy(update={"lines": [line.model_copy(update={"cost_flags": (), "price_caution": True})]})
    assert cost_cell(flagged, "cruise_motor").endswith(PRICE_NOTE_MARKER)
def test_legacy_cost_line_derives_price_caution_from_its_flags():
    data = {**MINIMAL_LINE, "cost_flags": ["price note: refurbished (X)"]}   # no "price_caution" key
    assert CostLine.model_validate(data).price_caution is True
```

- [ ] **Step 2: Run them and see them fail**: `HOST tests/test_cost_rules.py tests/test_cost_ui.py -k "price_caution or structured_field"`. Expected: FAIL (no field).
- [ ] **Step 3: Implement** as in Interfaces.
- [ ] **Step 4: Run** `HOST tests/test_cost_rules.py tests/test_cost_ui.py tests/test_catalogue_prices.py tests/test_cost_final_review.py tests/test_cost_estimate.py`. Expected: PASS.
- [ ] **Step 5: Commit** `refactor: price caution is a CostLine field, not a flag prefix`.

### Task 4: Structured power-module gap (item G3)

**Files:**
- Modify: `src/schemas/avionics_set.py:35-57`; `src/tools/electrical/avionics_set.py:48-52, 106-129, 200-221`; `src/ui/electrical_presenters.py:18, 68-81`; `src/ui/results_panel.py:39`; `src/agent/report.py:213`
- Regenerate: `tests/data/golden/propulsion_matching/{g1,g2,g3}/sizing.json` (one new key), `FIXED_WING_GOLDEN_DIGEST`
- Test: `tests/test_avionics_report.py`, `tests/test_avionics_set.py`

**Interfaces:**
- Produces: `PowerModuleGap = Literal["low_bus", "hv_bus", "over_current"]` and the note templates `LOW_BUS_NOTE`, `HV_BUS_NOTE` and `OVER_CURRENT_NOTE` move to `src/schemas/avionics_set.py` (`tools.electrical.avionics_set` re-imports them); `AvionicsSet.power_module_gap: Optional[PowerModuleGap] = None`, with a legacy `mode="before"` validator (a dict without the key derives it from `notes` by template head, once); `@dataclass(frozen=True) PowerModuleChoice(module: PowerModule, notes: tuple[str, ...], gap: Optional[PowerModuleGap])`; `choose_power_module(...same args as select_power_module) -> PowerModuleChoice` holds today's logic; `select_power_module(...)` stays as `(choice.module, choice.notes)` for its 20 call sites; `select_avionics` sets `power_module_gap=choice.gap` and `builder_supplied_sensing=choice.gap is not None` (the stored field stays; its key is in every saved sizing); `electrical_presenters.power_module_gap_of(sizing: SizingOutput) -> Optional[PowerModuleGap]`; `avionics_note_lines(bom, rails=(), cost=None, power_module_gap: Optional[PowerModuleGap] = None)` adds the DC-DC line for `"hv_bus"`, the current-sensor line for `"over_current"`, and `SCALING_LINE` for either, with no `startswith`.

- [ ] **Step 1: Write the failing tests**

```python
def test_dc_dc_line_follows_the_structured_hv_bus_gap(bom):   # notes () + gap "hv_bus" -> DC-DC and scaling lines present
def test_current_sensor_line_follows_the_over_current_gap(bom):
def test_note_text_alone_no_longer_adds_the_dc_dc_line(bom):  # notes hold HV_BUS_NOTE text, gap None -> no DC-DC line
def test_legacy_avionics_set_derives_its_gap_from_its_notes():  # a dumped set with the key removed and an HV note -> "hv_bus"
def test_choose_power_module_reports_the_hv_bus_gap():           # bus above every module -> gap "hv_bus", notes as today
```

- [ ] **Step 2: Run them and see them fail**: `HOST tests/test_avionics_report.py tests/test_avionics_set.py -k "gap or dc_dc_line or choose_power"`. Expected: FAIL.
- [ ] **Step 3: Implement** as in Interfaces. Update the existing `avionics_note_lines` call sites in `tests/test_avionics_report.py` that expect a DC-DC or current-sensor line so they pass `power_module_gap=power_module_gap_of(sizing)`.
- [ ] **Step 4: Regenerate the sizing goldens** with `/Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python scripts/regenerate_layout_golden.py`. `git diff --stat tests/data/golden` must show only `sizing.json` files, each with one added `power_module_gap` line. Update `FIXED_WING_GOLDEN_DIGEST` and append a note line: "G3: sizing goldens gain `power_module_gap` (structured field, no value moved)".
- [ ] **Step 5: Run** `HOST tests/test_avionics_report.py tests/test_avionics_set.py tests/test_power_module_interface.py tests/test_power_module_min_voltage.py tests/test_layout_golden.py tests/test_fpv_isolation.py tests/test_supply_rails.py tests/test_final_review_minors.py`. Expected: PASS.
- [ ] **Step 6: Commit** `refactor: the power-module gap is a structured AvionicsSet field`.

### Task 5: g1 2S price rows; the ESC stays unpriced with its reason (item F, prices)

**Files:**
- Modify: `data/prices/motors.csv`, `data/prices/electrical.csv`, `data/prices/pack_assembly.csv` (rows copied verbatim from the scratchpad `research/findings.md`, section 1); `docs/research/2026-12-02-cost-comparables.md` (new section "2S cruise ESC (2026-12-10): no sourced row", listing the Hobbywing SkyWalker V2 60A/80A 3-6S, SkyWalker 60A UBEC 3-6S and the car-ESC findings with URLs and read dates, and the ruling: keep "no estimate"); `docs/research/2026-12-02-g1-cost-worked-example.md` (the g1 lines and totals, recomputed)
- Test: `tests/test_cost_references.py`

**Interfaces:**
- Consumes: `estimate_cost`, `PACK_BOARD_LABEL`, the `cruise_motor` / `cruise_esc` `bom_field`s and the `connector:XT90` item key.
- Produces: data only; `CATALOG_VERSION` stays 19 (price rows are not seeded rows).

- [ ] **Step 1: Write the failing tests**

```python
def test_g1_2s_motor_bms_and_xt90_lines_are_priced(designs, prices):
    est = _estimate(designs, "g1", prices)
    for pick in (lambda ln: ln.bom_field == "cruise_motor", lambda ln: ln.label == PACK_BOARD_LABEL,
                 lambda ln: ln.item == "connector:XT90"):
        line = next(ln for ln in est.lines if pick(ln))
        assert line.is_priced and line.cost_sources
def test_g1_2s_cruise_esc_stays_no_estimate(designs, prices):
    line = next(ln for ln in _estimate(designs, "g1", prices).lines if ln.bom_field == "cruise_esc")
    assert not line.is_priced and "no estimate" in line.cost_flags
```

- [ ] **Step 2: Run them and see them fail**: `HOST tests/test_cost_references.py -k g1_2s`. Expected: the first FAILS.
- [ ] **Step 3: Add the six rows and the research section; update the worked example from the new estimate.**
- [ ] **Step 4: Run** `HOST tests/test_cost_references.py tests/test_price_list.py tests/test_catalogue_prices.py tests/test_cost_estimate.py`. Expected: PASS (`test_g1_worked_example_matches_the_estimate` checks the updated document).
- [ ] **Step 5: Commit** `feat: price the g1 2S motor, BMS and XT90; record why the 2S ESC stays unpriced`.

### Task 6: Cite the EPP crush stroke (item F, citation)

**Files:**
- Modify: `src/tools/structures/foam_impact.py:31-32` (comments); `src/tools/fabrication/foam_assumptions.py:43-48` (two sentences)
- Test: `tests/test_foam_export.py:133-140`, the comment in `tests/test_foam_checks.py:62`

**Interfaces:**
- Produces: `EPP_STROKE_SOURCE: Final[str] = "Xing et al., Polymers 15(9) 2059 (2023), Table 1, DOI 10.3390/polym15092059"` in `foam_impact.py`. Each constant's comment: `0.5  # below the quasi-static densification strain 0.60-0.66 of 45 and 60 kg/m3 EPP (EPP_STROKE_SOURCE): conservative`. The two report sentences end "(conservative: below the 0.60–0.66 densification strain measured for 45–60 kg/m³ EPP, {EPP_STROKE_SOURCE})".

- [ ] **Step 1: Change the test's expected strings**: replace `"crush stroke is unsourced"` with `"Xing et al."` and `"conservative"`, and add `assert "unsourced" not in text`.
- [ ] **Step 2: Run** `HOST tests/test_foam_export.py::test_epp_estimates_match_the_model_constants`. Expected: FAIL.
- [ ] **Step 3: Implement** the constant and the two sentences; the values stay 0.5.
- [ ] **Step 4: Run** `HOST tests/test_foam_export.py tests/test_foam_checks.py tests/test_belly_landing.py`. Expected: PASS.
- [ ] **Step 5: Commit** `docs: cite the EPP crush stroke as conservative (Xing et al. 2023)`.

### Task 7: Shared root selector; the built-up wing root and the socket (item D, part 1)

**Files:**
- Modify: `src/tools/fabrication/tubes.py:541-551` (`pick_socket`), `:603-642` (`plan_spar`), plus new functions; `src/tools/fabrication/build_kit.py:490-536` (`kit_spar_plan`, `stiffened_spar_plan`); `src/tools/fabrication/kit_pod.py:96-123` (`_wing_box_floor_m`)
- Test: `tests/test_lightest_stock.py`, `tests/test_dbox_ladder.py`

**Interfaces:**
- Produces, in `tubes.py`:
  - `root_candidates(depth_m: float, cases: tuple[LoadCase, ...], settings: FabricationSettings) -> tuple[TubeStock, ...]`: every stock tube no wider than the depth that passes the cases, in `settings.tubes` (OD) order.
  - `lightest_buildable(roots: Sequence[TubeStock], build: Callable[[TubeStock], T], mass_kg: Callable[[T], float]) -> T`: runs `build` on each root, skips the roots whose build raises `KitUnavailable`, and returns the built result with the least `mass_kg`, ties to the smaller root OD. When none builds it re-raises the first root's `KitUnavailable`; when `roots` is empty it raises `KitUnavailable` with today's `_unavailable_at` message (the caller passes it).
  - `plan_spar(..., root: Optional[TubeStock] = None)`: a forced root skips the pick, and the rest is unchanged.
  - `pick_socket` ranks the sleeving tubes `lightest_first`; the docstring is unchanged.
- Produces, in `build_kit.py`: `kit_spar_plan(..., root: Optional[TubeStock] = None)` (passed through); `wing_spar_choice(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, settings: FabricationSettings, *, strict_pin: bool = True) -> SparPlan`. It selects with `lightest_buildable` over `root_candidates` at the joint. `build(root)` = `kit_spar_plan(root=root)`, then `stiffen_spar` (as in `stiffened_spar_plan`), then `_overwrap(layout, spar, plate_loads(sizing, settings), settings)` (the fit is the check); `mass_kg` = `wing_spar_mass_kg(plan, settings)` + overwrap mass + D-box sheet mass (`areal_density_kg_m2("dbox", ...)` × the D-box area `_dbox` uses). For an EPP wing it delegates to `epp_kit.epp_spar_plan` (Task 8). `stiffened_spar_plan` returns `wing_spar_choice(...)` with its rib-station step unchanged.
- `kit_pod._wing_box_floor_m` computes its floor from `wing_spar_choice(..., strict_pin=False)`, so the pod search sees the root the kit builds.

- [ ] **Step 1: Pin today's references before any change**: on this commit, record the root tube (OD × ID) and the socket of `stiffened_spar_plan` at the default station for g1, g1_vtail and g1_hand (use `tests/as_built_fixtures.py` or `default_station_kit`), as `REFERENCE_ROOTS` in `tests/test_lightest_stock.py`.
- [ ] **Step 2: Write the failing tests**

```python
def test_lightest_buildable_skips_a_root_the_chain_refuses():          # build raises for the first, passes the second -> second
def test_lightest_buildable_picks_the_lighter_of_two_buildable_roots():  # mass 0.3 vs 0.2 -> the 0.2 one, though it is wider
def test_lightest_buildable_breaks_a_mass_tie_by_the_smaller_diameter():
def test_lightest_buildable_reraises_the_od_first_refusal():            # all raise -> the message of roots[0]
def test_pick_socket_takes_the_lightest_sleeving_tube():                 # custom stock: a thick-wall sleeve listed before a thin one
def test_custom_stock_where_od_order_is_not_mass_order_builds_the_lighter_root(): # FabricationSettings(tubes=...) where the narrower root needs a D-box and the wider one does not
@pytest.mark.parametrize("case", ["g1", "g1_vtail", "g1_hand"])
def test_the_references_keep_their_wing_root(case): # REFERENCE_ROOTS
```

- [ ] **Step 3: Run them and see them fail**: `HOST tests/test_lightest_stock.py`. Expected: FAIL (no `lightest_buildable`); the reference test passes on the old code.
- [ ] **Step 4: Implement** as in Interfaces.
- [ ] **Step 5: Run** `HOST tests/test_lightest_stock.py tests/test_dbox_ladder.py tests/test_fabrication_tubes.py tests/test_kit_gate.py tests/test_pin_station.py tests/test_layout_golden.py tests/test_fpv_isolation.py`. Expected: PASS, and the golden digest is unchanged. Note the time of `tests/test_kit_gate.py` before and after in the notes (the pod search now stiffens per root).
- [ ] **Step 6: Commit** `feat: wing root is the lightest that passes the whole kit chain (K-36)`.

### Task 8: EPP spar and lift boom pick the lightest buildable option (item D, part 2)

**Files:**
- Modify: `src/tools/structures/spar_tube.py:207-240` (`epp_wing_spar`, `socket_tube`); `src/tools/fabrication/epp_kit.py:70-82`; `src/tools/fabrication/tubes.py:295-307` (`lift_boom_tube`); `src/tools/fabrication/boom_parts.py:267-272` (`_lift_tube`) and its clamp call
- Test: `tests/test_epp_stiffness.py`, `tests/test_lightest_stock.py`, `tests/test_fabrication_tubes.py`

**Interfaces:**
- Consumes: `lightest_buildable` (Task 7), `check_insertion`, `pick_socket`.
- Produces:
  - `epp_wing_spar` tries every telescoping spar that passes stiffness, then `socket_tube` and `check_insertion(wing.joint_y_m, root, settings)` (raising `KitUnavailable` → skip). It returns the least `WingSpar.mass_kg(settings)`, ties to the smaller root OD. With none, it raises `SparTubeError` with today's `_wing_failure` text, or the first socket/insertion refusal when only those failed. `epp_spar_plan` no longer calls `check_insertion` (it moved), and still runs `place_pin`.
  - `lift_boom_candidates(thrust_n: float, arm_m: float, max_diameter_m: float, settings: FabricationSettings) -> list[TubeStock]`: the stress- and deflection-passing tubes, `lightest_first`. `lift_boom_tube` = the first of them, or today's `_lift_boom_failure`.
  - `boom_parts` selects each lift boom with `lightest_buildable(candidates, build=lambda t: (t, _clamp(boom, t, layout, spar, ...)), mass_kg=lambda r: r[0].area_m2)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_epp_spar_skips_a_root_whose_socket_cannot_be_made(monkeypatch): # pick_socket raises for the first passing root -> the next root, not SparTubeError
def test_epp_spar_skips_a_root_too_long_for_the_insertion():           # joint_y_m below 3 x the first root's OD
def test_epp_spar_returns_the_lightest_passing_spar():                  # custom stock where a wider root is lighter
def test_lift_boom_skips_a_tube_whose_clamp_cannot_be_cut(monkeypatch)
def test_lift_boom_candidates_rank_lightest_first()
```

Plus the guard: `tests/test_epp_performance.py` stays green (the g1_epp_hand spar pins). Task 13 moves those pins onto a local Raptor variant.

- [ ] **Step 2: Run them and see them fail**: `HOST tests/test_epp_stiffness.py tests/test_lightest_stock.py -k "epp_spar or lift_boom"`.
- [ ] **Step 3: Implement** as in Interfaces.
- [ ] **Step 4: Run** `HOST tests/test_epp_stiffness.py tests/test_epp_sizing.py tests/test_epp_performance.py tests/test_lightest_stock.py tests/test_fabrication_tubes.py tests/test_foam_parts.py tests/test_layout_golden.py tests/test_fpv_isolation.py`. Expected: PASS, golden digest unchanged.
- [ ] **Step 5: Commit** `feat: EPP spar and lift boom take the lightest option that passes every check (K-36)`.

### Task 9: Research real small-hybrid parts (item C, step 1)

**Files:**
- Create: `docs/research/2026-12-10-hybrid-small-parts.md`

**Interfaces:**
- Produces: a table per class for Task 10. (a) Gensets ≤ 1 kW with a regulated 4S/5S output (14.8–18.5 V nominal): name, vendor, mass_kg, continuous_power_w, bsfc if stated, output_voltage_v, dimensions, URL, date read. (b) 1806–2814-class motors rated for 6S: name, vendor, mass_kg, KV, voltage rating, max/continuous power, stator, dimensions, URL, date read. Then a verdict line: "rows for Task 10: N" or "none found: the gap stays".

- [ ] **Step 1: Search vendor pages** (no figure from search snippets alone; a page must be read, as in `research/findings.md`). Record every candidate read, including rejects and why.
- [ ] **Step 2: Reproduce the gap on this commit** and paste the failure text into the document: `size_aircraft(G1_ELECTRIC_FW.model_copy(update={"endurance_hours": 4.0, "propulsion_type": "auto"}))`. Expected: "Neither powertrain closes the mission: ... motor voltage rating below the charged pack ...".
- [ ] **Step 3: Commit** `docs: small-hybrid parts research (sourced rows or the gap)`.

### Task 10: Sourced catalogue rows for the G1-class hybrid (item C, step 2). Skip if Task 9 found none.

**Files:**
- Modify: `src/tools/database/seed_data.py:46-58` (`CATALOG_VERSION` 19 → 20 with comment "20: sourced 6S small motors / 4S-5S small gensets, later-queue C"), `:87-104` (`CRUISE_MOTORS`) and/or `:200-216` (`ICE_GENERATORS`), `:132-168` (`DERIVED_MOTOR_RATINGS`, regenerated by `python -m src.tools.propulsion.motor_ratings`)
- Test: `tests/test_database.py`, `tests/test_motor_ratings.py`, `tests/test_propulsion_matching.py`

**Interfaces:**
- Consumes: Task 9's tables (a row only from a read page; a source comment on each row: URL and date).
- Produces: catalogue rows; `CATALOG_VERSION = 20`.

- [ ] **Step 1: Write the failing tests**

```python
def test_sourced_small_hybrid_rows_are_in_the_catalogue(tmp_path):  # each Task 9 row name is in its table
def test_g1_class_hybrid_fallback_matches_a_powertrain():            # the Task 9 reproduction closes as series_hybrid
```

If the reproduction still fails after the rows (another rule limits it), replace the second test with `test_g1_class_hybrid_failure_names_its_limit`, which asserts the new limiting rule's text, and record it in the notes.

- [ ] **Step 2: Run them and see them fail**: `HOST tests/test_database.py tests/test_propulsion_matching.py -k "small_hybrid or g1_class_hybrid"`.
- [ ] **Step 3: Add the rows, regenerate the derived ratings, bump the version.**
- [ ] **Step 4: Run** `HOST tests/test_database.py tests/test_motor_ratings.py tests/test_propulsion_matching.py tests/test_matched_at_own_mass.py tests/test_layout_golden.py tests/test_fpv_isolation.py`. If a reference re-matches onto a new motor (Open question 2), regenerate the goldens, update the digest, and record the move with its reason ("re-matched onto <row>, lighter and passing every rule").
- [ ] **Step 5: Commit** `feat: sourced small-hybrid catalogue rows (catalogue 20)`.

### Task 11: Genset mass from the catalogue's own rows (item C, step 3)

**Files:**
- Create: `src/tools/sizing/genset_mass.py`
- Modify: `src/tools/sizing/mass_model.py:76, 347` (remove `GENSET_W_PER_KG`); `src/tools/sizing/mission_profile.py:16, 190`
- Regenerate: the g3 sizing and layout goldens, `tests/data/avionics_baseline.json` (`scripts/regenerate_avionics_baseline.py`), the digest
- Test: `tests/test_genset_mass.py` (new), `tests/test_sizing.py`

**Interfaces:**
- Consumes: `seed_data.ICE_GENERATORS` (base rows) and the Task 10 rows.
- Produces:
  - `genset_mass_kg(power_w: float) -> float`: piecewise-linear in (continuous_power_w, mass_kg) over the base rows, sorted by power; below the smallest row, that row's mass; above the largest row, power × (largest mass / largest power). It raises `ValueError` for a non-finite or negative power.
  - `GENSET_MARGINAL_KG_PER_W: Final[float]`: the least-squares slope of mass on power over the same rows, computed at import (derivation in the docstring).
  - `_propulsion_mass` books `generator = genset_mass_kg(MATCH_MARGIN * loads.generator_power_w)` (0 at 0 W).
  - `hotel_energy_kg_per_w` uses `MATCH_MARGIN * GENERATOR_MARGIN * GENSET_MARGINAL_KG_PER_W`.

- [ ] **Step 1: Write the failing tests**

```python
def test_genset_mass_is_the_catalogue_row_at_a_row_power():          # 350 W -> 1.6 kg; 1000 W -> 3.0 kg
def test_genset_mass_interpolates_between_rows():                     # 475 W -> 2.0 kg
def test_genset_mass_is_floored_at_the_smallest_row():               # 100 W -> 1.6 kg
def test_genset_mass_extrapolates_at_the_largest_rows_specific_power()
def test_genset_mass_rejects_a_negative_power()
def test_sized_genset_mass_tracks_the_matched_genset(tmp_path):       # g3: |sized generator - BOM genset mass| <= the gap to the next row
```

- [ ] **Step 2: Run them and see them fail**: `HOST tests/test_genset_mass.py`.
- [ ] **Step 3: Implement**, then regenerate the g3 goldens and the avionics baseline. Record: "g3: genset booked from the catalogue rows instead of the unsourced 700 W/kg; MTOW a → b kg".
- [ ] **Step 4: Run** `HOST tests/test_genset_mass.py tests/test_sizing.py tests/test_layout_golden.py tests/test_fpv_isolation.py tests/test_avionics.py tests/test_propulsion_loop.py`. Expected: PASS.
- [ ] **Step 5: Commit** `fix: size the genset from the catalogue rows, not an unsourced 700 W/kg`.

### Task 12: Kit-structure sizing model (item A, model fix)

**Files:**
- Create: `src/tools/sizing/kit_structure.py`, `scripts/derive_kit_pod_density.py`
- Modify: `src/tools/sizing/mass_model.py:298-333` (`_epp_structure_mass` also returns its spar masses; `_structure_mass(..., kit: Optional[KitStructure] = None)`), `:367-382` (`empty_mass_breakdown(..., kit=None)`); `src/tools/sizing/mission_solver.py:115-130` (`_Design.kit_structure`), `:209-247` (`_drag_pod_m` uses the kit pod), `:317-357`, `:630-677` (`size_aircraft(..., kit_structure: Optional[KitStructure] = None)` threaded like `built`); `src/tools/as_built/closure.py:194-212` (`_pass`)
- Test: `tests/test_kit_structure.py` (new), `tests/test_as_built_closure.py`

**Interfaces:**
- Consumes: `kit_fuselage_diameter_m(sizing, bom, settings, anchor_m)`, `boom_tube`, `tail_boom_diameter_m`, `FUSELAGE_WETTED_FACTOR`, `FabricationSettings` (`glue_fraction`, `fuselage_cover_kg_m2`, `film_kg_m2`, `carbon_density_kg_m3`).
- Produces, in `kit_structure.py`:
  - `@dataclass(frozen=True) KitStructure(settings: FabricationSettings, pod_floor_m: float)` (`pod_floor_m` positive and finite, else `ValueError`).
  - `KIT_POD_AREAL_DENSITY_KG_M2: Final[float]`: the value `scripts/derive_kit_pod_density.py` prints, with the comment "mean over the kit-built references at their closed state of ledger `fuselage` / (pi D L FUSELAGE_WETTED_FACTOR): 3 mm birch formers, crutch, plates and bulkheads at BIRCH_DENSITY_KG_M3, balsa stringers, the 0.24 kg/m2 cover; per-reference values ...; master 7cea206".
  - `kit_pod_diameter_m(sized_diameter_m: float, kit: KitStructure) -> float` = max of the two.
  - `kit_structure_items(geom: Geometry, booms: Sequence[BoomSet], wing_kg: float, tail_kg: float, glued_wing_kg: float, glued_tail_kg: float, kit: KitStructure) -> dict[str, float]`. Its keys are `fuselage` (density × wetted area at the kit pod), `tail_boom` (R13 tube: `boom_tube(tail_boom_diameter_m(pod), settings).area_m2` × length × `carbon_density_kg_m3`; absent when there is no tail boom) and `glue_hardware` (`glue_fraction` × [(density − `fuselage_cover_kg_m2`) × wetted area + tail_boom + glued_wing + glued_tail]). `glued_wing`/`glued_tail` are the spar masses for EPP, or for built-up the item less `2 × film_kg_m2 × area`. Lift booms are untouched.
- `closure._pass`: when `sized_on is None` and the plain state is `kit_eligible`, it computes `pod = kit_fuselage_diameter_m(sizing, bom, settings, anchor_m=anchor)`, re-sizes with `KitStructure(inputs.settings, pod)`, and re-selects the BOM. If that sizing is `kit_eligible`, the pass continues on it (the anchor stays the plain state's); otherwise the plain state stands. The structure note gains "first pass sized on the kit-structure model (pod X mm)".

- [ ] **Step 1: Write the derivation script and run it on this commit**: `/Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python scripts/derive_kit_pod_density.py`. It prints the per-reference values and their mean for g1, g1_vtail, g1_hand and g1_epp_hand. Expected: about 1.5 kg/m² (the investigation measured 1.51 on g1_epp_hand). Put the printed mean into the constant.
- [ ] **Step 2: Write the failing tests**

```python
def test_pod_is_booked_at_the_kit_floor_when_it_is_wider()
def test_pod_keeps_the_sized_diameter_when_the_floor_is_narrower()
def test_tail_boom_is_booked_at_the_r13_stock_tube()          # pod 0.1656 m -> boom_tube(0.25 x 0.1656) = 40x36 mm, 0.382 kg/m x length
def test_glue_is_booked_at_the_kit_fraction_of_the_glued_structure()
def test_kit_structure_books_with_the_runs_fabrication_settings()   # glue_fraction 0 -> glue 0; Review Focus 1
def test_pod_areal_density_matches_the_kit_pods(db)                 # guard: the script's mean, recomputed, == the constant to 3 s.f.
def test_rejects_a_non_positive_pod_floor()
# tests/test_as_built_closure.py
def test_first_pass_resizes_kit_designs_on_the_kit_structure_model(db)  # g1_vtail: the first state's breakdown has glue_hardware > 0 and the note
def test_group3_designs_skip_the_kit_structure_resize(db)               # g3: one sizing on pass 1, MTOW equals size_aircraft(CASES["g3"])
def test_kit_model_resize_past_group2_keeps_the_plain_state(monkeypatch, db)  # Review Focus 2
```

- [ ] **Step 3: Run them and see them fail**: `HOST tests/test_kit_structure.py tests/test_as_built_closure.py -k "kit_structure or kit_floor or r13 or glue or areal or group3 or past_group2"`.
- [ ] **Step 4: Implement** as in Interfaces. `size_aircraft` without `kit_structure` must stay bit-identical: `tests/test_layout_golden.py` g2 and g3 stay green.
- [ ] **Step 5: Run** `HOST tests/test_kit_structure.py tests/test_as_built_closure.py tests/test_sizing.py tests/test_epp_sizing.py tests/test_as_built_ledger.py`. Expected: PASS. `test_reference_agreement.py`, `test_as_built_gate.py` and the g1 golden may now fail; Task 14 re-pins them. Record each failing test name in the notes under "moved by A, re-pinned in Task 14".
- [ ] **Step 6: Commit** `feat: kit-built designs size on the kit's own pod, boom and glue`.

### Task 13: g1_epp_hand flies the NextVision NightHawk2-UZ (item A, example swap; user decision)

**Files:**
- Modify: `src/ui/examples.py:43-57` (`EPP_PAYLOAD_MODEL = "NextVision NightHawk2-UZ"`, `EPP_PAYLOAD_KG = 0.32`, `EPP_PAYLOAD_W = 6.0`, comment: the user's decision of 2026-12-10, the Raptor mission not closing on the kit's real masses, and the payload_catalog datasheet values); `tests/test_sizing.py:289-297`; `tests/test_epp_performance.py` (pins kept on `RAPTOR_EPP_HAND = G1_EPP_HAND.model_copy(update={"payload_model": "NextVision Raptor", "payload_mass_kg": 0.64, "payload_power_w": 7.0})`, a test input); comments in `tests/test_cost_wiring.py:64`, `tests/test_foam_parts.py:60`, `tests/test_foam_checks.py:232`
- Test: `tests/test_sizing.py`, `tests/test_payload_booking.py`, `tests/test_epp_performance.py`

**Interfaces:**
- Consumes: the payload catalogue row ("NextVision", "NightHawk2-UZ", 0.320 kg, 6.0 W, 64 mm).
- Produces: `G1_EPP_HAND` with the NightHawk2-UZ.

- [ ] **Step 1: Write the failing test**: rename to `test_epp_reference_design_carries_the_nighthawk2_uz_at_its_datasheet_mass`, with `EPP_REFERENCE_PAYLOAD_KG = 0.32` and `"NightHawk2-UZ" in bom.payload.name`.
- [ ] **Step 2: Run** `HOST tests/test_sizing.py -k nighthawk`. Expected: FAIL.
- [ ] **Step 3: Swap the example; move the `test_epp_performance.py` fixture onto `RAPTOR_EPP_HAND`** (its pins stay unchanged).
- [ ] **Step 4: Run** `HOST tests/test_sizing.py tests/test_payload_booking.py tests/test_epp_performance.py tests/test_built_payload.py tests/test_pod_search_mt11.py tests/test_ui.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: the EPP hand-launch example flies the NightHawk2-UZ (user decision)`.

### Task 14: Closure-pass check, the Docker `--spec` check, then the A re-pins (item A)

**Files:**
- Modify: `tests/test_reference_agreement.py:29-30` (`SETTLED_KIT_CASES` / `CYCLE_RESOLVED_CASES` from the measured result); `tests/test_as_built_gate.py:334-340` (the g1_hand and g1_epp_hand rows); the numeric pins in `tests/test_fabrication_tubes.py`, `tests/test_ui_requirements.py`, `tests/test_run_facts.py`, `tests/test_epp_requirements.py`, `tests/test_explorer_kit_basis.py` and `tests/test_as_built_limits.py` that hold g1/g1_vtail/g1_hand/g1_epp_hand figures (find them with `grep -rn -e 4.857 -e 7.001 -e 4.278 -e 3.563 -e 4.072 -e 165.6 -e 170.4 -e 191.7 tests`); the g1 sizing and layout goldens; `tests/data/avionics_baseline.json`; the digest
- Test: `tests/test_reference_agreement.py`

**Interfaces:**
- Consumes: `size_as_built`, `MAX_BUILT_PASSES`, `CYCLE_RESOLVED_KIT_SOURCE`, `KIT_SOURCE`.

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.parametrize("case", ["g1", "g1_vtail", "g1_hand", "g1_epp_hand"])
def test_kit_references_close_within_the_pass_budget(case, db):
    closed = _closed(case, db)
    assert closed.passes <= MAX_BUILT_PASSES
def test_g1_epp_hand_settles_on_its_own_kit(db):
    closed = _closed("g1_epp_hand", db)
    assert closed.sizing.structure_source == KIT_SOURCE
```

- [ ] **Step 2: Run** `HOST tests/test_reference_agreement.py`. If `g1_epp_hand` does not settle within 8 passes, STOP and report the pass trace (spec decision rule: the cap is not raised).
- [ ] **Step 3: Docker `--spec` for the NightHawk design before any re-pin**: write `CASES["g1_epp_hand"]` to `e2e/specs/g1_epp_hand.json`, then `docker run --rm -v "$PWD":/app -w /app -e PYTHONPATH=/app isr-forge:latest python -m src.main --spec e2e/specs/g1_epp_hand.json`. Expected: CONVERGED, the `as_built_agreement` gate passing within ±3 % (the baseline CAD was 2.6 % above the host), SITL passing. If the gap exceeds ±3 %, STOP and report.
- [ ] **Step 4: Re-pin**: set the case lists from Steps 2–3; update each pinned figure to the measured value, with a one-line comment "later-queue A: kit-structure model (and NightHawk2-UZ for g1_epp_hand)"; regenerate the g1 goldens and the avionics baseline; update the digest. Append the before → after row of each design to the notes.
- [ ] **Step 5: Run** `HOST tests/test_reference_agreement.py tests/test_as_built_gate.py tests/test_as_built_closure.py tests/test_as_built_limits.py tests/test_layout_golden.py tests/test_fpv_isolation.py tests/test_fabrication_tubes.py tests/test_ui_requirements.py tests/test_run_facts.py tests/test_epp_requirements.py tests/test_explorer_kit_basis.py tests/test_avionics.py`. Expected: PASS.
- [ ] **Step 6: Commit** `test: re-pin the kit references on the kit-structure model`.

### Task 15: Re-baseline and the final gate

**Files:**
- Modify: `docs/superpowers/plans/2026-12-10-later-queue-rebaseline-notes.md`; `tests/data/golden/propulsion_matching/*/vsp_geometry.json` (Docker regeneration, if moved); the digest

- [ ] **Step 1: Host full suite**: `HOST` (about 85 min). Expected: all pass, with no unexpected skips.
- [ ] **Step 2: Docker goldens**: `docker run --rm -v "$PWD":/app -w /app -e PYTHONPATH=/app isr-forge:latest python scripts/regenerate_layout_golden.py`. Commit only files whose move is already recorded (`vsp_geometry` follows g1's layout); update the digest.
- [ ] **Step 3: Docker full suite**: `DOCKER` (about 2.7 h). Expected: all pass.
- [ ] **Step 4: Every reference through Docker `--spec` with SITL**: each `tests.reference_designs.CASES` entry, plus the 2.5 h V-tail spec (`g1_vtail_2p5.json`, the `G1_VTAIL_PUSHER_FW` mission with `endurance_hours` 2.5), by the loop in the scratchpad `refs.sh`. Expected: g1, g1_vtail, g1_hand, g1_epp_hand, g2 and g2_vtail CONVERGED with SITL passing; g3 stopping at its known L/D gate (T7-1); g1_vtail at 2.5 h passing SITL (item E).
- [ ] **Step 5: Write the notes**: a table with one row per reference (MTOW, pack, pod sized → built, kit, as-built gap and gate, passes, SITL roll/pitch overshoot and settling), in the format of the kit-fix Step 3 table. List every moved golden, pin and constant with its reason, the measured pod-search timing (Task 7) and closure passes (Task 14), the Task 9 research verdict, and anything reported rather than fixed.
- [ ] **Step 6: Commit** `docs: later-queue re-baseline notes`.

---

## Self-review

1. **Spec coverage:** E → Task 1. G1/G2/G3 → Tasks 2/3/4. F prices and the ESC reason → Task 5; the stroke citation → Task 6. D (selector, plan_spar, pick_socket, kit_pod, EPP spar, lift boom) → Tasks 7–8. C research/rows/genset → Tasks 9/10/11, CATALOG_VERSION bumped in Task 10 only. A model/swap/closure check → Tasks 12/13/14, with the Docker `--spec` check before re-pins (Task 14, Step 3). The re-baseline and the gate → Task 15. The constraints are in Global Constraints. B is closed (no task).
2. **Step scan:** every code step names its signature and file; every test step names its tests and the values they assert. The one value not fixed in advance, `KIT_POD_AREAL_DENSITY_KG_M2`, is produced by a committed script in Task 12, Step 1, and guarded by a test. The task-14 re-pins take measured values by design.
3. **Type consistency:** `KitStructure(settings, pod_floor_m)` is used the same way in Task 12 and in `closure._pass`. `lightest_buildable(roots, build, mass_kg)` is defined in Task 7 and consumed in Task 8. `PowerModuleGap` and `power_module_gap_of` are defined and consumed in Task 4. `price_caution` and `row_is_cautioned` are defined and consumed in Task 3. `genset_mass_kg` and `GENSET_MARGINAL_KG_PER_W` are defined and consumed in Task 11.
4. **Review Focus:** each of the five lines has its test in the owning task (Tasks 12, 12, 2–4, 1, 7–8).
5. **Proportion:** the code blocks are test names and assertions only; no function bodies are written out.

# FPV Quad Step 1 (Requirements, Catalogue, Sizing) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Size a 3–7 inch FPV quadcopter (`fpv_quad`, scout or freestyle) from its requirements, using a sourced FPV
catalogue, and route it through the pipeline to a sizing and a parts list (BOM). The run then stops with a clear
"later steps not built yet" message. No fixed-wing or quadplane result may change.

**Architecture:** FPV gets its own types (`FpvRequirements`, `FpvSizingOutput`, `FpvBOM`) alongside the existing
ones. It also gets its own catalogue tables (`fpv_*`), in which every figure carries a dated source, and its own
matcher. The matcher reuses the existing physics unchanged: `Propulsor.point_for_thrust` / `Propulsor.thrust_n`,
`motor_point`, and the BEMT prop tables, which this plan extends to take a blade count. It never calls `_role`,
`match_propulsion` or `catalog_rows`. Sizing searches every (prop, motor, pack) combination at each prop size. Each
candidate set fixes its own mass, so every constraint is checked at the MTOW of exactly that set (the K-38 rule).
The feasible sets are then ranked by the profile's objective.

**Tech Stack:** Python 3.11, pydantic v2 (frozen models), stdlib `sqlite3` / `dataclasses`, NumPy + AeroSandbox
(existing BEMT), pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-fpv-quad-design.md` (approved). §10, "Calls made after the builder
check", is binding and overrides §7 where the two differ. Read the spec alongside this plan.

## Global Constraints

- Worktree: `/Users/sauravagarwal/Engineering/agentic-drone-designer-fpv`. Implement on a branch
  `feat/fpv-quad-step1` cut from `docs/fpv-quad-design` (master b401505 plus the spec). Touch no other worktree.
- **Rebase rule:** the parallel branch `feat/kit-fix` bumps `CATALOG_VERSION` to 13 and changes fixed-wing sizing
  (the pack loop and the K-38 match-at-own-mass rule). This plan bumps `CATALOG_VERSION` to 12, the next free number
  on master b401505.
  - Once kit-fix merges, rebase this work on master before the Task 14 gate.
  - `CATALOG_VERSION` then takes a number above every version either branch used: at least 19 (this branch seeded
    12-18, kit-fix 12-13; ruling FR-35, final review I-2). Reusing 14 would let a stale v14 `catalog.db` skip the
    reseed (`ensure_catalog` reseeds only on a version change).
  - Recompute `FIXED_WING_GOLDEN_DIGEST` (Task 1) from merged master's golden files, in the rebase commit only.
    Never change it to make a failing test pass.
- Test commands:
  - `$PY` = `/Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python`.
  - `$PYTEST <paths>` = `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables
    $PY -m pytest -q -p no:cacheprovider <paths>`. The variable name is `prop_tables.CACHE_DIR_ENV`.
  - Run both from the worktree root.
- Docker suite: `docker run --rm -v "$PWD":/app -w /app isr-forge:latest python -m pytest -q -p no:cacheprovider`.
- Every commit message has the form `<type>: <description>` and ends with these two lines:
  `Co-Authored-By: WOZCODE <contact@withwoz.com>`
  `Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G`
- **Never invent a figure.**
  - Every catalogue figure has a dated primary source: an `FpvSource` with an https URL, the retrieval date, and the
    names of the fields it backs.
  - A figure that no source gives is `None` and is reported in the sizing notes.
  - A part that lacks a figure the matcher needs is not offered.
  - Test fixtures live only under `tests/` and use the source URL host `fixture.invalid`. Their values never enter
    `src/`.
- TDD: every step that adds behaviour first writes the failing test and runs it red.
- Code style:
  - type hints everywhere;
  - frozen pydantic models (`ConfigDict(frozen=True, extra="forbid")`) or frozen dataclasses;
  - named `Final` constants, each with a one-line comment giving its basis;
  - functions under 50 lines, files of 800 lines or fewer;
  - `pathlib` and f-strings.
- Fixed-wing and quadplane outputs must not move:
  - `tests/data/golden/propulsion_matching/**` and `tests/data/kit_designs/**` stay byte-identical, as checked by
    `test_fixed_wing_golden_files_unchanged` (Task 1);
  - the existing `tests/test_layout_golden.py` passes at every commit;
  - `OperationalRequirements`, `SizingOutput`, `SelectedBOM`, `CATALOG_TABLES` and `catalog_rows` are not loosened
    (§10.1–10.2).
- Existing constants are reused, never restated:
  - `PROP_TIP_MACH_MAX` (0.70, applied at hover points);
  - `LOADED_MIN_V_CELL` (the sagged pack);
  - `ESC_EFFICIENCY_SMALL` (used as the 4-in-1 ESC efficiency and reported as such);
  - `DesignAssumptions.battery_reserve_fraction` (the flight-time reserve);
  - `classify_group` (the DoD group);
  - `G0`, `WH_TO_J`, `FUTURE_DATE_SLACK_DAYS`.
- This plan fixes the following values, and the sizing notes state each one:
  - `THRUST_GATE_MAX_MISS = 0.15` (spec §10.3, the controller's call).
  - Thrust tables are compared at ISA sea level (`SEA_LEVEL_SITE`), because maker tables state no air conditions.
  - `PROP_CLASS_TOLERANCE_IN = 0.5`: a prop's nominal class is its diameter in inches, rounded, so a 5.1-inch prop
    is class 5.
  - `TW_RANK_DECIMALS = 2`: freestyle sets are ranked on T/W to 0.01, then on mass.
  - The freestyle cap and the frame stand-in are each the **upper median** of the sourced comparables at that prop
    size.
  - The VTX draws the power of its highest published power level.
- Research tasks (5–7) are part of this plan's work: web research to primary sources, recorded in `docs/research/`.
  A role or size that cannot be sourced is declared missing, both in code (a named constant) and in the research
  doc. It is never filled with a guessed value.

## Review Focus

1. **Freestyle with no sourced cap.** At a prop size with no sourced comparable build and no user `weight_cap_kg`:
   for an explicit size, a readable error asks for a cap; for `auto`, that size is skipped and the reason goes in
   the notes. The tool never produces an uncapped design. Tests: Task 11 `test_freestyle_without_cap_asks_for_one`
   and `test_auto_skips_uncapped_freestyle_sizes`.
2. **No sourced default.** A profile with no sourced T/W or flight-time default and no user value gets a readable
   error naming the field to state. The tool never applies a silent default. Test: Task 11
   `test_missing_default_asks_user_to_state_it`.
3. **Bad user cap.** A user cap above the sourced cap is refused, and the error names the sourced cap and its basis.
   A user cap below the lightest feasible set gives an error naming the lightest feasible MTOW. Tests: Task 11
   `test_user_cap_above_sourced_cap_is_refused` and `test_cap_below_lightest_feasible_names_the_lightest_mtow`.
4. **Hot-and-high take-off site** (3000 m, ISA+30). The result is either lower T/W and higher hover power than at
   sea level, or a named "air outside the propeller tables" rejection. It is never an exception. Test: Task 10
   `test_hot_high_site_lowers_thrust_to_weight`.
5. **`prop_size_in="auto"` with some sizes unavailable** (the gate failed, or there is a research gap). Those sizes
   are skipped and the reason goes in the notes. When no size closes, the error lists each size's limiting rule.
   Tests: Task 11 `test_auto_size_skips_sizes_without_offered_props` and
   `test_auto_with_no_feasible_size_lists_each_size`.

---

## File Structure

| File | Responsibility |
|---|---|
| `src/schemas/fpv_requirements.py` (new) | `FpvRequirements`, the `Requirements` union, `load_requirements` dispatch |
| `src/schemas/fpv_components.py` (new) | `FpvSource`, the `FpvPart` base with its figure-source validator, the part models |
| `src/schemas/fpv_references.py` (new) | `CommercialFrame`, `CommercialBuild`, `ThrustTableRow`, `PracticeDefault` |
| `src/schemas/fpv_state.py` (new) | `FpvSizingOutput`, `FpvBOM` |
| `src/schemas/fpv_catalog/*.py` (new) | Researched rows as `Final` tuples, plus the declared-missing constants |
| `src/tools/database/fpv_seed.py` (new) | `FpvCatalog`, `fpv_catalog()`, `fpv_rows`; seeds and loads the `fpv_*` SQLite tables; prices |
| `src/tools/database/seed_data.py` | Also seeds the `fpv_*` tables; `CATALOG_VERSION = 12` |
| `src/schemas/price_list.py`, `data/prices/packs.csv` (new) | `PackPriceRow` and the FPV pack price file |
| `src/tools/propulsion/prop_tables.py` | Blade count (`n_blades`; the 2-blade cache key is unchanged); warms the FPV props |
| `src/tools/fpv/drive.py` (new) | `FpvSite`, `fpv_site`, `fpv_propulsor`, `air_on_table` |
| `src/tools/fpv/prop_gate.py` (new) | The thrust-table gate and `offered_propellers` |
| `src/tools/fpv/candidate.py` (new) | `FpvParts`, the stack and electronics choice, `evaluate_drive` at the set's own MTOW |
| `src/tools/fpv/limits.py` (new) | Practice defaults, the freestyle cap, the frame stand-in |
| `src/tools/fpv/sizing.py` (new) | `size_fpv`: the search, the objectives, `auto`, the output and notes |
| `src/tools/fpv/bom.py` (new) | `select_fpv_bom` |
| `src/pipeline.py` | The FPV branch (`FpvDesignRun`, `FPV_LATER_STEPS_NOTE`) |
| `src/ui/examples.py` | The `FPV5_FREE` and `FPV7_SCOUT` constants only (no UI wiring) |
| `tests/golden.py`, `tests/reference_designs.py` | The golden digest; the FPV cases and their snapshots |
| `scripts/regenerate_fpv_golden.py` (new) | Writes `tests/data/golden/fpv/<case>/{sizing,bom}.json` |

---

### Task 1: Fixed-wing isolation guard

**Files:**
- Modify: `tests/golden.py` (add `FIXED_WING_GOLDEN_ROOTS` and `golden_digest`)
- Create: `tests/test_fpv_isolation.py`

**Interfaces:**
- Produces:
  - `golden_digest(roots: tuple[Path, ...] = FIXED_WING_GOLDEN_ROOTS) -> str`. It returns a sha256 hex digest over
    every file under the roots, taken in order of root-relative POSIX path, hashing `path + b"\0" + bytes + b"\0"`
    for each file.
  - `FIXED_WING_GOLDEN_ROOTS = (GOLDEN_DIR, KIT_DESIGN_DIR)`.

- [ ] **Step 1: Write the failing tests** in `tests/test_fpv_isolation.py`

```python
FIXED_WING_GOLDEN_DIGEST: Final[str] = "<filled in Step 4>"
PRE_FPV_TABLES: Final[frozenset[str]] = frozenset({
    "cruise_motors", "vtol_motors", "ice_generators", "cells", "propellers", "escs", "payloads",
    "gps_units", "airspeed_sensors", "power_modules", "rc_receivers", "telemetry_links"})

def test_fixed_wing_golden_files_unchanged():
    assert golden_digest() == FIXED_WING_GOLDEN_DIGEST

def test_fixed_wing_catalogue_tables_are_the_pre_fpv_set():
    assert set(CATALOG_TABLES) == PRE_FPV_TABLES
```

- [ ] **Step 2: Run to verify it fails**: `$PYTEST tests/test_fpv_isolation.py`. Expected: FAIL (ImportError on
  `golden_digest`).
- [ ] **Step 3: Implement `golden_digest`** in `tests/golden.py`.
- [ ] **Step 4: Record the base digest.** Check that `git diff --quiet b401505 -- tests/data/golden
  tests/data/kit_designs` exits 0. Then print `golden_digest()` and paste the value into `FIXED_WING_GOLDEN_DIGEST`.
- [ ] **Step 5: Run to verify it passes**: `$PYTEST tests/test_fpv_isolation.py tests/test_layout_golden.py`.
  Expected: PASS.
- [ ] **Step 6: Commit**: `git add tests/golden.py tests/test_fpv_isolation.py`, then
  `git commit -m "test: guard fixed-wing goldens and catalogue tables against the FPV work"` (with the trailers).

---

### Task 2: FPV requirement types

**Files:**
- Create: `src/schemas/fpv_requirements.py`
- Test: `tests/test_fpv_requirements.py`

**Interfaces:**
- Consumes: `OperationalRequirements` and `HAND_LAUNCH_MTOW_CEILING_KG` (the Group 1 ceiling) from
  `src.schemas.requirements`.
- Produces:
  - Names:
    - `FPV_QUAD: Final[str] = "fpv_quad"`;
    - `FpvProfile = Literal["scout", "freestyle"]`;
    - `PROP_SIZES_IN: Final[tuple[int, ...]] = (3, 4, 5, 6, 7)`;
    - `PropSizeChoice = Union[Literal[3, 4, 5, 6, 7], Literal["auto"]]`.
  - Schema bounds. These guard against unit leaks; they are not design figures:
    - `FPV_PAYLOAD_LIMIT_KG = 2.0`;
    - `FPV_PAYLOAD_POWER_LIMIT_W = 100.0`;
    - `FPV_TW_LIMIT = 20.0`;
    - `FPV_FLIGHT_TIME_LIMIT_MIN = 60.0`.
  - `class FpvRequirements(BaseModel)`, frozen, extra forbidden, with these fields:
    - `mission_name: str` (1–200 characters);
    - `airframe_topology: Literal["fpv_quad"] = "fpv_quad"`;
    - `fpv_profile: FpvProfile`;
    - `prop_size_in: PropSizeChoice = "auto"`;
    - `flight_time_min: Optional[float]` (greater than 0, at most the limit);
    - `thrust_to_weight_min: Optional[float]` (greater than 1.0, at most the limit);
    - `weight_cap_kg: Optional[float]` (greater than 0, at most the Group 1 ceiling);
    - `gps_fitted: Optional[bool] = None`;
    - `payload_mass_kg: float = 0.0` (0 or more);
    - `payload_power_w: float = 0.0` (0 or more);
    - `takeoff_altitude_m: float = 0.0` (0–5000);
    - `isa_temperature_offset_c: float = 0.0` (−40 to 40);
    - property `resolved_gps -> bool`: None resolves to True for a scout and False for freestyle.
  - `Requirements = Union[OperationalRequirements, FpvRequirements]`.
  - `load_requirements(data: Mapping[str, Any]) -> Requirements`. It returns an `FpvRequirements` when
    `data.get("airframe_topology") == FPV_QUAD`; otherwise it calls `OperationalRequirements.model_validate`.

- [ ] **Step 1: Write the failing tests**

```python
def test_minimal_scout_defaults():
    req = FpvRequirements(mission_name="s", fpv_profile="scout")
    assert (req.airframe_topology, req.prop_size_in, req.resolved_gps, req.payload_mass_kg) == ("fpv_quad", "auto", True, 0.0)

def test_freestyle_gps_defaults_off():
    assert FpvRequirements(mission_name="f", fpv_profile="freestyle").resolved_gps is False
    assert FpvRequirements(mission_name="f", fpv_profile="freestyle", gps_fitted=True).resolved_gps is True

def test_scout_without_gps_is_refused():
    with pytest.raises(ValidationError, match="return home"):
        FpvRequirements(mission_name="s", fpv_profile="scout", gps_fitted=False)

@pytest.mark.parametrize("size", [2, 8, 5.5])
def test_prop_size_outside_3_to_7_is_refused(size): ...  # ValidationError

def test_weight_cap_on_scout_is_refused(): ...             # match="freestyle"
def test_thrust_to_weight_must_exceed_one(): ...           # thrust_to_weight_min=1.0 -> ValidationError
def test_fixed_wing_fields_are_refused_on_fpv(): ...       # cruise_speed_ms=20.0 -> ValidationError ("extra")
def test_fpv_fields_are_refused_on_fixed_wing():
    data = G1_ELECTRIC_FW.model_dump()
    for extra in ({"fpv_profile": "scout"}, {"airframe_topology": "fpv_quad"}):
        with pytest.raises(ValidationError):
            OperationalRequirements.model_validate({**data, **extra})

def test_auto_topology_never_resolves_to_fpv():
    assert get_args(OperationalRequirements.model_fields["airframe_topology"].annotation) == (
        "fixed_wing", "quadplane_vtol", "auto")

def test_load_requirements_dispatches_on_topology():
    assert isinstance(load_requirements({"mission_name": "f", "airframe_topology": "fpv_quad",
                                         "fpv_profile": "freestyle"}), FpvRequirements)
    assert load_requirements(G1_ELECTRIC_FW.model_dump()) == G1_ELECTRIC_FW

@pytest.mark.parametrize("case", KIT_DESIGN_CASES)
def test_saved_records_load_unchanged(case):
    data = json.loads((KIT_DESIGN_DIR / case / "requirements.json").read_text())
    assert load_requirements(data) == OperationalRequirements.model_validate(data)
```

- [ ] **Step 2: Run** `$PYTEST tests/test_fpv_requirements.py`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement `src/schemas/fpv_requirements.py`.** Validators:
  - a scout with `gps_fitted=False` raises "a scout needs GPS to return home on radio loss";
  - `weight_cap_kg` on a scout raises "weight_cap_kg is a freestyle limit".
- [ ] **Step 4: Run** `$PYTEST tests/test_fpv_requirements.py tests/test_fpv_isolation.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: FPV quad requirement type and record dispatch`.

---

### Task 3: FPV part and reference schemas

**Files:**
- Create: `src/schemas/fpv_components.py`, `src/schemas/fpv_references.py`, `tests/fpv_fixtures.py`
- Test: `tests/test_fpv_components.py`

**Interfaces:**
- Produces, in `fpv_components.py`:
  - `class FpvSource(BaseModel)` with:
    - `url: str`, which must start with `https://`;
    - `retrieved: date`, no later than today + `FUTURE_DATE_SLACK_DAYS`;
    - `figures: tuple[str, ...]`, at least one;
    - `note: Optional[str] = None`.
  - `check_figures_sourced(model: BaseModel, figure_fields: Iterable[str]) -> None`. It requires every non-None
    figure field to be named by some source's `figures`, and every named figure to be a field of the model.
  - `class FpvPart(BaseModel)`, frozen, extra forbidden:
    - fields `id: Optional[int] = None`, `name`, `vendor: str`, `mass_kg` (greater than 0, at most 2.0),
      `sources: tuple[FpvSource, ...]` (at least one), `reference_price_usd: Optional[str] = None`;
    - `NON_FIGURE_FIELDS = {"id", "name", "vendor", "sources", "reference_price_usd"}`;
    - an after-validator that calls `check_figures_sourced`.
  - Types and constants:
    - `StackMount = Literal["20x20", "25.5x25.5", "30.5x30.5"]`;
    - `FpvChemistry = Literal["lipo", "li_ion"]`;
    - `FPV_MAX_CELL_V: Final[dict[str, float]]`, the charge cut-off voltage per chemistry. Task 6 adds its source.
  - `FpvMotor(FpvPart)`:
    - `kv`, `rm_ohm`, `i0_a`, `max_current_a` (all required, greater than 0);
    - `max_power_w: Optional`;
    - `cells_min: int`, `cells_max: int`;
    - `prop_sizes_in: tuple[int, ...]` (the maker's recommended props);
    - `stator: str`, `shaft_diameter_mm: float`, `mount_pattern: str`.
  - `FpvPropeller(FpvPart)`:
    - `family: str`, `size_class_in: int` (3–7), `diameter_m`, `pitch_m`, `blades: int` (2–4), `hub_mount: str`;
    - a validator requiring `abs(diameter_m / INCH_M - size_class_in) <= PROP_CLASS_TOLERANCE_IN`.
  - `FpvEsc(FpvPart)`: `continuous_current_a` (per channel), `burst_current_a: Optional`, `cells_min`, `cells_max`,
    `mount_pattern: StackMount`.
  - `FpvPack(FpvPart)`:
    - fields `chemistry: FpvChemistry`, `series: int`, `capacity_mah`, `continuous_c`, `nominal_voltage_v`,
      `connector: str`;
    - property `capacity_wh`;
    - property `max_continuous_a` = `continuous_c × capacity_mah / 1000`;
    - property `charged_voltage_v` = `series × FPV_MAX_CELL_V`;
    - property `sagged_voltage_v` = `series × LOADED_MIN_V_CELL`.
  - `FpvFlightController(FpvPart)`: `mcu: Literal["F405", "H743"]`, `ardupilot_board: str`, `cells_min`,
    `cells_max`, `mount_pattern: StackMount`, `has_analog_osd: bool`, `power_w: Optional`.
  - `FpvGps(FpvPart)`: `gnss: str`, `has_compass: bool` (must be True), `power_w: Optional`.
  - `FpvReceiver(FpvPart)`: `protocol: Literal["ELRS"]`, `band: str`, `power_w: Optional`.
  - `FpvCamera(FpvPart)`: `size_class: str`, `power_w: Optional`.
  - `FpvVtx(FpvPart)`:
    - `power_levels_mw: tuple[int, ...]`;
    - `max_level_power_w: Optional`, the DC draw at the top power level;
    - `antenna_connector: str`, `mount_pattern: Optional[StackMount]`.
  - `FpvAntenna(FpvPart)`: `connector: str`.
  - `FpvGoggles(FpvPart)`: `receiver: str` (ground kit).
  - Every cell range is validated so that `cells_min <= cells_max`.
- Produces, in `fpv_references.py`. All of these use `check_figures_sourced`:
  - `CommercialFrame(name, vendor, prop_size_in, mass_kg, wheelbase_mm: Optional, arm_thickness_mm: Optional,
    sources)`;
  - `CommercialBuild(name, vendor, category: Literal["freestyle", "long_range"], prop_size_in, all_up_weight_kg,
    pack_name: Optional[str], sources)`;
  - `ThrustTableRow(motor_name, propeller_name, voltage_v, throttle (0, 1], thrust_g, current_a: Optional, sources)`,
    with property `thrust_n`;
  - `PracticeDefault(profile: FpvProfile, field: Literal["thrust_to_weight_min", "flight_time_min"], value,
    sources)`.
- Produces, in `tests/fpv_fixtures.py`:
  - `FIXTURE_SOURCE_HOST = "fixture.invalid"` and `fixture_source(*figures)`;
  - one builder per model (`fixture_motor(**over)`, `fixture_propeller(**over)`, and so on), each returning a valid
    row;
  - `fixture_catalog(**over) -> FpvCatalog` (added in Task 4). Its values are test inputs, labelled FIXTURE, and
    chosen so that each test's stated outcome holds.

- [ ] **Step 1: Write the failing tests**

```python
def test_source_needs_https_a_past_date_and_figures(): ...  # http://, today + 2 days, figures=() each refused
def test_every_figure_needs_a_source():
    with pytest.raises(ValidationError, match="kv has no source"):
        fixture_motor(sources=(fixture_source("mass_kg", "rm_ohm", "i0_a", "max_current_a"),))
def test_source_cannot_name_an_unknown_figure(): ...        # figures=("kvv",) -> match "kvv"
def test_unset_optional_figure_needs_no_source(): ...       # fixture_motor(max_power_w=None) is valid
def test_pack_derived_quantities():
    p = fixture_pack(series=6, capacity_mah=1300.0, continuous_c=100.0, nominal_voltage_v=22.2)
    assert p.capacity_wh == pytest.approx(1.3 * 22.2)
    assert p.max_continuous_a == pytest.approx(130.0)
    assert p.charged_voltage_v == pytest.approx(6 * FPV_MAX_CELL_V["lipo"])
    assert p.sagged_voltage_v == pytest.approx(6 * LOADED_MIN_V_CELL["lipo"])
def test_prop_class_follows_rounded_diameter(): ...         # 5.1 in -> class 5 ok; 7 in diameter in class 5 refused
def test_cell_range_must_be_ordered(): ...                  # cells_min=7, cells_max=6 refused
def test_thrust_row_units(): ...                            # thrust_g=1000 -> thrust_n == approx(G0)
def test_gps_without_compass_is_refused(): ...
def test_flight_controller_mcu_is_f405_or_h743(): ...       # "F722" refused
```

- [ ] **Step 2: Run** `$PYTEST tests/test_fpv_components.py`. Expected: FAIL.
- [ ] **Step 3: Implement** the two schema modules and the fixture builders.
- [ ] **Step 4: Run** `$PYTEST tests/test_fpv_components.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: FPV part schemas with per-figure dated sources`.

---

### Task 4: FPV catalogue tables, seeding and prices

**Files:**
- Create:
  - `src/schemas/fpv_catalog/__init__.py`, `motors.py`, `propellers.py`, `thrust_tables.py`, `escs.py`,
    `packs.py`, `electronics.py`, `references.py`. Each holds an empty `Final` tuple per role and a docstring naming
    its research doc. They also hold the declared-missing constants that Tasks 5–7 use, initially empty.
  - `src/tools/database/fpv_seed.py`.
  - `data/prices/packs.csv` (header only).
- Modify:
  - `src/tools/database/seed_data.py`: `seed_database` also calls `seed_fpv_tables`; set `CATALOG_VERSION = 12`
    with the comment `# 12: fpv_* tables (FPV quad step 1)`.
  - `src/schemas/price_list.py`: add `PackPriceRow(chemistry, series, capacity_mah)` and add `"packs.csv"` to
    `PRICE_FILES`.
- Test: `tests/test_fpv_catalog.py`

**Interfaces:**
- Produces, in `fpv_seed.py`:
  - `FPV_CATALOG_TABLES: Final[dict[str, type[BaseModel]]]`, mapping these tables to their models: `fpv_motors`,
    `fpv_propellers`, `fpv_escs`, `fpv_packs`, `fpv_flight_controllers`, `fpv_gps_units`, `fpv_receivers`,
    `fpv_cameras`, `fpv_vtxs`, `fpv_antennas`, `fpv_goggles`, `fpv_frames`.
  - `PRICED_FPV_TABLES`: every table above except `fpv_frames`. The commercial frame is a phase-1 stand-in and is not
    priced.
  - `@dataclass(frozen=True) class FpvCatalog`:
    - one tuple per table: `motors`, `propellers`, `escs`, `packs`, `flight_controllers`, `gps_units`, `receivers`,
      `cameras`, `vtxs`, `antennas`, `goggles`, `frames`;
    - plus the reference data, which lives in code only, not SQLite: `builds`, `thrust_tables`, `practice`.
  - `build_fpv_catalog(prices: Optional[PriceList]) -> FpvCatalog`. A priced row takes its `reference_price_usd`
    from `reference_text(prices, name)`, or `PRICE_NOT_FOUND` when there is none.
  - `fpv_catalog() -> FpvCatalog`, cached with `lru_cache` and built from `catalogue_price_list()`.
  - `fpv_rows(table: str) -> list`. Raises ValueError for a non-FPV table.
  - `seed_fpv_tables(conn: sqlite3.Connection, catalog: FpvCatalog) -> None`. The `sources` column is stored as
    JSON text.
  - `load_fpv_part(db_path: Path, table: str, name: str) -> BaseModel`. Raises `ComponentNotFoundError` when the
    part is absent.

- [ ] **Step 1: Write the failing tests**

```python
def test_fpv_tables_are_seeded_beside_the_fixed_wing_tables(tmp_path):
    db = seed_database(tmp_path / "c.db")
    assert set(CATALOG_TABLES) | set(FPV_CATALOG_TABLES) <= sqlite_table_names(db)
    assert catalog_version(db) == CATALOG_VERSION == 12
def test_fpv_part_round_trips_through_the_db(tmp_path, monkeypatch): ...  # fixture catalogue -> seed -> load_fpv_part == row
def test_fpv_rows_refuses_fixed_wing_tables(): ...   # fpv_rows("propellers") -> ValueError
def test_catalog_rows_refuses_fpv_tables(): ...      # catalog_rows("fpv_motors") -> ValueError
def test_fixed_wing_sizing_never_reads_fpv_rows(monkeypatch):
    monkeypatch.setattr(fpv_seed, "fpv_catalog", _explode); monkeypatch.setattr(fpv_seed, "fpv_rows", _explode)
    assert size_aircraft(CASES["g1"]).mtow_kg > 0
def test_every_fpv_part_carries_price_text():
    for table in PRICED_FPV_TABLES:
        assert all(r.reference_price_usd for r in fpv_rows(table))
def test_no_fixture_source_in_catalogue(): ...       # no source URL contains FIXTURE_SOURCE_HOST
def test_catalogue_names_unique_per_table(): ...
def test_pack_price_file_loads():
    rows = [r for r in load_price_list(DEFAULT_PRICE_DIR).rows if r.source_file == "packs.csv"]
    assert all(isinstance(r, PackPriceRow) for r in rows)
```

- [ ] **Step 2: Run** `$PYTEST tests/test_fpv_catalog.py`. Expected: FAIL.
- [ ] **Step 3: Implement** the registries, `fpv_seed.py`, the `seed_data.py` call and version bump, `PackPriceRow`
  and `packs.csv`. Update any existing test that lists `PRICE_FILES`.
- [ ] **Step 4: Run** `$PYTEST tests/test_fpv_catalog.py tests/test_fpv_isolation.py tests/test_database.py
  tests/test_price_list.py tests/test_layout_golden.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: separate fpv_* catalogue tables, seeding and pack price file`.

---

### Task 5: Research — FPV practice defaults and commercial comparables

**Files:**
- Create: `docs/research/2026-12-03-fpv-references.md`
- Modify: `src/schemas/fpv_catalog/references.py`, adding:
  - the rows: `COMMERCIAL_FRAMES`, `COMMERCIAL_BUILDS`, `PRACTICE_DEFAULTS`;
  - the declared gaps: `SIZES_WITHOUT_FRAME: frozenset[int]`, `SIZES_WITHOUT_FREESTYLE_BUILDS: frozenset[int]`,
    `MISSING_PRACTICE_DEFAULTS: frozenset[tuple[str, str]]`.
- Test: `tests/test_fpv_references.py`

**Deliverable:**
- For each prop size 3–7:
  - Up to three commercial frames. Each has its datasheet mass, plus wheelbase and arm thickness where published.
  - Freestyle builds with an all-up weight. The weight is either published as all-up, or derived from a published
    dry weight plus the published mass of the pack the build names. Both figures are cited, and the doc shows the
    derivation.
- From a manufacturer spec or a published FPV guide by a named author (§9):
  - T/W minimum defaults for scout and for freestyle;
  - a flight-time default for the scout.
- The doc has one table per kind (row, figure, URL, retrieval date) and a "Not found" section that matches the
  declared-missing constants.

- [ ] **Step 1: Write the failing registry tests**

```python
@pytest.mark.parametrize("size", PROP_SIZES_IN)
def test_every_size_has_a_frame_or_is_declared_missing(size):
    assert any(f.prop_size_in == size for f in COMMERCIAL_FRAMES) != (size in SIZES_WITHOUT_FRAME)
@pytest.mark.parametrize("size", PROP_SIZES_IN)
def test_every_size_has_freestyle_builds_or_is_declared_missing(size): ...  # category == "freestyle"
@pytest.mark.parametrize("key", REQUIRED_PRACTICE_KEYS)  # (scout, T/W), (freestyle, T/W), (scout, flight time)
def test_practice_default_is_unique_or_declared_missing(key): ...  # exactly one row xor key in MISSING_PRACTICE_DEFAULTS
def test_reference_sizes_are_covered():  # fpv5_free and fpv7_scout depend on these
    assert 5 not in SIZES_WITHOUT_FRAME | SIZES_WITHOUT_FREESTYLE_BUILDS and 7 not in SIZES_WITHOUT_FRAME
def test_reference_masses_are_physical(): ...  # FRAME_MASS_SANITY_KG = (0.01, 1.0), BUILD_AUW_SANITY_KG = (0.05, 3.0)
def test_research_doc_lists_every_row(): ...   # every row name appears in the research doc
```

- [ ] **Step 2: Run** `$PYTEST tests/test_fpv_references.py`. Expected: FAIL (the registries are empty and nothing
  is declared missing).
- [ ] **Step 3: Research and record** the rows and the doc. If primary sources cannot meet
  `test_reference_sizes_are_covered`, stop and report to the controller. Do not weaken the test.
- [ ] **Step 4: Run** `$PYTEST tests/test_fpv_references.py tests/test_fpv_catalog.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: sourced FPV practice defaults, commercial frames and builds`.

---

### Task 6: Research — FPV propulsion parts, thrust tables and packs

**Files:**
- Create: `docs/research/2026-12-03-fpv-propulsion.md`
- Modify:
  - `src/schemas/fpv_catalog/{motors,propellers,thrust_tables,escs,packs}.py`: the rows, plus
    `PROPULSION_GAPS: dict[tuple[str, int], str]`, mapping (role, size) to a reason.
  - `src/schemas/fpv_components.py`: the comment on `FPV_MAX_CELL_V` cites its source.
  - `data/prices/{motors,propellers,escs,packs}.csv`: exact rows whose `item_key` is the catalogue name.
- Test: `tests/test_fpv_propulsion_catalog.py`

**Deliverable:**
- Coverage (§9): at least three options per role at each prop size 3–7. Motors are matched to a size by
  `prop_sizes_in`, props by `size_class_in`, and packs by the cells the maker suits to that size. 4-in-1 ESCs span
  the current range. Any gap is declared.
- Admission rules:
  - A motor is admitted only with a published KV, internal resistance, no-load current, max current, mass and
    rated cells.
  - A prop is admitted only with a published diameter, pitch, blade count and mass.
  - Every prop family has at least one maker thrust table with at least three throttle rows, and the table's motor
    is in `FPV_MOTORS`.
- Prices: a part whose price cannot be found gets no price row (it shows `PRICE_NOT_FOUND`) and is listed in the
  doc.
- The test helpers `options(role, size)`, `rows_for_family(family)` and `MOTOR_NAMES` are local to the test file.

- [ ] **Step 1: Write the failing registry tests**

```python
MIN_OPTIONS_PER_ROLE: Final[int] = 3   # spec §9
MIN_THROTTLE_ROWS: Final[int] = 3      # spec §10.3 "several throttles"
@pytest.mark.parametrize("role", ("motor", "propeller", "pack"))
@pytest.mark.parametrize("size", PROP_SIZES_IN)
def test_three_options_per_role_per_size_or_declared_gap(role, size):
    assert (len(options(role, size)) >= MIN_OPTIONS_PER_ROLE) != ((role, size) in PROPULSION_GAPS)
def test_escs_span_three_options(): ...
def test_every_prop_family_has_a_usable_thrust_table():
    for family in {p.family for p in FPV_PROPELLERS}:
        rows = rows_for_family(family)
        assert len({r.throttle for r in rows}) >= MIN_THROTTLE_ROWS and all(r.motor_name in MOTOR_NAMES for r in rows)
def test_thrust_rows_name_catalogue_parts(): ...
def test_research_doc_lists_every_row(): ...
```

- [ ] **Step 2: Run** `$PYTEST tests/test_fpv_propulsion_catalog.py`. Expected: FAIL.
- [ ] **Step 3: Research and record** the rows, the price rows and the doc.
- [ ] **Step 4: Run** `$PYTEST tests/test_fpv_propulsion_catalog.py tests/test_fpv_catalog.py
  tests/test_price_list.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: sourced FPV motors, props, thrust tables, 4-in-1 ESCs and packs`.

---

### Task 7: Research — FPV electronics and ground kit

**Files:**
- Create: `docs/research/2026-12-03-fpv-electronics.md`
- Modify:
  - `src/schemas/fpv_catalog/electronics.py`: `FPV_FLIGHT_CONTROLLERS`, `FPV_GPS_UNITS`, `FPV_RECEIVERS`,
    `FPV_CAMERAS`, `FPV_VTXS`, `FPV_ANTENNAS`, `FPV_GOGGLES`, `ELECTRONICS_GAPS: dict[str, str]`.
  - `data/prices/avionics.csv`: exact rows.
- Test: `tests/test_fpv_electronics_catalog.py`

**Deliverable:** at least three parts in each role (§9):
- F405/H743 flight controllers, each citing its official ArduPilot board page for `ardupilot_board` (§6);
- M10-class GPS units with a compass;
- ELRS receivers;
- analog cameras;
- analog VTXs, with the DC draw at the top power level where it is published;
- antennas;
- analog goggles.

Power draws that are not published stay None.

- [ ] **Step 1: Write the failing registry tests**

```python
ARDUPILOT_SOURCE_PREFIXES: Final = ("https://ardupilot.org/", "https://github.com/ArduPilot/")
@pytest.mark.parametrize("role", ELECTRONICS_ROLES)
def test_three_options_per_electronics_role_or_declared_gap(role): ...
def test_every_fc_cites_its_ardupilot_board_page():
    for fc in FPV_FLIGHT_CONTROLLERS:
        assert any(s.url.startswith(ARDUPILOT_SOURCE_PREFIXES) and "ardupilot_board" in s.figures for s in fc.sources)
def test_every_vtx_connector_has_an_antenna(): ...
def test_every_esc_mount_has_a_flight_controller(): ...  # each FpvEsc.mount_pattern is some fc.mount_pattern
def test_research_doc_lists_every_row(): ...
```

- [ ] **Step 2: Run** `$PYTEST tests/test_fpv_electronics_catalog.py`. Expected: FAIL.
- [ ] **Step 3: Research and record** the rows, the price rows and the doc.
- [ ] **Step 4: Run** `$PYTEST tests/test_fpv_electronics_catalog.py tests/test_fpv_catalog.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: sourced FPV flight controllers, GPS, receivers, video and goggles`.

---

### Task 8: Blade count in the BEMT prop tables

**Files:**
- Modify: `src/tools/propulsion/prop_tables.py`
- Test: `tests/test_fpv_prop_tables.py`

**Interfaces:**
- Produces:
  - `propeller_table(diameter_m: float, pitch_m: float, n_blades: int = TWO_BLADES) -> PropellerTable`.
  - `TWO_BLADES: Final[int] = 2`.
  - `PropellerTable.n_blades: int = TWO_BLADES`.
  - `_cache_path(diameter_m, pitch_m, n_blades=TWO_BLADES)`. It inserts `_B{n}` before `.json` only when
    `n_blades != TWO_BLADES`.
  - The payload stores `"n_blades"`; a payload without it loads as two-blade.
  - `_build_table` passes `n_blades` on to `generic_blade`.
  - `warm_cache()` also warms every (diameter, pitch, blades) triple in `fpv_rows("fpv_propellers")`.
- `match_search._table_failure` and every fixed-wing call keep the two-argument form.

- [ ] **Step 1: Write the failing tests**

```python
def test_two_blade_cache_path_is_unchanged():
    assert _cache_path(0.254, 0.1778).name == f"prop_v{PROP_MODEL_VERSION}_{PROP_AIRFOIL}_g{GRID_SPEC}_D0.254_P0.1778.json"
def test_three_blade_cache_path_differs():
    assert _cache_path(0.127, 0.1092, 3).name.endswith("_B3.json")
def test_three_blade_table_makes_more_static_thrust():
    rho, mu = air_properties(0.0); a = speed_of_sound_ms(0.0)
    t2, t3 = (propeller_table(0.127, 0.1092, n).thrust_n(20_000.0, 0.0, rho, mu, a) for n in (2, 3))
    assert t3 > t2
def test_cache_payload_without_blades_loads_as_two_blade(tmp_path, monkeypatch): ...
def test_warm_cache_includes_fpv_propellers(monkeypatch): ...  # fixture fpv_rows; recorded calls include (D, P, 3)
```

- [ ] **Step 2: Run** `$PYTEST tests/test_fpv_prop_tables.py`. Expected: FAIL.
- [ ] **Step 3: Implement** the blade count.
- [ ] **Step 4: Run** `$PYTEST tests/test_fpv_prop_tables.py tests/test_prop_tables.py tests/test_propeller_bemt.py
  tests/test_fpv_isolation.py tests/test_layout_golden.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: blade count in BEMT prop tables (two-blade cache key unchanged)`.

---

### Task 9: FPV drive model and thrust-table gate

**Files:**
- Create: `src/tools/fpv/__init__.py`, `src/tools/fpv/drive.py`, `src/tools/fpv/prop_gate.py`
- Test: `tests/test_fpv_prop_gate.py`

**Interfaces:**
- Consumes: `Propulsor` (`src/tools/propulsion/propulsor.py`), `propeller_table(D, P, n_blades)`,
  `equivalent_density`, `air_properties`, `speed_of_sound_ms`, `ESC_EFFICIENCY_SMALL`, `FpvCatalog`.
- Produces, in `drive.py`:
  - `@dataclass(frozen=True) class FpvSite(rho: float, mu: float, speed_of_sound_ms: float)`.
  - `fpv_site(altitude_m: float, isa_offset_c: float) -> FpvSite`.
  - `SEA_LEVEL_SITE: Final[FpvSite]`.
  - `fpv_propulsor(motor: FpvMotor, propeller: FpvPropeller, bus_voltage_v: float) -> Propulsor`, built with role
    `"lift"` and ESC efficiency `ESC_EFFICIENCY_SMALL`.
  - `air_on_table(propeller: FpvPropeller, site: FpvSite) -> bool`, which checks the site's equivalent density
    against the table's density axis.
- Produces, in `prop_gate.py`:
  - `THRUST_GATE_MAX_MISS: Final[float] = 0.15`.
  - `@dataclass(frozen=True) class FamilyGate(family: str, passed: bool, worst_miss: Optional[float],
    rows_checked: int, reason: str)`.
  - `modelled_thrust_n(row: ThrustTableRow, catalog: FpvCatalog) -> float`, computed as
    `fpv_propulsor(..., row.voltage_v).thrust_n(row.throttle, 0.0, *SEA_LEVEL_SITE)`.
  - `family_gate(family: str, catalog: FpvCatalog) -> FamilyGate`. The miss for each row is
    |modelled − table| / table, and the worst row governs.
  - `offered_propellers(catalog: FpvCatalog, size_in: int) -> tuple[FpvPropeller, ...]`: props whose class matches
    and whose family passed.
  - `gate_notes(catalog: FpvCatalog) -> tuple[str, ...]`: one line per family, plus the statement "thrust-table gate
    15 % (controller's call, spec §10.3); tables compared at ISA sea level".
- The fixture helper `catalog_with_rows(scale: float) -> FpvCatalog` builds a fixture whose thrust rows are the
  model's own thrust × `scale`, so each test knows the miss in advance.

- [ ] **Step 1: Write the failing tests**

```python
def test_family_within_gate_is_offered():
    gate = family_gate("FX", catalog_with_rows(scale=1.10))
    assert gate.passed and gate.worst_miss == pytest.approx(1 - 1 / 1.10)
def test_family_beyond_gate_is_not_offered():
    gate = family_gate("FX", catalog_with_rows(scale=1.20))
    assert not gate.passed and "15 %" in gate.reason
def test_gate_uses_the_worst_row(): ...           # one row at 1.20 among rows at 1.00 -> not passed
def test_family_without_thrust_table_is_not_offered(): ...  # reason "no thrust table"
def test_offered_props_filter_size_class(): ...   # a passed 7-inch prop is not offered at size 5
def test_gate_notes_state_the_controllers_call():
    assert any("15 %" in n and "controller's call" in n for n in gate_notes(fixture_catalog()))
```

- [ ] **Step 2: Run** `$PYTEST tests/test_fpv_prop_gate.py`. Expected: FAIL.
- [ ] **Step 3: Implement** `drive.py` and `prop_gate.py`.
- [ ] **Step 4: Run** `$PYTEST tests/test_fpv_prop_gate.py`. Expected: PASS. Then print `gate_notes(fpv_catalog())`
  for the real catalogue and add the pass/fail list to `docs/research/2026-12-03-fpv-propulsion.md`.
- [ ] **Step 5: Commit** `feat: FPV drive model and 15 % thrust-table gate for prop families`.

---

### Task 10: Candidate set evaluated at its own MTOW

**Files:**
- Create: `src/tools/fpv/candidate.py`
- Test: `tests/test_fpv_candidate.py`

**Interfaces:**
- Consumes: from Task 9, `FpvSite`, `fpv_propulsor`, `air_on_table`; also `PROP_TIP_MACH_MAX`, `G0`, `WH_TO_J`,
  `OperatingPoint`.
- Produces:
  - `@dataclass(frozen=True) class FpvElectronics(gps: Optional[FpvGps], receiver, camera, vtx, antenna)`.
  - `@dataclass(frozen=True) class FpvParts(motor, propeller, pack, esc, flight_controller, electronics, frame:
    CommercialFrame)`, with `air_mass_kg -> float` (frame + 4 × (motor + prop) + ESC + pack + FC + electronics) and
    `names -> tuple[str, ...]`.
  - `@dataclass(frozen=True) class FpvRejection(rule: str, detail: str)`, with the rule constants `RULE_CELLS`,
    `RULE_AIR`, `RULE_MOTOR_CURRENT`, `RULE_STACK`, `RULE_PACK_C`, `RULE_HOVER`, `RULE_TIP_MACH`,
    `RULE_NO_ELECTRONICS`.
  - `@dataclass(frozen=True) class FpvEvaluation(parts, mtow_kg, thrust_to_weight, flight_time_min, hover:
    OperatingPoint, full_throttle_current_a, pack_current_a, hotel_power_w, unpowered: tuple[str, ...])`.
  - `lightest_electronics(catalog: FpvCatalog, gps_fitted: bool) -> FpvElectronics | FpvRejection`: the lightest
    part in each role, with the antenna connector equal to the VTX's.
  - `lightest_stack(catalog: FpvCatalog, series: int, channel_current_a: float) -> tuple[FpvEsc,
    FpvFlightController] | FpvRejection`: the lightest pair whose ESC continuous current is at least the channel
    current, whose two parts are both rated for `series`, and whose mounts are equal.
  - `hotel_power_w(fc: FpvFlightController, electronics: FpvElectronics, payload_power_w: float) -> tuple[float,
    tuple[str, ...]]`. The VTX counts at `max_level_power_w`. Parts whose draw is unpublished are listed, not
    counted.
  - `evaluate_drive(motor, propeller, pack, frame, electronics, catalog: FpvCatalog, req: FpvRequirements, site:
    FpvSite, reserve_fraction: float) -> FpvEvaluation | FpvRejection`.
- Rule order. Each failing rule returns its rejection:
  1. The pack's series count is within the motor's rated cells.
  2. The site is on the prop table (`RULE_AIR`).
  3. Full throttle on the **charged** pack: `thrust_n(1.0)`, then `point_for_thrust` at that thrust. Reject when the
     result is None or the current is ≥ `motor.max_current_a × (1 − CURRENT_CLAMP_RTOL)`, with
     `CURRENT_CLAMP_RTOL = 1e-6`; that means the current clamp in `Propulsor._motor_torque_nm` was reached.
  4. `lightest_stack` finds an ESC and flight controller.
  5. 4 × the full-throttle current is ≤ `pack.max_continuous_a`.
  6. MTOW = `parts.air_mass_kg + req.payload_mass_kg`.
  7. Hover at W/4 on the nominal pack, also achievable on the sagged pack, with hover tip Mach ≤
     `PROP_TIP_MACH_MAX`.
  8. T/W = 4 × `thrust_n(1.0)` on the **sagged** pack / (MTOW × G0).
  9. Flight time = `capacity_wh × WH_TO_J × (1 − reserve) / (4 × hover.electrical_power_w + hotel) / 60`.

- [ ] **Step 1: Write the failing tests** (fixture catalogue)

```python
def test_evaluation_is_at_the_mtow_of_its_own_set():
    ev = evaluate_drive(...)
    assert ev.mtow_kg == pytest.approx(ev.parts.air_mass_kg + req.payload_mass_kg, rel=1e-12)
    nominal = fpv_propulsor(ev.parts.motor, ev.parts.propeller, ev.parts.pack.nominal_voltage_v)
    assert ev.hover == nominal.point_for_thrust("Hover", ev.mtow_kg * G0 / 4, 0.0, site.rho, site.mu, site.speed_of_sound_ms)
def test_heavier_pack_raises_mtow_and_lowers_thrust_to_weight(): ...
def test_cell_count_outside_motor_rating_is_rejected(): ...       # rule == RULE_CELLS
def test_full_throttle_over_motor_max_current_is_rejected(): ...  # rule == RULE_MOTOR_CURRENT
def test_stack_mount_patterns_must_match(): ...                   # 30.5 ESC with 20x20-only FCs -> RULE_STACK
def test_pack_c_rating_limits_current(): ...                      # rule == RULE_PACK_C
def test_hover_tip_mach_limit(): ...                              # rule == RULE_TIP_MACH
def test_unpublished_draw_is_listed_not_counted(): ...            # camera power None -> its name in ev.unpowered
def test_flight_time_keeps_the_battery_reserve(): ...             # formula with DEFAULT_ASSUMPTIONS.battery_reserve_fraction
def test_hot_high_site_lowers_thrust_to_weight():
    hot = evaluate_drive(..., site=fpv_site(3000.0, 30.0), ...)
    cold = evaluate_drive(..., site=SEA_LEVEL_SITE, ...)
    if isinstance(hot, FpvRejection):
        assert hot.rule == RULE_AIR
    else:
        assert hot.thrust_to_weight < cold.thrust_to_weight
        assert hot.hover.electrical_power_w > cold.hover.electrical_power_w
```

- [ ] **Step 2: Run** `$PYTEST tests/test_fpv_candidate.py`. Expected: FAIL.
- [ ] **Step 3: Implement** `candidate.py`.
- [ ] **Step 4: Run** `$PYTEST tests/test_fpv_candidate.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: evaluate an FPV part set at its own MTOW`.

---

### Task 11: FPV sizing — defaults, caps, objectives, `auto`

**Files:**
- Create: `src/tools/fpv/limits.py`, `src/tools/fpv/sizing.py`, `src/schemas/fpv_state.py` (`FpvSizingOutput`)
- Test: `tests/test_fpv_limits.py`, `tests/test_fpv_sizing.py`

**Interfaces:**
- Consumes: Tasks 9–10; `classify_group`; `SizingDivergenceError`; `DesignAssumptions`.
- Produces, in `limits.py`:
  - `class FpvSizingError(SizingDivergenceError)`.
  - `@dataclass(frozen=True) class Stated(value: float, basis: str)`. The basis is `"sourced: <url> (<date>)"` or
    `"user-stated"`.
  - `resolved_thrust_to_weight(req, catalog) -> Stated`.
  - `resolved_flight_time(req, catalog) -> Optional[Stated]`: required for a scout; for freestyle, the user's value
    or None.
  - `sourced_cap(catalog, size_in) -> Optional[Stated]`: the upper median of the freestyle `all_up_weight_kg` values
    at that size.
  - `weight_cap(req, catalog, size_in) -> Optional[Stated]`: freestyle only.
  - `frame_stand_in(catalog, size_in) -> CommercialFrame`: the frame of upper-median mass.
  - Messages:
    - `"no sourced default for {field} ({profile}): state {field} in the requirements"`;
    - `"no sourced freestyle weight cap for {size}-inch props: state weight_cap_kg"`;
    - `"weight_cap_kg {x} kg is above the sourced {size}-inch cap {cap} kg ({basis}): state a lower cap or none"`.
- Produces, in `fpv_state.py`, `class FpvSizingOutput` (frozen) with these fields:
  - `airframe_topology: Literal["fpv_quad"] = "fpv_quad"`, `fpv_profile`, `prop_size_in: int`, `mtow_kg`,
    `dod_group: Literal[1, 2, 3]`;
  - `mass_breakdown: dict[str, float]`, with keys `MASS_KEYS = ("frame", "motors", "propellers", "esc", "pack",
    "flight_controller", "gps", "receiver", "camera", "vtx", "antenna", "payload")`;
  - `thrust_to_weight`, `thrust_to_weight_min`, `thrust_to_weight_basis`;
  - `flight_time_min`, `flight_time_min_required: Optional`, `flight_time_basis: Optional[str]`;
  - `weight_cap_kg: Optional`, `weight_cap_basis: Optional[str]`;
  - `hover_throttle`, `hover_power_w`, `hotel_power_w`, `full_throttle_current_a`, `pack_current_a`;
  - the part names: `motor_name`, `propeller_name`, `esc_name`, `pack_name`, `flight_controller_name`,
    `gps_name: Optional`, `receiver_name`, `camera_name`, `vtx_name`, `antenna_name`, `frame_stand_in_name`;
  - `notes: tuple[str, ...]`.
- Produces, in `sizing.py`:
  - `TW_RANK_DECIMALS: Final[int] = 2`.
  - `scout_key(ev) -> tuple`: (MTOW, names).
  - `freestyle_key(ev) -> tuple`: (−round(T/W, 2), MTOW, names).
  - `@dataclass(frozen=True) class SizeFailure(size_in: int, reasons: tuple[str, ...], lightest_mtow_kg:
    Optional[float])`.
  - `best_at_size(req, catalog, size_in, assumptions) -> FpvEvaluation | SizeFailure`.
  - `size_fpv(req: FpvRequirements, assumptions: DesignAssumptions = DEFAULT_ASSUMPTIONS, catalog:
    Optional[FpvCatalog] = None) -> FpvSizingOutput`.
- Behaviour:
  - A set is feasible when T/W ≥ the minimum, flight time ≥ the requirement (when one is stated), and, for
    freestyle, MTOW ≤ the cap.
  - `auto` sizes every size in `PROP_SIZES_IN`, skips the failures (each reason goes in the notes) and returns the
    lightest of the per-size bests. If no size is feasible, it raises `FpvSizingError` listing each size's top
    limiting rules (with counts) and its lightest MTOW.
  - The notes always include:
    - the frame stand-in ("phase 1: commercial frame <name> stands in; replaced by the designed frame in step 2");
    - that wiring mass is not modelled;
    - the basis of the ESC efficiency;
    - `gate_notes`;
    - the parts whose draw is unpublished.

- [ ] **Step 1: Write the failing tests**

```python
# limits
def test_sourced_cap_is_the_upper_median_of_freestyle_all_up_weights():
    cat = fixture_catalog(builds=builds_at(5, [0.60, 0.70, 0.65, 0.80], category="freestyle")
                          + builds_at(5, [2.0], category="long_range"))
    assert sourced_cap(cat, 5).value == 0.70
def test_user_cap_lower_than_sourced_is_used(): ...   # basis == "user-stated"
def test_user_cap_above_sourced_cap_is_refused(): ... # FpvSizingError match "above the sourced 5-inch cap"
def test_freestyle_without_cap_asks_for_one(): ...    # no builds at the size, explicit size -> match "state weight_cap_kg"
def test_missing_default_asks_user_to_state_it(): ... # no practice rows -> "state flight_time_min" / "state thrust_to_weight_min"
def test_frame_stand_in_is_the_upper_median_frame(): ...
# sizing
def test_scout_picks_the_lightest_feasible_set(): ...
def test_longer_flight_time_picks_a_bigger_pack(): ...
def test_freestyle_picks_highest_thrust_to_weight_under_the_cap(): ...  # the higher-T/W set over the cap is not chosen
def test_freestyle_rounded_tw_tie_goes_to_the_lighter_set(): ...
def test_freestyle_flight_time_is_optional(): ...
def test_cap_below_lightest_feasible_names_the_lightest_mtow():
    with pytest.raises(FpvSizingError, match=rf"{lightest:.3f} kg"):
        size_fpv(req_with_cap(0.05), catalog=cat)
def test_auto_picks_the_lightest_size(): ...
def test_auto_size_skips_sizes_without_offered_props():
    out = size_fpv(FpvRequirements(mission_name="a", fpv_profile="scout"), catalog=props_only_at(5))
    assert out.prop_size_in == 5 and any("3-inch" in n and "no offered propellers" in n for n in out.notes)
def test_auto_skips_uncapped_freestyle_sizes(): ...
def test_auto_with_no_feasible_size_lists_each_size(): ...  # the message names each of 3-7 inch with a rule
def test_output_mass_closes():
    out = size_fpv(req, catalog=cat)
    assert set(out.mass_breakdown) == set(MASS_KEYS)
    assert sum(out.mass_breakdown.values()) == pytest.approx(out.mtow_kg, rel=1e-12)
def test_fpv_is_group_one(): ...
def test_notes_report_what_is_not_modelled(): ...  # stand-in, wiring, ESC efficiency, gate, unpublished draw
```

- [ ] **Step 2: Run** `$PYTEST tests/test_fpv_limits.py tests/test_fpv_sizing.py`. Expected: FAIL.
- [ ] **Step 3: Implement** `limits.py`, `FpvSizingOutput` and `sizing.py`.
- [ ] **Step 4: Run** `$PYTEST tests/test_fpv_limits.py tests/test_fpv_sizing.py tests/test_fpv_candidate.py`.
  Expected: PASS.
- [ ] **Step 5: Commit** `feat: FPV sizing with scout and freestyle objectives, caps and auto prop size`.

---

### Task 12: FPV BOM and the pipeline branch

**Files:**
- Modify: `src/schemas/fpv_state.py` (`FpvBOM`), `src/pipeline.py`
- Create: `src/tools/fpv/bom.py`
- Test: `tests/test_fpv_pipeline.py`

**Interfaces:**
- Consumes: `size_fpv`, `load_fpv_part`, `ensure_catalog`, `_write_json`, `_summary`.
- Produces:
  - `class FpvBOM` (frozen), with these fields:
    - `airframe_topology: Literal["fpv_quad"] = "fpv_quad"`;
    - `motor`, `motor_count: Literal[4] = 4`, `propeller`;
    - `esc`, a single 4-in-1;
    - `pack`, `flight_controller`, `gps: Optional`, `receiver`, `camera`, `vtx`, `antenna`;
    - `frame: CommercialFrame`, the stand-in;
    - `goggles: Optional[FpvGoggles]`, the ground kit;
    - `notes: tuple[str, ...] = ()`;
    - a computed `air_mass_kg`, which excludes the goggles and the payload.
  - `select_fpv_bom(db_path: Path, sizing: FpvSizingOutput) -> FpvBOM`. It takes the parts by name. The goggles are
    the lightest in the database, or None with a note.
  - In `pipeline.py`:
    - `FPV_LATER_STEPS_NOTE: Final[str] = ("FPV quad: step 1 only (requirements, catalogue, sizing, parts list). The
      frame designer, ArduCopter settings and simulator check, and the cost estimate and report are later steps, not
      built yet.")`.
    - `@dataclass(frozen=True) class FpvDesignRun(run_id: str, out_dir: Path, requirements: FpvRequirements, sizing:
      FpvSizingOutput, bom: FpvBOM, warnings: tuple[str, ...])`.
    - `_execute_fpv(req: FpvRequirements, run_id: str, out_dir: Path, db_path: Path, progress: Progress,
      assumptions: DesignAssumptions) -> FpvDesignRun`. It writes `requirements.json`, `sizing.json`, `bom.json` and
      `run_summary.json`. The summary has status "ok", both stages False, and warnings
      `[FPV_LATER_STEPS_NOTE, *sizing.notes]`.
    - `run_design(req: Requirements, ...) -> DesignRun | FpvDesignRun`. It routes `FpvRequirements` to
      `_execute_fpv` before `resolve_stages` runs. It raises `PipelineError(FPV_LATER_STEPS_NOTE)` when
      `with_aero_cad` or `with_sitl` is True. The failed-run summary path is shared with fixed-wing.

- [ ] **Step 1: Write the failing tests** (fixture catalogue patched into `fpv_catalog`)

```python
def test_bom_air_mass_matches_sizing(tmp_path): ...       # bom.air_mass_kg + req.payload_mass_kg == approx(sizing.mtow_kg)
def test_bom_unknown_part_name_is_refused(tmp_path): ...  # ComponentNotFoundError
def test_goggles_are_ground_kit_not_mtow(tmp_path): ...
def test_pipeline_routes_fpv_quad_to_the_fpv_branch(tmp_path, fixture_fpv):
    run = run_design(fpv_req, outputs_root=tmp_path, db_path=tmp_path / "c.db")
    assert isinstance(run, FpvDesignRun)
    assert {p.name for p in run.out_dir.iterdir()} == {"requirements.json", "sizing.json", "bom.json", "run_summary.json"}
    summary = json.loads((run.out_dir / "run_summary.json").read_text())
    assert summary["status"] == "ok" and FPV_LATER_STEPS_NOTE in summary["warnings"]
@pytest.mark.parametrize("flags", [{"with_aero_cad": True}, {"with_sitl": True}])
def test_fpv_run_refuses_later_stages(tmp_path, flags): ...              # PipelineError match "not built yet"
def test_fpv_run_never_reaches_openvsp_or_cost(tmp_path, monkeypatch): ...  # run_aero_cad / price_run patched to raise
def test_failed_fpv_run_writes_a_failed_summary(tmp_path, monkeypatch): ... # size_fpv raises FpvSizingError
```

- [ ] **Step 2: Run** `$PYTEST tests/test_fpv_pipeline.py`. Expected: FAIL.
- [ ] **Step 3: Implement** `FpvBOM`, `bom.py` and the pipeline branch.
- [ ] **Step 4: Run** `$PYTEST tests/test_fpv_pipeline.py tests/test_pipeline.py tests/test_fpv_isolation.py`.
  Expected: PASS.
- [ ] **Step 5: Commit** `feat: FPV parts list and pipeline branch that stops after sizing`.

---

### Task 13: Reference designs `fpv5_free` and `fpv7_scout` with goldens

**Files:**
- Modify:
  - `src/ui/examples.py`: add `FPV5_FREE` and `FPV7_SCOUT`.
  - `tests/reference_designs.py`: add `FPV_CASES` and `FPV_REFERENCE_BASIS`.
  - `tests/golden.py`: add `FPV_GOLDEN_DIR` (`.../golden/fpv`), `FPV_SNAPSHOT_KEYS = ("sizing", "bom")`, and
    `fpv_snapshot(case: str) -> dict[str, str]`, with display-only keys stripped.
- Create: `scripts/regenerate_fpv_golden.py`, `tests/test_fpv_golden.py`, `tests/data/golden/fpv/<case>/*.json`

**Interfaces:**
- `FPV5_FREE = FpvRequirements(mission_name="FPV 5-inch freestyle", fpv_profile="freestyle", prop_size_in=5,
  gps_fitted=False)`.
- `FPV7_SCOUT = FpvRequirements(mission_name="FPV 7-inch scout", fpv_profile="scout", prop_size_in=7)`.
- T/W and flight time come from `PRACTICE_DEFAULTS`. For any key in `MISSING_PRACTICE_DEFAULTS` (§10.8):
  - stop and ask the controller for the value;
  - set it on the requirement;
  - record `FPV_REFERENCE_BASIS[case][field] = "user-stated <date>"`.
- `FPV_CASES: dict[str, FpvRequirements] = {"fpv5_free": FPV5_FREE, "fpv7_scout": FPV7_SCOUT}`.

- [ ] **Step 1: Write the failing tests**

```python
STORED_FPV = sorted(FPV_GOLDEN_DIR.glob("*/*.json"))
@pytest.mark.parametrize("path", STORED_FPV, ids=[f"{p.parent.name}-{p.stem}" for p in STORED_FPV])
def test_fpv_reference_outputs_unchanged(path): ...   # fpv_snapshot(case)[key] == path.read_text()
def test_every_fpv_snapshot_is_stored():
    stored = {c: {p.stem for p in (FPV_GOLDEN_DIR / c).glob("*.json")} for c in FPV_CASES}
    assert stored == {c: set(FPV_SNAPSHOT_KEYS) for c in FPV_CASES}
def test_fpv5_free_is_a_capped_freestyle_without_gps():
    s = size_fpv(FPV5_FREE)
    assert s.prop_size_in == 5 and s.gps_name is None and s.weight_cap_kg is not None and s.mtow_kg <= s.weight_cap_kg
def test_fpv7_scout_meets_its_goals():
    s = size_fpv(FPV7_SCOUT)
    assert s.gps_name and s.flight_time_min >= s.flight_time_min_required and s.thrust_to_weight >= s.thrust_to_weight_min
def test_reference_basis_is_sourced_or_user_stated(): ...  # each basis starts "sourced: https://" or "user-stated"
```

- [ ] **Step 2: Run** `$PYTEST tests/test_fpv_golden.py`. Expected: FAIL (no snapshots).
- [ ] **Step 3: Implement** the constants, `fpv_snapshot` and the script. Run `$PY scripts/regenerate_fpv_golden.py`
  once and read both snapshots before committing them. The parts, T/W, flight time and cap must be plausible
  against the Task 5 comparables. If they are not, find the cause in the code, not in the snapshot.
- [ ] **Step 4: Run** `$PYTEST tests/test_fpv_golden.py tests/test_fpv_isolation.py tests/test_layout_golden.py`.
  Expected: PASS.
- [ ] **Step 5: Commit** `feat: fpv5_free and fpv7_scout reference designs with goldens`.

---

### Task 14: Step-1 gate

**Files:**
- Create: `docs/superpowers/plans/2026-12-03-fpv-step1-notes.md`

- [ ] **Step 1: Rebase check.** If `feat/kit-fix` has merged to master, rebase as the Global Constraints describe
  before continuing: `CATALOG_VERSION` takes a number of at least 19 (above every version either branch seeded,
  ruling FR-35), and the digest is recomputed from merged master
  in the rebase commit.
- [ ] **Step 2: Host suite**: run `$PYTEST` on the whole suite. Expected: all pass; Docker-marked tests skip on the
  host.
- [ ] **Step 3: Docker suite**: run the Docker command from the Global Constraints. Expected: all pass.
- [ ] **Step 4: Fixed-wing goldens unchanged.** `git diff --quiet <base> -- tests/data/golden/propulsion_matching
  tests/data/kit_designs` exits 0, where `<base>` is b401505, or merged master after a rebase. Then run
  `$PYTEST tests/test_fpv_isolation.py tests/test_layout_golden.py`. Expected: PASS.
- [ ] **Step 5: Size check.** Every new or modified `src/` file has 800 lines or fewer (`wc -l`), and every function
  is under 50 lines.
- [ ] **Step 6: Write the notes file** from `size_fpv(FPV5_FREE)`, `size_fpv(FPV7_SCOUT)` and `select_fpv_bom`. For
  each reference, record:
  - the requirements, with each value's basis;
  - the MTOW and the mass breakdown;
  - the T/W against its minimum, and the flight time against its requirement;
  - the cap and its basis;
  - the chosen parts, with their source URLs and dates;
  - the gate result for each prop family, with its worst miss;
  - everything not modelled: wiring, unpublished draws, the ESC efficiency basis, the ISA sea-level air used by the
    gate.

  Also record the declared research gaps, the `CATALOG_VERSION` used, and that both references are re-baselined in
  step 2 when the designed frame replaces the stand-in (§10.5).
- [ ] **Step 7: Commit** `docs: FPV step 1 gate notes`.

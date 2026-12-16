# Gusts and Flutter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Gust load cases (AEP-83 UL5.3 speeds, CS-VLA 341/425/443 method) in the wing, tail, tail-boom and EPP foam
checks; a NACA TN 4197 flutter estimate per wing and tail surface against AEP-83 UL.8's 1.22 V_D (gated only inside
TN 4197's calibrated range); and a crosswind plus two 1-cosine gusts flown on a straight AUTO leg on all three SITL
plants, each a gate with its critic fixes.

**Architecture:** Pure, sourced maths lives in three new `src/tools/structures/` modules (figures, gust loads,
flutter) that sizing, the kit and the report share. The gust cases enter the existing `tubes.load_cases` /
`tail_panel_load_n` / foam-check paths, so the lightest-passing stock picker grows the tubes by itself; flutter is a
soft requirement inside the same structure choice (D-box, then a stiffer tube) whose shortfall becomes a new critic
gate. The SITL bridge sets JSBSim's own atmosphere wind each frame on events the pilot triggers; a new AUTO-leg
module flies and scores the cases inside the existing attempt/retune loop, and a failed flight-gust gate routes back
to the critic for the tail-volume rule. **An early task (Task 5) only computes and reports the reference designs'
margins: STOP there for the user before any gate is switched on.**

**Tech Stack:** Python 3.11, pydantic, numpy, aerosandbox (ISA), JSBSim 1.3 (Python), pymavlink, ArduPlane 4.7
SITL (Docker), pytest; Streamlit UI and the FastAPI web API.

**Spec:** `docs/superpowers/specs/2026-12-16-gust-flutter-design.md` (approved 2026-12-16; its "Decisions (user)",
"Decisions from the builder check" and "Calls made without asking" are binding) and its sources brief
`docs/research/2026-12-16-gust-flutter-sources.md`.

## Global Constraints

- Never invent a figure. Every number in code carries its source (document, edition, clause) in a `*_BASIS` string
  or comment, or is flagged as an estimate in the same place; the figures this plan uses are listed in Task 1.
- Gust values are AEP-83 **Ed. A** v1 Ratification Draft 1 (2014) UL5.3: ±15.2 m/s at V_C, ±7.6 m/s at V_Cmax; the
  code records that they are Ed A's (Ed B 2016 and Ed 3 2023 are not public).
- Golden changes only where the feature legitimately changes the design, each with a recorded reason (Task 17 notes).
- The LLM never does the maths: no gust, flutter or SITL figure is ever chosen or moved by the LLM; new knobs: none.
- The LLM model and keys come only from the environment.
- The Streamlit app and the web API keep working; the API returns text verbatim (presenter strings unchanged in kind).
- Kit export is blocked only where it is today (no stock tube fits → `KitUnavailable`); flutter and flight-gust
  shortfalls are critic gates (run not converged, shortfall reported), never a kit refusal.
- Host tests: `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables /Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`
  (written `HOST <files>` below).
- Docker tests: `docker run --rm --user root -v "$PWD":/app -w /app isr-forge:latest sh -c 'pip install -q --root-user-action=ignore "fastapi>=0.115" "httpx>=0.27" && runuser -u forge -- env PATH="$PATH" python -m pytest -q -p no:cacheprovider <files>'`
  (written `DOCKER <files>` below). Pass files as separate arguments; never an unbounded wait loop.
- Commit messages: `<type>: <description>`, ending with
  `Co-Authored-By: WOZCODE <contact@withwoz.com>` and
  `Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G`.
- Between Tasks 6 and 17, golden snapshots, the golden digest pin and pinned masses in other tests may fail because
  the design legitimately changed: append each such failure (test id, which task moved it, one-line why) to
  `docs/superpowers/plans/2026-12-16-gust-flutter-notes.md` under "Expected golden moves" and leave it for Task 17.
  Any other failure is a bug in the task.

## Review Focus

1. **Records saved before this feature** (no `service_ceiling_m`, `structure_checks`, `gust_cases`): they load, the
   UI/API/report render them with no new rows, and the flutter altitude falls back to the requirement default. Tests
   in Tasks 9, 10, 14 and 16.
2. **A design with no kit** (Group 3, refused kit, shell mass model): the flutter gate is "not gated", the report
   says "not assessed (no kit)", nothing raises. Test in Task 11.
3. **TN 4197 range edges and bad inputs**: a panel exactly at AR 3.0 or t/c 10 % is gated (inclusive); zero,
   negative or non-finite GJ, chord or thickness raises `ValueError`, never a NaN margin. Test in Task 3.
4. **A gust flight that crashes or times out mid-leg** (or the mission upload is refused): that plant's gust cases
   become failed cases carrying the error, the attempt fails like a crashed plant, the retune steps down, nothing
   hangs. Tests in Tasks 13 and 14.
5. **The SITL ↔ critic loop terminates**: a flight-gust failure with the tail-volume knob at its bound ends
   `critic_exhausted` → report; a converged design whose SITL already passed never re-flies. Test in Task 15.

## File Structure

New:
- `src/tools/structures/gust_basis.py` — every sourced figure (value + `*_BASIS`), `design_speeds`, FoS warning,
  default ceiling, `figures()`.
- `src/tools/structures/gust_loads.py` — CS-VLA 341 load factor, K_g/μ_g, CS-VLA 425/443 tail increments, V-tail
  panel components, `WingGustBasis`, `wing_gust_cases`.
- `src/tools/structures/flutter.py` — TN 4197 Eq. 12/18/19, calibrated range, `FlutterEstimate`.
- `src/schemas/structure.py` — pydantic records `GustLoadRecord`, `TailGustRecord`, `FlutterRecord`,
  `StructureChecks` (CADArtifacts carries one).
- `src/tools/fabrication/structure_checks.py` — panel geometry and GJ of the built wing/tails; assembles
  `StructureChecks` (Task 4, used by the kit from Task 10).
- `scripts/gust_flutter_margins.py` — the Task 5 reference-design report.
- `src/tools/flight_control/wind.py` — wind events, the CS-VLA 333(c)(2) profile, NED wind at a time.
- `src/tools/flight_control/gust_flight.py` — AUTO straight-leg mission, the event sequence, per-case scoring.
- `docs/superpowers/plans/2026-12-16-gust-flutter-notes.md` — Task 5 results, expected golden moves, re-baseline
  reasons, Docker acceptance results.
- Tests: `tests/test_gust_basis.py`, `tests/test_gust_loads.py`, `tests/test_flutter.py`,
  `tests/test_structure_checks.py`, `tests/test_wing_gust_cases.py`, `tests/test_tail_gust_cases.py`,
  `tests/test_foam_gust.py`, `tests/test_flutter_choice.py`, `tests/test_flutter_gate.py`, `tests/test_sitl_wind.py`,
  `tests/test_gust_flight.py`, `tests/test_sitl_gust_scoring.py`, `tests/test_flight_gust_gate.py`,
  `tests/test_gust_presenters.py`, `tests/test_sitl_gust_docker.py`.

Modified (each in the task that needs it): `tubes.py`, `spar_choice.py`, `wing_stiffness.py`, `wing_parts.py`,
`build_kit.py`, `kit.py`, `epp_kit.py`, `foam_checks.py`, `load_case_basis.py` (fabrication);
`structures/spar_tube.py`; `sizing/epp_mass.py`, `sizing/mass_model.py`, `sizing/mission_solver.py`;
`flight_control/{flight_model,flight_test,sitl_bridge,sitl_validator,param_generator}.py`;
`aero_cad/cad_packer.py`; `schemas/{state,fabrication}.py`; `agent/{critic,nodes,graph,report}.py`;
`ui/{presenters,gate_text,results_panel}.py`; `api/run_detail.py`; golden data and pins (Task 17).

---

### Task 1: Sourced figures and design speeds

**Files:**
- Create: `src/tools/structures/gust_basis.py`
- Test: `tests/test_gust_basis.py`

**Interfaces:**
- Produces (each constant with a `<NAME>_BASIS: Final[str]` quoting the clause from the sources brief):
  - `AEP83_EDITION = "AEP-83 Ed. A v1, Ratification Draft 1 (2014)"`
  - `GUST_UDE_AT_VC_MS = 15.2`, `GUST_UDE_AT_VCMAX_MS = 7.6` (AEP-83 Ed A UL5.3; the same values for lateral gusts;
    the optional linear reduction above 6096 m is not applied — conservative, stated in the basis)
  - `VCMAX_TO_VD = 0.9` (AEP-83 UL2.1, its upper bound); V_D reuses `aero_model.VNE_TO_CRUISE` (1.4, basis already in
    `load_case_basis.ENVELOPE_SPEED_BASIS`; it satisfies CS-VLA 335's V_D ≥ 1.25 V_C)
  - `FLUTTER_MARGIN_ON_VD = 1.22` (AEP-83 UL.8), `ULTIMATE_FOS_HAZARDOUS = 1.5` (AEP-83 UL2.3)
  - `KG_NUMERATOR = 0.88`, `KG_DENOMINATOR_OFFSET = 5.3` (CS-VLA 341, Amdt 1)
  - `GUST_GRADIENT_CHORDS = 12.5` (CS-VLA 333(c)(2): U = (U_de/2)(1 − cos(2πs/25c̄)))
  - `KNOT_MS = 1852.0 / 3600.0` (definition of the knot), `CROSSWIND_KT = 10.0`, `CROSSWIND_MS = CROSSWIND_KT * KNOT_MS`
    (CS-VLA 233(a); the basis says "borrowed: no small-UAS flight-test value exists; AEP-83 asks only for a declared
    maximum")
  - `TN4197_X_COEFF_PSI = 39.3` (TN 4197 Eq. 19), `TN4197_GE_FACTOR = 6.0` (Eq. 12),
    `TN4197_PANEL_AR_RANGE = (0.5, 3.0)`, `TN4197_THICKNESS_RANGE = (0.01, 0.10)` (Fig. 4)
  - `ISA_SEA_LEVEL_PRESSURE_PA = 101325.0` (ISA definition; the p₀ of TN 4197 Eq. 18)
  - `@dataclass(frozen=True) class DesignSpeeds: v_c_ms: float; v_d_ms: float; v_cmax_ms: float`
  - `design_speeds(v_cruise_ms: float) -> DesignSpeeds` (V_C = the sized cruise speed; ValueError if not finite > 0)
  - `fos_warning(safety_factor: float) -> Optional[str]` (None at ≥ 1.5)
  - `default_service_ceiling_m() -> float` (reads `OperationalRequirements.model_fields["service_ceiling_m"].default`)
  - `figures() -> tuple[tuple[str, float, str], ...]` (name, value, basis), like `load_case_basis.figures`

- [ ] **Step 1: Write the failing tests**

```python
def test_design_speeds_follow_ul2_1_and_vne_to_cruise():
    s = design_speeds(20.0)
    assert (s.v_c_ms, s.v_d_ms, s.v_cmax_ms) == pytest.approx((20.0, 28.0, 25.2))
    assert s.v_d_ms >= 1.25 * s.v_c_ms  # CS-VLA 335

@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan])
def test_design_speeds_refuse_a_non_positive_cruise(bad): ...  # ValueError

def test_gust_speeds_are_ed_a_ul5_3():
    assert (GUST_UDE_AT_VC_MS, GUST_UDE_AT_VCMAX_MS) == (15.2, 7.6)
    assert "Ed. A" in GUST_UDE_AT_VC_MS_BASIS and "UL5.3" in GUST_UDE_AT_VC_MS_BASIS

def test_crosswind_is_ten_knots(): assert CROSSWIND_MS == pytest.approx(5.144, abs=1e-3)

def test_fos_warning_only_below_ul2_3():
    assert fos_warning(1.5) is None
    assert "1.5" in fos_warning(1.25) and "UL2.3" in fos_warning(1.25)

def test_every_figure_names_its_source():
    for name, value, basis in figures():
        assert math.isfinite(value) and any(tag in basis for tag in ("AEP-83", "CS-VLA", "TN 4197", "ISA", "knot"))

def test_default_ceiling_is_the_requirement_default(): assert default_service_ceiling_m() == 3000.0
```

- [ ] **Step 2: Run** `HOST tests/test_gust_basis.py` — expect FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement** `gust_basis.py` (constants, bases, the three functions). It imports nothing from
  `src.tools.fabrication` (sizing imports it).
- [ ] **Step 4: Run** `HOST tests/test_gust_basis.py` — expect PASS.
- [ ] **Step 5: Commit** `feat: sourced gust, flutter and crosswind figures (AEP-83 Ed A, CS-VLA, TN 4197)`.

### Task 2: Gust load maths (CS-VLA 341, 425, 443)

**Files:**
- Create: `src/tools/structures/gust_loads.py`
- Modify: `src/tools/flight_control/flight_model.py:48` (write `VTAIL_EFFECTIVE_ASPECT = FIN_END_PLATE_FACTOR * 1.5`
  with `FIN_END_PLATE_FACTOR` imported from `gust_loads`; value unchanged, so the params/JSBSim goldens stay identical)
- Test: `tests/test_gust_loads.py`

**Interfaces:**
- Consumes: Task 1 constants and `design_speeds`; `RHO0 = aero_model.air_properties(0.0)[0]` (the same sea-level
  density `tubes.SEA_LEVEL_DENSITY_KG_M3` uses; no fabrication import).
- Produces:
  - `FIN_END_PLATE_FACTOR: Final[float] = 1.55` (Raymer end-plate factor, the value `flight_model` already uses)
  - `@dataclass(frozen=True) class WingGustBasis: mtow_kg: float; wing_area_m2: float; mean_chord_m: float;
    aspect_ratio: float; v_cruise_ms: float` with properties `lift_slope_per_rad` (Helmbold on `aspect_ratio`: the
    wing-only slope CS-VLA 341 allows when the tails are treated separately; the kit is planned before VSPAERO) and
    `wing_loading_kg_m2`.
  - `wing_gust_basis(sizing: SizingOutput) -> WingGustBasis` (ValueError when `v_cruise_ms` is None).
  - `gust_mass_ratio(wing_loading_kg_m2: float, mean_chord_m: float, lift_slope_per_rad: float) -> float`
    (μ_g = 2(M/S)/(ρ₀ c̄ a); sea-level density, the builder-check decision)
  - `gust_alleviation_factor(mass_ratio: float) -> float` (K_g = 0.88 μ/(5.3 + μ))
  - `pratt_load_factor(wing_loading_kg_m2: float, mean_chord_m: float, lift_slope_per_rad: float, speed_ms: float,
    gust_ms: float) -> float` (n = 1 + ½ρ₀ V a K_g U / (M g / S); V taken as EAS)
  - `gust_load_factor(basis: WingGustBasis, speed_ms: float, gust_ms: float) -> float` (delegates to the above)
  - `@dataclass(frozen=True) class WingGustCase: label: Literal["V_C", "V_Cmax"]; speed_ms: float; gust_ms: float;
    load_factor: float; alleviation: float` with properties `q_pa` (½ρ₀V²) and `negative_load_factor`
    (2 − load_factor: the down gust)
  - `wing_gust_cases(basis: WingGustBasis) -> tuple[WingGustCase, WingGustCase]` (V_C with 15.2 m/s, V_Cmax with 7.6)
  - `DOWNWASH_FACTOR: Final[float] = 1.0` (flagged estimate: no downwash model; 1 is conservative, as
    `load_case_basis.GUST_METHOD_BASIS` already records)
  - `htail_gust_increment_n(case: WingGustCase, lift_slope_per_rad: float, area_m2: float, gust_ms: Optional[float] = None) -> float`
    (CS-VLA 425 in SI: ½ρ₀ K_g U V a_ht S_ht (1 − dε/dα), K_g the wing's; `gust_ms` defaults to `case.gust_ms`)
  - `KGT_UPPER_BOUND: Final[float] = KG_NUMERATOR` (flagged: CS-VLA 443's K_gt as μ_gt → ∞; no layout inertia
    estimate exists when the kit is planned, the CAD inertia comes after it, so the conservative bound is used)
  - `vtail_gust_increment_n(case: WingGustCase, lift_slope_per_rad: float, area_m2: float, gust_ms: Optional[float] = None) -> float`
    (CS-VLA 443 with K_gt = KGT_UPPER_BOUND)
  - `tail_lift_slope_per_rad(span_m: float, area_m2: float, is_fin: bool) -> float` (Helmbold on span²/area; a fin's
    aspect ratio times `FIN_END_PLATE_FACTOR`)
  - `panel_gust_load_n(case: WingGustCase, dihedral_deg: float, panel_area_m2: float, lift_slope_per_rad: float) -> float`
    — the panel-normal load: max(425 increment on U·|cos Γ|, 443 increment on U·|sin Γ|); a flat H-tail panel is pure
    425, a fin (Γ = 90°) pure 443.

- [ ] **Step 1: Write the failing tests** (hand-worked case in the docstring: M = 4 kg, S = 0.4 m² → M/S = 10 kg/m²,
  c̄ = 0.2 m, a = 5 /rad, V = 20 m/s, U = 15.2 m/s, ρ₀ = 1.225)

```python
def test_pratt_mass_ratio_and_alleviation_match_the_hand_worked_case():
    mu = gust_mass_ratio(10.0, 0.2, 5.0)
    assert mu == pytest.approx(16.32653, rel=1e-4)
    assert gust_alleviation_factor(mu) == pytest.approx(0.664339, rel=1e-4)

def test_pratt_load_factor_matches_the_hand_worked_case():
    assert pratt_load_factor(10.0, 0.2, 5.0, 20.0, 15.2) == pytest.approx(7.3069, rel=1e-3)

def test_wing_gust_cases_use_ul5_3_speeds_at_vc_and_vcmax():
    vc, vcmax = wing_gust_cases(WingGustBasis(4.0, 0.4, 0.2, 10.0, 20.0))
    assert (vc.speed_ms, vc.gust_ms, vcmax.speed_ms, vcmax.gust_ms) == pytest.approx((20.0, 15.2, 25.2, 7.6))

def test_htail_increment_matches_the_cs_vla_425_dan_form(): ...
    # K_g 0.664339, a 4.0, S 0.06: htail_gust_increment_n == approx(Kg*15.2*20*4.0*0.06/16.3*10, rel=3e-3)
    # (16.3 = 2/rho0 in daN: the clause's own constant)

def test_fin_increment_uses_the_conservative_kgt_bound(): ...  # == 0.5*RHO0*0.88*15.2*20*3.0*0.04 (19.66 N)

def test_vtail_panel_takes_the_larger_of_the_normal_components(): ...
    # dihedral 45 -> max of both; dihedral 0 -> == htail increment; dihedral 90 -> == fin increment

def test_wing_gust_basis_refuses_a_record_without_cruise_speed(): ...  # ValueError
def test_fin_end_plate_factor_keeps_the_flight_model_value(): assert VTAIL_EFFECTIVE_ASPECT == pytest.approx(2.325)
```

- [ ] **Step 2: Run** `HOST tests/test_gust_loads.py` — FAIL (import error).
- [ ] **Step 3: Implement** the module and the `flight_model` extraction.
- [ ] **Step 4: Run** `HOST tests/test_gust_loads.py tests/test_flight_control.py tests/test_layout_golden.py` — PASS
  (params/JSBSim goldens unchanged).
- [ ] **Step 5: Commit** `feat: CS-VLA 341/425/443 gust load factors and tail increments`.

### Task 3: TN 4197 flutter maths

**Files:**
- Create: `src/tools/structures/flutter.py`
- Test: `tests/test_flutter.py`

**Interfaces:**
- Consumes: Task 1 constants and `design_speeds`; `aero_model.speed_of_sound_ms`, `air_properties`; ISA pressure from
  `aerosandbox.Atmosphere(altitude=...).pressure()`; `PSI_TO_PA` imported from `load_case_basis` (its existing
  definition, one figure).
- Produces:
  - `@dataclass(frozen=True) class PanelGeometry: length_m: float; mid_chord_m: float; thickness_ratio: float;
    taper_ratio: float` with property `aspect_ratio` (A = L / c₀.₅₀, TN 4197's panel AR); `__post_init__` raises
    ValueError on a non-finite or non-positive field.
  - `effective_shear_modulus_pa(gj_nm2: float, chord_m: float, thickness_m: float) -> float` (Eq. 12: 6GJ/(c t³))
  - `flutter_parameter_pa(aspect_ratio: float, thickness_ratio: float) -> float` (Eq. 19, X in Pa)
  - `pressure_ratio(altitude_m: float) -> float`
  - `flutter_speed_ms(g_e_pa: float, panel: PanelGeometry, altitude_m: float) -> float` (Eq. 18; ISA speed of sound
    and p/p₀ at the altitude; true airspeed)
  - `in_calibrated_range(panel: PanelGeometry) -> bool` (inclusive on both ranges)
  - `required_flutter_speed_ms(v_cruise_ms: float, altitude_m: float) -> float` (1.22 V_D with V_D as EAS, × √(ρ₀/ρ)
    → TAS at the altitude)
  - `@dataclass(frozen=True) class FlutterEstimate: surface: str; flutter_speed_ms: float; required_ms: float;
    gated: bool; panel: PanelGeometry; gj_nm2: float; altitude_m: float` with properties `margin` (V_f / required),
    `passes` (V_f ≥ required), `shortfall_ms` (max(0, required − V_f)).
  - `estimate_flutter(surface: str, gj_nm2: float, panel: PanelGeometry, v_cruise_ms: float, altitude_m: float) -> FlutterEstimate`
    (G_E from GJ at the panel's mid chord and thickness `thickness_ratio × mid_chord_m`; `gated = in_calibrated_range`)

- [ ] **Step 1: Write the failing tests**

```python
def test_eq18_hand_worked_case_flutters_at_the_speed_of_sound():
    # A = 2, t/c = 0.1, lambda = 1, sea level: X = 39.3*8/(0.001*4) = 78,600 psi; G_E = X -> Vf == a
    panel = PanelGeometry(length_m=0.4, mid_chord_m=0.2, thickness_ratio=0.1, taper_ratio=1.0)
    assert flutter_parameter_pa(2.0, 0.1) == pytest.approx(78_600 * PSI_TO_PA)
    assert flutter_speed_ms(78_600 * PSI_TO_PA, panel, 0.0) == pytest.approx(speed_of_sound_ms(0.0))

def test_four_times_the_modulus_doubles_the_flutter_speed(): ...
def test_quarter_pressure_doubles_the_flutter_speed(monkeypatch): ...  # pressure_ratio -> 0.25 (speed of sound fixed)
def test_eq12_effective_modulus(): assert effective_shear_modulus_pa(1.0, 0.2, 0.02) == pytest.approx(6 / (0.2 * 8e-6))
def test_required_speed_is_1_22_vd_in_tas(): ...  # sea level == 1.22*1.4*20; at 3000 m larger by sqrt(rho0/rho)
def test_range_edges_are_inclusive(): ...  # AR 3.0 & t/c 0.10 -> True; AR 3.01 -> False; t/c 0.009 -> False
@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_bad_geometry_or_stiffness_raises(bad): ...  # PanelGeometry(field=bad) and estimate_flutter(gj_nm2=bad) -> ValueError
def test_estimate_reports_margin_and_shortfall(): ...  # passes == (margin >= 1); shortfall 0 when passing
```

- [ ] **Step 2: Run** `HOST tests/test_flutter.py` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `HOST tests/test_flutter.py tests/test_load_case_basis.py` — PASS.
- [ ] **Step 5: Commit** `feat: NACA TN 4197 flutter estimate against AEP-83 UL.8`.

### Task 4: Structure assessment of the built wing and tails (no gating)

**Files:**
- Create: `src/schemas/structure.py`, `src/tools/fabrication/structure_checks.py`
- Modify: `src/tools/fabrication/wing_stiffness.py` (extract the per-strip GJ of `wing_stiffness()`),
  `src/tools/fabrication/tubes.py` (one helper)
- Test: `tests/test_structure_checks.py`

**Interfaces:**
- Consumes: Tasks 1–3; `spar_member_at`, `dbox_cell_at`, `dbox_gj_nm2`; `wing_parts.panel_planform`,
  `panel_start_m`; `layout.TAIL_AIRFOIL_NAME`; `AirfoilShape.thickness_ratio`; the R35 `tubes.tail_panel_load_n`.
- Produces:
  - `tubes.tube_torsional_stiffness_nm2(tube: TubeStock, settings: FabricationSettings) -> float`
    (`carbon_shear_modulus_pa × polar_moment_m4`)
  - `wing_stiffness.torsional_stiffness_nm2_at(spar: SparPlan, airfoil: AirfoilShape, dbox_thickness_m: Optional[float],
    chord_at: Callable[[float], float], y_m: float, settings: FabricationSettings) -> float` — the arithmetic
    `wing_stiffness()` uses per strip (tube + D-box); `wing_stiffness()` keeps its vectorised path, and a test pins
    that both agree.
  - `src/schemas/structure.py` (frozen pydantic, `extra="forbid"`):
    `GustLoadRecord(case: str, speed_ms: float, gust_ms: float, load_factor: float, alleviation: float)`;
    `TailGustRecord(surface: str, gust_panel_load_n: float, r35_panel_load_n: float, governing: Literal["gust", "r35"],
    balancing_load_included: bool)`;
    `FlutterRecord(surface: str, flutter_speed_ms: float, required_ms: float, gated: bool, panel_aspect_ratio: float,
    thickness_ratio: float, passed: bool)`;
    `StructureChecks(altitude_m: float, wing_gust: tuple[GustLoadRecord, ...], tail_gust: tuple[TailGustRecord, ...],
    flutter: tuple[FlutterRecord, ...], notes: tuple[str, ...] = ())` with property `flutter_shortfalls`
    (gated records that fail).
  - `structure_checks.py`:
    - `wing_panel_geometry(layout: AircraftLayout, airfoil: AirfoilShape, joint_y_m: float) -> PanelGeometry`
      (exposed panel from the joint to the tip; mid chord at the panel's 50 % station; taper tip/root)
    - `tail_panel_geometry(layout: AircraftLayout, surface: PlacedTailSurface, tail_airfoil: AirfoilShape,
      settings: FabricationSettings) -> PanelGeometry` (from `panel_start_m` to the tip of `panel_planform`)
    - `member_at(segments: Sequence[SparSegment], s_m: float) -> TubeStock`
    - `wing_flutter(spar: SparPlan, layout: AircraftLayout, airfoil: AirfoilShape, settings: FabricationSettings,
      v_cruise_ms: float, altitude_m: float) -> FlutterEstimate` (GJ by `torsional_stiffness_nm2_at` at the panel's
      50 % station, with the spar's D-box when it has one)
    - `tail_flutter(layout, surface: PlacedTailSurface, members: Sequence[SparSegment], tail_airfoil, settings,
      v_cruise_ms: float, altitude_m: float) -> FlutterEstimate` (GJ = the carbon member at the 50 % station only;
      ribs, film and foam contribute none — a flagged, conservative estimate, consistent with
      `foam_assumptions`' "the foam gives no bending or torsion stiffness")
    - `tail_gust_records(sizing: SizingOutput, layout: AircraftLayout, settings: FabricationSettings) -> tuple[TailGustRecord, ...]`
      (per surface: the max over both `WingGustCase`s of `panel_gust_load_n` against R35; `balancing_load_included=False`)
    - `NO_BALANCING_NOTE: Final[str] = "No trim balancing tail load is available when the kit is planned: each tail
      takes the gust increment alone (CS-VLA 425/443) or its R35 load, whichever is larger."`
    - `tail_members_from_tubes(layout: AircraftLayout, tubes: Mapping[str, TubeStock], settings) -> dict[str, tuple[SparSegment, ...]]`
      (a built-up tail's one tube as a single segment from `panel_start_m` to the tip)
    - `structure_checks(sizing: SizingOutput, layout: AircraftLayout, airfoil: AirfoilShape, spar: SparPlan,
      tail_members: Mapping[str, Sequence[SparSegment]], settings: FabricationSettings, altitude_m: float) -> StructureChecks`

- [ ] **Step 1: Write the failing tests** (saved g1 kit design: `saved_kit_design("g1")`, `layout_from_sizing`,
  `load_airfoil`, `wing_spar_choice`, `tail_spar_tubes`)

```python
def test_station_gj_matches_the_stiffness_check_strips(): ...
    # torsional_stiffness_nm2_at at three stations == the gj array wing_stiffness builds there (rel 1e-12)
def test_tube_gj_is_g_times_polar_moment(): ...
def test_g1_wing_panel_is_outside_tn4197_and_advisory(): ...  # panel AR > 3 -> gated False
def test_g1_tails_are_inside_the_range_and_gated(): ...
def test_structure_checks_lists_both_wing_gust_cases_and_every_tail(): ...
    # wing_gust labels ("V_C", "V_Cmax"); one TailGustRecord per tail; flutter for "wing" and each tail
def test_tail_gust_record_says_the_balancing_load_is_not_included(): ...  # and NO_BALANCING_NOTE in notes
def test_checks_round_trip_through_json(): ...
```

- [ ] **Step 2: Run** `HOST tests/test_structure_checks.py` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `HOST tests/test_structure_checks.py tests/test_wing_stiffness.py tests/test_dbox_ladder.py
  tests/test_epp_stiffness.py` — PASS (no behaviour change).
- [ ] **Step 5: Commit** `feat: gust and flutter assessment of the built wing and tails (report only)`.

### Task 5: Reference-design margins — results note for the user (no gating) — **STOP**

**Files:**
- Create: `scripts/gust_flutter_margins.py`, `docs/superpowers/plans/2026-12-16-gust-flutter-notes.md`

**Interfaces:**
- Consumes: `structure_checks` and its helpers (Task 4); sizing as `tests/golden.py` does it
  (`size_as_built(CASES[case], None, DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, seed_database(tmp))`),
  `layout_from_sizing`, `load_airfoil`, `spar_choice.wing_spar_choice`, `wing_parts.tail_spar_tubes` (built-up),
  `epp_kit.epp_tail_spars` (EPP); altitude `CASES[case].service_ceiling_m`.
- Produces: `main() -> None` printing one Markdown table per case for `g1`, `g1_vtail`, `g2_vtail`, `g3`,
  `g1_epp_hand`: MTOW, W/S, V_C / V_D / V_Cmax, μ_g, K_g, n at V_C and V_Cmax and the down-gust magnitude against
  `n_limit`; per tail surface the gust panel load vs R35 and which governs; per surface (wing, each tail) V_f,
  1.22 V_D (TAS at the ceiling), margin, gated/advisory, panel AR and t/c; the FoS check. A case whose spar or tail
  choice refuses prints its `KitUnavailable` text in place of its flutter rows (the gust rows need no kit).

- [ ] **Step 1: Run** `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables /Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python scripts/gust_flutter_margins.py`
  — expect five tables, no traceback.
- [ ] **Step 2: Write the notes** — section "Task 5: reference margins (not gated)": the tables verbatim, the commit
  they were computed on, and one line per case on what gating would change (e.g. "wing gust n above n_limit: heavier
  spar expected"; "htail flutter margin below 1, gated: stiffer tail tube expected"). Every figure comes from the
  script output; nothing is worked by hand.
- [ ] **Step 3: Commit** `docs: reference gust load factors and flutter margins before gating`.
- [ ] **Step 4: STOP.** Send the user the notes section and ask them to confirm the gate semantics (wing advisory,
  tails gated inside TN 4197's range, gust as extra load cases) before Task 6. Do not start Task 6 without their
  reply; record their decision verbatim at the top of the notes file.

### Task 6: Wing gust load cases (built-up kit and the shared EPP selection)

**Files:**
- Modify: `src/tools/fabrication/tubes.py` (`aero_torque_nm`, `SparTorsion`, `load_cases`, `plan_spar`,
  `root_torque_nm`, `wing_shear_n`, `plate_loads`), `src/tools/fabrication/spar_choice.py` (`kit_spar_torsion`,
  `_lightest_root`), `src/tools/structures/spar_tube.py` (`WingSparInputs`, `_wing_torsion`, `epp_wing_spar`,
  `_centre_moment_nm`)
- Test: `tests/test_wing_gust_cases.py`

**Interfaces:**
- Consumes: `WingGustBasis`, `WingGustCase`, `wing_gust_cases`, `wing_gust_basis` (Task 2).
- Produces:
  - `aero_torque_nm(..., load_factor: Optional[float] = None)` (None: `settings.n_limit`, unchanged behaviour)
  - `@dataclass(frozen=True) class GustTorque: case: WingGustCase; torque_at: Callable[[float], float]`
  - `SparTorsion.gusts: tuple[GustTorque, ...] = ()`
  - `load_cases(mtow_kg, semi_span_m, y_m, boom_y_m, torsion, settings, gusts: Sequence[GustTorque] = ()) -> tuple[LoadCase, ...]`
    — the existing cases first (flight, then hover), then one `(elliptic_moment_nm(mtow, n_gust, b, y), torque_at(y))`
    per gust. Every caller passes `gusts=torsion.gusts` (`plan_spar`'s `cases` and its centre moment, `root_torque_nm`,
    `_lightest_root`, `epp_wing_spar`'s `cases`, `_centre_moment_nm`), so the members, the socket and the R31 pin see
    the gust; the centre-moment calls keep `torsion=None` so the hover moment is unchanged.
  - `WingSparInputs.gust_basis() -> WingGustBasis` (S = semi_span·root_chord·(1 + taper), c̄ = S / (2·semi_span),
    MTOW, AR, cruise speed: the numbers `wing_gust_basis(sizing)` gives for the sizing the inputs came from)
  - `tubes.wing_design_load_factor(sizing: SizingOutput, settings: FabricationSettings) -> float`: max(n_limit, every
    gust n); `wing_shear_n` (R27) uses it; `plate_loads.down_n` (R32) uses max(n_limit, every |negative gust n|). A
    record without `v_cruise_ms` keeps n_limit (the kit already refuses it, `require_cruise_speed`).

- [ ] **Step 1: Write the failing tests**

```python
def test_no_gusts_leaves_load_cases_unchanged(): ...  # gusts=() equals the pre-change tuple for g1 at the joint
def test_each_gust_adds_its_moment_and_torque():
    cases = load_cases(m, b, y, None, torsion, settings, gusts=torsion.gusts)
    vc = torsion.gusts[0]
    assert cases[1] == (elliptic_moment_nm(m, vc.case.load_factor, b, y), vc.torque_at(y))
def test_kit_torsion_carries_the_vc_and_vcmax_gusts(): ...  # labels; torque == aero_torque_nm(..., case.q_pa, y, settings, load_factor=n)
def test_gust_torque_uses_q_at_its_own_speed(): ...  # equal n (monkeypatched): V_Cmax torque > V_C torque
def test_epp_inputs_and_the_kit_see_the_same_gust_basis(): ...  # g1_epp_hand: rel 1e-9 on every field
def test_gust_governed_spar_is_no_lighter_than_without_gusts(monkeypatch): ...
    # g1: baseline with wing_gust_cases monkeypatched to (); root tube area with gusts >= baseline
def test_plate_loads_take_the_larger_of_n_limit_and_the_gust(): ...
def test_a_gust_no_stock_tube_carries_refuses_with_the_existing_message(): ...
    # settings whose stock is the smallest tube only: KitUnavailable text == str(unavailable_at(joint))
```

- [ ] **Step 2: Run** `HOST tests/test_wing_gust_cases.py` — FAIL.
- [ ] **Step 3: Implement** (`kit_spar_torsion` and `_wing_torsion` build one `GustTorque` per `wing_gust_cases`
  entry; the EPP one memoised per station like the flight torque).
- [ ] **Step 4: Run** `HOST tests/test_wing_gust_cases.py tests/test_fabrication_tubes.py tests/test_fabrication_structure.py
  tests/test_epp_sizing.py tests/test_epp_stiffness.py tests/test_root_choice.py tests/test_lightest_stock.py` — the new
  tests PASS; record expected golden/pin moves in the notes.
- [ ] **Step 5: Commit** `feat: wing gust load cases at V_C and V_Cmax in the spar, socket, pin and plates`.

### Task 7: Tail gust loads (H-tail, V-tail panels, fin, tail boom, EPP tail spars)

**Files:**
- Modify: `src/tools/fabrication/tubes.py` (`tail_panel_load_n`, new `tail_panel_gust_load_n`),
  `src/tools/structures/spar_tube.py` (`tail_panel_load_n`), `src/tools/sizing/epp_mass.py` (`tail_panel_inputs`,
  `epp_tail_spar_mass_kg`), `src/tools/sizing/mass_model.py` (`_epp_structure_mass`), `src/tools/fabrication/epp_kit.py`
  (`epp_tail_spars`), `src/tools/fabrication/load_case_basis.py` (gust entries), `src/schemas/fabrication.py`
  (`UNCHECKED_KIT_LOAD_CASES`), `src/agent/report.py` (`TAIL_GUST_SCOPE_NOTE` → `TAIL_GUST_NOTE`),
  `src/tools/fabrication/structure_checks.py` (`tail_gust_records` compares against the old R35 value explicitly)
- Test: `tests/test_tail_gust_cases.py`; update `tests/test_as_built_gate.py:181-195`,
  `tests/test_fabrication_export.py:348`, `tests/test_fabrication_ui.py:295-301`, `tests/test_kit_fix_final_minors.py:28`

**Interfaces:**
- Consumes: `panel_gust_load_n`, `tail_lift_slope_per_rad`, `wing_gust_cases`, `wing_gust_basis` (Task 2).
- Produces:
  - `tubes.r35_panel_load_n(sizing, surface, settings) -> float` (today's `tail_panel_load_n` body, renamed)
  - `tubes.tail_panel_gust_load_n(sizing: SizingOutput, surface: PlacedTailSurface) -> float` (max over both
    `WingGustCase`s; 0.0 for a record without `v_cruise_ms`)
  - `tubes.tail_panel_load_n(sizing, surface, settings) -> float` = max(R35, gust) — so `tail_boom_loads` (R26) and
    `wing_parts.tail_spar_loads` take the gust with no other change (V-tail per-panel normal load; the boom sums its
    |cos Γ| / |sin Γ| components as today).
  - `spar_tube.tail_panel_load_n(panel_area_m2, v_stall_ms, v_loiter_ms, settings, gust_load_n: float = 0.0) -> float`
    = max(R35, gust_load_n)
  - `epp_mass.tail_panel_inputs(surface: TailSurface, foam: EppFoam, wing: WingGustBasis, settings=...) -> TailPanelInputs`
    (sizing passes `WingGustBasis(mtow, geom.wing_area_m2, geom.mean_chord_m, geom.aspect_ratio, foam.v_cruise_ms)`,
    the kit `wing_gust_basis(sizing)`); `epp_tail_spar_mass_kg(surface, foam, wing, settings)`.
  - `load_case_basis`: `GUST_METHOD = "CS-VLA 341 (Pratt), 425, 443"`; `GUST_METHOD_BASIS` rewritten to state what is
    checked and why CS-VLA (AEP-83 gives speeds, no formula, and lists CS-VLA as a source document);
    `GUST_DERIVED_VELOCITY_MS = gust_basis.GUST_UDE_AT_VC_MS` (15.2, Ed A) with its basis; `figures()` appends
    `gust_basis.figures()`.
  - `UNCHECKED_KIT_LOAD_CASES = ("cruise-speed torsion", "landing loads (gear attachment, battery retention)")` — the
    V_D manoeuvre torsion stays unchecked (the gust cases are at V_C and V_Cmax).
  - `report.TAIL_GUST_NOTE: Final[str]` built from `GUST_METHOD_BASIS` sentences (the same no-drift rule), saying the
    balancing load is not included.

- [ ] **Step 1: Write the failing tests**

```python
def test_tail_panel_load_is_the_larger_of_r35_and_the_gust(): ...  # g1 htail
def test_vtail_panel_gust_uses_its_normal_components(): ...  # g1_vtail: == panel_gust_load_n(case, dihedral, S/2, slope) max over cases
def test_fin_takes_the_lateral_gust(): ...  # g1 fin (dihedral 90) == vtail_gust_increment_n(...) max over cases
def test_tail_boom_moment_grows_with_the_gust_panel_load(): ...  # >= the R35-only moment
def test_epp_tail_spar_sizing_and_kit_use_the_same_gust_load(): ...  # g1_epp_hand: sizing load_n == kit load_n
def test_tail_gust_is_no_longer_listed_as_unchecked(): assert "tail gust" not in UNCHECKED_KIT_LOAD_CASES
def test_tail_gust_note_is_taken_from_its_basis(): ...  # each sentence of the note body is in GUST_METHOD_BASIS
def test_gust_figures_are_ed_a(): assert GUST_DERIVED_VELOCITY_MS == 15.2
```

- [ ] **Step 2: Run** `HOST tests/test_tail_gust_cases.py` — FAIL.
- [ ] **Step 3: Implement;** update the four existing tests to the new text (they pin wording, not physics).
- [ ] **Step 4: Run** `HOST tests/test_tail_gust_cases.py tests/test_fabrication_tail.py tests/test_as_built_gate.py
  tests/test_fabrication_export.py tests/test_fabrication_ui.py tests/test_kit_fix_final_minors.py tests/test_load_case_basis.py
  tests/test_epp_sizing.py` — PASS apart from recorded golden/pin moves.
- [ ] **Step 5: Commit** `feat: tail and tail-boom gust loads (CS-VLA 425/443, V-tail panel components)`.

### Task 8: EPP foam checks under the gust

**Files:**
- Modify: `src/tools/fabrication/foam_checks.py` (`PanelLoad`, `wing_panel_loads`, `_tail_surface_loads`, messages)
- Test: `tests/test_foam_gust.py`

**Interfaces:**
- Consumes: `wing_gust_cases`, `wing_gust_basis`, `tubes.tail_panel_gust_load_n`, `spar_tube.tail_panel_load_n(..., gust_load_n)`.
- Produces: `PanelLoad.case: str = "manoeuvre"`; `wing_panel_loads(...)` returns the manoeuvre panels plus, per
  `WingGustCase`, panels whose lift is the elliptic lift of `case.load_factor × W/2` and whose torque uses q at
  `case.speed_ms` (Cm0 + full aileron, as the manoeuvre case); a tail panel's lift is the max(R35, gust) load, the same
  as its spar's. Crush and bond messages name the case ("… at the V_C gust").

- [ ] **Step 1: Write the failing tests**

```python
def test_wing_panels_are_checked_for_each_gust_case(): ...  # {"manoeuvre", "V_C gust", "V_Cmax gust"} per panel
def test_gust_panel_lift_scales_with_the_gust_load_factor(): ...  # lift(0) ratio == n_gust / n_limit
def test_tail_foam_panel_lift_matches_its_spar_load(): ...
def test_a_failing_gust_crush_names_the_case(): ...  # tiny crush allowable -> message contains "V_C gust"
```

- [ ] **Step 2: Run** `HOST tests/test_foam_gust.py` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `HOST tests/test_foam_gust.py tests/test_foam_checks.py tests/test_foam_parts.py` — PASS apart
  from recorded moves.
- [ ] **Step 5: Commit** `feat: EPP foam crush and bond checks at the gust cases`.

### Task 9: Flutter in the wing spar choice (D-box, then a stiffer spar)

**Files:**
- Modify: `src/schemas/state.py` (`SizingOutput.service_ceiling_m: Optional[Positive] = None`),
  `src/tools/sizing/mission_solver.py` (set it from `req.service_ceiling_m` beside `v_cruise_ms`, both sites:
  around lines 265 and 587), `src/tools/sizing/epp_mass.py` (`EppFoam.service_ceiling_m: float =
  default_service_ceiling_m()`, `wing_spar_inputs(..., altitude_m)`), `src/tools/fabrication/epp_kit.py`
  (`kit_epp_foam`, `kit_wing_spar_inputs`), `src/tools/fabrication/wing_stiffness.py` (`WingStiffness`,
  `stiffen_spar`), `src/tools/fabrication/spar_choice.py` (`_lightest_root`, `_choose`, `wing_spar_choice`),
  `src/tools/structures/spar_tube.py` (`WingSparInputs.altitude_m`, `epp_wing_spar`)
- Test: `tests/test_flutter_choice.py`

**Interfaces:**
- Consumes: `estimate_flutter`, `wing_panel_geometry`, `torsional_stiffness_nm2_at` (Tasks 3–4).
- Produces:
  - `structure_checks.flutter_altitude_m(sizing: SizingOutput) -> float` (`service_ceiling_m`, else
    `default_service_ceiling_m()`: "the requirement's ceiling, or the existing default")
  - `WingStiffness.flutter: Optional[FlutterEstimate] = None`; property `flutter_ok` (None, not gated, or passes);
    `passes` stays deflection and reversal only (the hard checks, unchanged).
  - `stiffen_spar(spar, check, settings, *, require_flutter: bool = False) -> SparPlan` — with `require_flutter` a
    rung is accepted only when `passes and flutter_ok` (bare tube, then the D-box ladder: the spec's first fix).
  - `wing_spar_choice(...)` runs the chain with `require_flutter=True` (the next root is the spec's "stiffer spar");
    when every root refuses there, it returns the `require_flutter=False` choice, whose `stiffness.flutter` carries the
    shortfall. The memo key includes `require_flutter`. A wing outside TN 4197's range is never gated, so its choice
    is unchanged.
  - `WingSparInputs.altitude_m: float = default_service_ceiling_m()`; `epp_wing_spar(wing, settings, *, insertion=False,
    require_flutter=True)` with the same fallback.

- [ ] **Step 1: Write the failing tests**

```python
def test_sizing_records_the_service_ceiling(): ...  # g1: sizing.service_ceiling_m == G1_ELECTRIC_FW.service_ceiling_m
def test_old_records_without_a_ceiling_use_the_requirement_default(): ...  # validate a dict without the key -> 3000.0
def test_an_out_of_range_wing_choice_is_unchanged_by_flutter(): ...  # g1 spar identical with flutter forced not gated
def test_a_gated_short_wing_takes_the_dbox_first(monkeypatch): ...
    # in_calibrated_range -> True; margins such that the bare tube fails and a D-box rung passes -> dbox_thickness_m set
def test_a_gated_wing_no_fix_reaches_keeps_the_lightest_and_reports(monkeypatch): ...
    # every rung short: no KitUnavailable; spar.stiffness.flutter.passes is False, shortfall_ms > 0
def test_epp_wing_choice_applies_the_same_soft_requirement(monkeypatch): ...
```

- [ ] **Step 2: Run** `HOST tests/test_flutter_choice.py` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `HOST tests/test_flutter_choice.py tests/test_wing_stiffness.py tests/test_dbox_ladder.py
  tests/test_epp_stiffness.py tests/test_schemas.py` — PASS apart from recorded moves (`service_ceiling_m` joins the
  sizing snapshots).
- [ ] **Step 5: Commit** `feat: wing flutter estimate in the spar choice, D-box then a stiffer spar where gated`.

### Task 10: Flutter in the tail spar choice; the kit and CAD carry the structure checks

**Files:**
- Modify: `src/tools/fabrication/tubes.py` (`smallest_passing`), `src/tools/fabrication/wing_parts.py`
  (`_tail_spar_tube`, `tail_spar_tubes`), `src/tools/structures/spar_tube.py` (`TailPanelInputs`, `epp_tail_spar`),
  `src/tools/sizing/epp_mass.py` (`tail_panel_inputs`), `src/tools/fabrication/kit.py` (`Kit.structure`),
  `src/tools/fabrication/build_kit.py` (`build_kit`), `src/tools/aero_cad/cad_packer.py` (`export_artifacts`),
  `src/schemas/state.py` (`CADArtifacts.structure_checks: Optional[StructureChecks] = None`)
- Test: `tests/test_flutter_choice.py` (tail tests), `tests/test_structure_checks.py` (kit/CAD record)

**Interfaces:**
- Consumes: `tail_flutter`, `tail_panel_geometry`, `structure_checks`, `flutter_altitude_m` (Tasks 4, 9).
- Produces:
  - `smallest_passing(cases, depth_m, settings, accept: Callable[[TubeStock], bool] = lambda _t: True) -> Optional[TubeStock]`
  - `_tail_spar_tube` takes the lightest tube passing strength and (where gated) flutter; else the lightest passing
    strength (the shortfall is reported, not refused).
  - `TailPanelInputs` gains `surface: str`, `panel: PanelGeometry`, `v_cruise_ms: float`, `altitude_m: float`;
    `epp_tail_spar(panel, settings, *, require_flutter: bool = True)` with the same fallback (flutter GJ = the member
    at the panel's 50 % station).
  - `Kit.structure: Optional[StructureChecks] = None`, set by `build_kit` from `structure_checks(...)` on the spar,
    the tail members it built (`tail_members_from_tubes` or the EPP members) and `flutter_altitude_m(sizing)`;
    `export_artifacts` copies it to `CADArtifacts.structure_checks`. A packed design without a kit has `None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_gated_short_tail_takes_the_next_stock_tube(monkeypatch): ...  # margin just short on the first tube -> heavier tube
def test_a_tail_no_tube_fixes_keeps_the_strength_tube_and_reports(monkeypatch): ...  # no refusal; record passed False
def test_epp_tail_spar_applies_the_same_soft_requirement(monkeypatch): ...
def test_the_g1_kit_carries_its_structure_checks(): ...  # kit.structure: wing + htail + vtail flutter, two wing gust cases
def test_cad_artifacts_without_structure_checks_still_validate(): ...  # an older cad dict loads with the field None
```

- [ ] **Step 2: Run** `HOST tests/test_flutter_choice.py tests/test_structure_checks.py` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `HOST tests/test_flutter_choice.py tests/test_structure_checks.py tests/test_fabrication_tail.py
  tests/test_fabrication_kit.py tests/test_schemas.py` — PASS apart from recorded moves.
- [ ] **Step 5: Commit** `feat: tail flutter in the tail spar choice; kit and CAD record the gust and flutter checks`.

### Task 11: The flutter critic gate and the UL2.3 factor-of-safety warning

**Files:**
- Modify: `src/agent/critic.py` (`GateName`, `GateResult.failed_cases`, `flutter_gate`, `evaluate_gates`),
  `src/agent/nodes.py` (`run_warnings`)
- Test: `tests/test_flutter_gate.py`

**Interfaces:**
- Consumes: `CADArtifacts.structure_checks` (Task 10), `fos_warning` (Task 1).
- Produces:
  - `GateName` adds `"flutter"` and `"flight_gust"` (the latter used in Task 15); `GateResult.failed_cases: tuple[str, ...] = ()`.
  - `flutter_gate(cad: CADArtifacts) -> GateResult`: `gated=False`, passed, detail "not assessed (no laser-cut kit)"
    when `structure_checks` is None; else it fails when any gated record fails, detail per surface like
    `"htail: flutter 41.2 m/s < 1.22 V_D 45.0 m/s (TAS at 3000 m), short by 3.8 m/s (NACA TN 4197 Eq. 18, estimate)"`,
    advisory surfaces as `"wing: 88.0 m/s vs 45.0 m/s (advisory: panel AR 5.6 outside TN 4197's 0.5–3)"`;
    `failed_cases` = the short surfaces.
  - `evaluate_gates` appends `flutter_gate(cad)`; `_rule_fixes` has no knob for it (the structure choice already tried
    the D-box and the stiffer spar), so `unfixable` lists `"flutter"` and the run ends not converged with the shortfall
    in the detail.
  - `run_warnings` adds `fos_warning(settings.safety_factor)` when not None (a warning only; the user sets it).

- [ ] **Step 1: Write the failing tests**

```python
def test_no_kit_is_not_gated(): ...  # structure_checks None -> passed, gated False, gate_status == "not gated"
def test_a_short_gated_tail_fails_with_its_shortfall(): ...  # "short by" in detail; failed_cases == ("htail",)
def test_a_short_advisory_wing_does_not_fail(): ...
def test_flutter_has_no_knob_fix_and_is_unfixable(): ...  # _rule_fixes(...) == [] and "flutter" in unfixable(...)
def test_a_low_safety_factor_is_a_warning_not_a_gate(): ...  # run_warnings has the UL2.3 text; gates unchanged
```

- [ ] **Step 2: Run** `HOST tests/test_flutter_gate.py` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `HOST tests/test_flutter_gate.py tests/test_agent.py tests/test_evaluator.py tests/test_gate_text.py` — PASS.
- [ ] **Step 5: Commit** `feat: flutter critic gate (gated surfaces only) and the UL2.3 safety-factor warning`.

### Task 12: Wind and gusts in the JSBSim physics (and the airspeed ArduPilot sees)

**Files:**
- Create: `src/tools/flight_control/wind.py`
- Modify: `src/tools/flight_control/sitl_bridge.py` (`JsonPhysicsBridge.trigger`, the per-frame wind,
  `BridgeStats.wind_starts`, truth keys)
- Test: `tests/test_sitl_wind.py` (host: JSBSim 1.3.3 is installed in `.venv`)

**Interfaces:**
- Consumes: `GUST_UDE_AT_VC_MS`, `GUST_GRADIENT_CHORDS`, `CROSSWIND_MS` (Task 1).
- Produces (`wind.py`):
  - `WindCase = Literal["vertical_gust", "lateral_gust", "crosswind"]`
  - `@dataclass(frozen=True) class WindEvent: case: WindCase; peak_ms: float; duration_s: float;
    direction_ned: tuple[float, float, float]` (unit vector the air moves toward; `duration_s == 0`: steady from onset)
  - `gust_duration_s(mean_chord_m: float, airspeed_ms: float) -> float` (2 × 12.5 c̄ / V: the 25 c̄ penetration
    distance converted at the airspeed, the builder-check decision)
  - `one_minus_cosine_ms(peak_ms: float, t_s: float, duration_s: float) -> float` (CS-VLA 333(c)(2); 0 outside the pulse)
  - `wind_events(heading_deg: float, mean_chord_m: float, airspeed_ms: float) -> tuple[WindEvent, WindEvent, WindEvent]`
    in flight order: vertical gust up (U_de 15.2), lateral gust from the right of the leg (U_de 15.2), steady crosswind
    from the right (`CROSSWIND_MS`)
  - `wind_ned_ms(active: Sequence[tuple[WindEvent, float]], t_s: float) -> tuple[float, float, float]` (sum over
    (event, start time) pairs)
- Produces (bridge): `trigger(event: WindEvent) -> None` (thread-safe; applied from the next physics frame, its start
  in bridge simulation time appended to `stats.wind_starts: list[tuple[str, float]]`); every frame sets
  `atmosphere/wind-north-fps`, `atmosphere/wind-east-fps`, `atmosphere/wind-down-fps` (JSBSim's own atmosphere wind,
  so `velocities/vt-fps`, alpha and beta see it — "into the exported JSBSim model", not ArduPilot's SIM_WIND); truth
  samples gain `wind_north_ms`, `wind_east_ms`, `wind_down_ms`. The JSON reply's `airspeed` is already
  `velocities/vt-fps` (air-relative, `sitl_bridge._state`): kept and pinned by a test, so the simulated pitot sees the
  gust — nothing to add.

- [ ] **Step 1: Write the failing tests**

```python
def test_profile_is_zero_at_the_ends_and_peaks_mid_pulse():
    assert one_minus_cosine_ms(15.2, 0.0, 0.4) == 0.0 and one_minus_cosine_ms(15.2, 0.2, 0.4) == pytest.approx(15.2)
    assert one_minus_cosine_ms(15.2, 0.1, 0.4) == pytest.approx(7.6) and one_minus_cosine_ms(15.2, 0.5, 0.4) == 0.0
def test_pulse_lasts_25_chords_at_the_airspeed(): assert gust_duration_s(0.2, 20.0) == pytest.approx(0.25)
def test_events_blow_from_the_right_of_the_leg_and_up(): ...  # heading 0: lateral/crosswind east < 0; vertical down < 0
def test_a_triggered_crosswind_reaches_jsbsim_and_the_reported_airspeed(tmp_path): ...
    # export the saved g1 design; bridge._fdm = bridge._load_fdm(); feed PWM_16 packets through bridge._handle;
    # after trigger(crosswind) the fdm wind-east-fps equals the event's east component / FT_TO_M and the reply's
    # "airspeed" differs from |"velocity"| (air-relative, not ground speed)
def test_wind_starts_are_recorded_in_bridge_time(tmp_path): ...
def test_no_trigger_means_still_air(tmp_path): ...  # wind properties stay 0: today's flights are unchanged
```

- [ ] **Step 2: Run** `HOST tests/test_sitl_wind.py` — FAIL.
- [ ] **Step 3: Implement** (a `queue.SimpleQueue` drained in `_handle`; `_initialise` clears the active events).
- [ ] **Step 4: Run** `HOST tests/test_sitl_wind.py tests/test_flight_control.py` — PASS.
- [ ] **Step 5: Commit** `feat: wind and 1-cosine gusts in the SITL JSBSim physics`.

### Task 13: The AUTO straight leg with the crosswind and gusts, and its scoring

**Files:**
- Create: `src/tools/flight_control/gust_flight.py`
- Modify: `src/tools/flight_control/flight_test.py` (`Sample.xtrack_m: float = 0.0`; the pilot keeps `lat_deg`,
  `lon_deg`, `heading_deg` from GLOBAL_POSITION_INT and `xtrack_m` from NAV_CONTROLLER_OUTPUT.xtrack_error;
  `FlightLog.wind_events`, `FlightLog.truth`; `fly_acceptance_test(..., trigger: Optional[Callable[[WindEvent], None]] = None,
  gust_facts: Optional[GustFlightFacts] = None)` flies the leg after the doublets when both are given),
  `src/tools/flight_control/param_generator.py` (`sitl_overrides` adds `"STICK_MIXING": 0`: SITL-only, so the response
  is the autopilot's alone)
- Test: `tests/test_gust_flight.py`

**Interfaces:**
- Consumes: `wind_events`, `WindEvent`, `WindCase` (Task 12); `step_metrics.SETTLING_BAND`; `runtime.MAX_SETTLING_S`;
  `flight_test.CRUISE_SETTLE_S`, `PRE_STEP_HOLD_S`, `STEP_HOLD_S`, `MODE_TIMEOUT_S`; `jsbsim_exporter.lift_table`.
- Produces:
  - `@dataclass(frozen=True) class GustFlightFacts: mean_chord_m: float; airspeed_ms: float`
  - `@dataclass(frozen=True) class WindEventRecord: case: WindCase; pilot_t_s: float; bridge_t_s: Optional[float];
    duration_s: float`
  - `leg_waypoint(lat_deg: float, lon_deg: float, heading_deg: float, distance_m: float) -> tuple[float, float]`
    (flat earth, the inverse of `sitl_bridge.north_east_m`)
  - `leg_duration_s(pulse_s: float) -> float` = CRUISE_SETTLE_S + 3 × (PRE_STEP_HOLD_S + pulse_s + STEP_HOLD_S)
    (existing figures only); the leg is `params["AIRSPEED_MAX"] × leg_duration_s` long (the wind is across the leg, so
    the along-track ground speed cannot exceed it; no margin figure is invented)
  - `upload_leg(pilot: SitlPilot, waypoint: tuple[float, float], alt_m: float) -> None` (MISSION_COUNT, then answer
    each MISSION_REQUEST(_INT) with MISSION_ITEM_INT: seq 0 home, seq 1 NAV_WAYPOINT at relative altitude; a non-zero
    MISSION_ACK or none in MODE_TIMEOUT_S raises `SitlFlightError`)
  - `fly_gust_leg(pilot: SitlPilot, params: Mapping[str, float], facts: GustFlightFacts,
    trigger: Callable[[WindEvent], None]) -> None` — centre the sticks, upload, AUTO, wait CRUISE_SETTLE_S, then per
    event: hold PRE_STEP_HOLD_S, trigger, record a `WindEventRecord`, wait pulse + STEP_HOLD_S. Vertical, lateral, then
    the crosswind, which stays on to the end of the leg.
  - `@dataclass(frozen=True) class GustLimits: roll_limit_deg: float; pitch_max_deg: float; pitch_min_deg: float;
    stall_alpha_deg: float; recovery_s: float`; `gust_limits(params: Mapping[str, float], model: FlightModel) -> GustLimits`
    (ROLL_LIMIT_DEG, PTCH_LIM_MAX_DEG, PTCH_LIM_MIN_DEG from the flown params: "the autopilot's configured limits";
    stall alpha from `lift_table`; `recovery_s = MAX_SETTLING_S`: "the existing settling time")
  - `recovery_time_s(times_s: Sequence[float], values: Sequence[float], onset_t_s: float, end_t_s: float,
    window_s: float) -> float` — the excursion from the pre-event mean (the PRE_STEP_HOLD_S before onset); band =
    max(SETTLING_BAND × the peak excursion, the pre-event peak-to-peak); the time from `end_t_s` (pulse end) to the last
    exit from the band; `window_s` if it never settles; 0.0 if it never leaves the band
  - `@dataclass(frozen=True) class GustCaseScore: case: WindCase; peak_bank_deg: float; peak_pitch_deg: float;
    min_pitch_deg: float; max_alpha_deg: float; stalled: bool; track_recovery_s: float; altitude_recovery_s: float;
    passed: bool; error: Optional[str] = None` with properties `limit_exceeded` (bank/pitch outside the limits,
    stalled, or error) and `recovery_only_failure`
  - `score_gust_cases(log: FlightLog, limits: GustLimits) -> tuple[GustCaseScore, ...]` — per recorded event over its
    window (pulse + STEP_HOLD_S): peak |bank| and pitch extremes from telemetry; `stalled` = JSBSim truth alpha above
    the stall alpha at any sample **after the pulse has ended** (the in-pulse peak is reported as `max_alpha_deg`,
    AEP-83 UL47.4's "characterise", not gated); cross-track and altitude recovery; `passed` = within the limits, not
    stalled, both recoveries ≤ `limits.recovery_s`. An event the flight never reached is a failed case with
    `error="not flown"`.

- [ ] **Step 1: Write the failing tests** (fake connection objects, as in `tests/test_sitl_validation.py`)

```python
def test_leg_waypoint_lies_ahead_on_the_heading(): ...  # heading 90: same lat, east by distance (round trip < 0.1 m)
def test_leg_is_long_enough_at_the_max_airspeed(): ...
def test_upload_answers_every_request_then_returns_on_ack(): ...
def test_a_refused_or_silent_upload_is_a_readable_flight_error(): ...  # ACK type 1 / no ACK -> SitlFlightError
def test_gust_leg_triggers_vertical_lateral_then_crosswind_and_records_them(): ...
def test_recovery_time_uses_the_band_and_the_noise_floor(): ...  # decay; noise-only -> 0.0; never settles -> window
def test_an_in_pulse_alpha_peak_is_reported_not_a_stall(): ...
def test_alpha_above_stall_after_the_pulse_is_a_stall(): ...
def test_bank_beyond_the_roll_limit_fails_the_case(): ...
def test_slow_track_recovery_alone_is_a_recovery_only_failure(): ...
def test_an_event_never_reached_scores_as_not_flown(): ...  # Review Focus 4
def test_stick_mixing_is_off_in_sitl_only(): ...  # in sitl_overrides(), not in generate_params(...)
```

- [ ] **Step 2: Run** `HOST tests/test_gust_flight.py` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `HOST tests/test_gust_flight.py tests/test_sitl_validation.py tests/test_flight_control.py` — PASS
  (`STICK_MIXING` is in `tests/data/arduplane_4.7.2_param_names.txt`; the params golden is `generate_params` only, so
  it does not move).
- [ ] **Step 5: Commit** `feat: AUTO straight-leg crosswind and 1-cosine gust flight with scoring`.

### Task 14: Gust cases in every SITL attempt and the shared gain-retune loop

**Files:**
- Modify: `src/tools/flight_control/sitl_validator.py` (`fly`, `score`, `AttemptResult`, `_case_severity`, `combine`,
  `next_gain_scale`, `_report`, `_case_results`, `generate_and_verify_fcs`), `src/schemas/state.py` (`GustCaseResult`,
  `FCSArtifacts.gust_cases`, `FCSArtifacts.gust_passed`)
- Test: `tests/test_sitl_gust_scoring.py`

**Interfaces:**
- Consumes: Task 13 (`fly_acceptance_test(trigger=bridge.trigger, gust_facts=...)`, `score_gust_cases`, `gust_limits`).
- Produces:
  - `fly(...)` passes `bridge.trigger` and `GustFlightFacts(model.mean_chord_m, model.v_cruise_ms)`, and copies
    `bridge.stats.truth` and `bridge.stats.wind_starts` into the log before returning.
  - `AttemptResult.gust: tuple[GustCaseScore, ...] = ()`; `score(log, gain_scale, limits: GustLimits)` fills it;
    `passed` also needs every gust case passed.
  - `combine`: an attempt passes only if every plant's steps **and** gust cases pass ("a retune is accepted only if
    every step and gust case passes on every plant"); `_case_severity` also takes each gust case's worst ratio
    (|bank| / roll limit, pitch / its limit, recovery / MAX_SETTLING_S; a stall or error → inf).
  - `next_gain_scale`: a gust case over a limit, stalled or crashed counts like an overshoot or crash (gains down); one
    failing on recovery alone counts like a settling-only failure (gains up); the existing reversal and MAX_GAIN_SCALE
    stops are unchanged.
  - `GustCaseResult(plant: str, case: str, peak_bank_deg: float, peak_pitch_deg: float, min_pitch_deg: float,
    max_alpha_deg: float, stalled: bool, track_recovery_s: float, altitude_recovery_s: float, passed: bool,
    error: Optional[str] = None)`; `FCSArtifacts.gust_cases: tuple[GustCaseResult, ...] = ()` (the shipped attempt,
    every plant × case); `FCSArtifacts.gust_passed: Optional[bool] = None` (None on older records).
  - `sitl_report.json` gains `"gust_cases"` per attempt and `"gust_thresholds"` (the limits and `recovery_s`).

- [ ] **Step 1: Write the failing tests** (synthetic `AttemptResult`s, as the existing `combine` tests)

```python
def test_a_failed_gust_case_fails_an_attempt_whose_steps_pass(): ...
def test_combine_fails_when_any_plant_fails_a_gust_case(): ...
def test_a_gust_limit_failure_steps_the_gains_down(): ...
def test_a_recovery_only_gust_failure_steps_the_gains_up(): ...
def test_a_gust_crash_on_one_plant_is_infinitely_severe(): ...  # Review Focus 4
def test_fcs_artifacts_list_every_plant_and_case(monkeypatch, tmp_path): ...  # 3 plants x 3 cases from a patched fly
def test_old_fcs_records_load_without_gust_fields(): ...  # gust_cases == (), gust_passed is None
```

- [ ] **Step 2: Run** `HOST tests/test_sitl_gust_scoring.py` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `HOST tests/test_sitl_gust_scoring.py tests/test_sitl_validation.py tests/test_schemas.py` — PASS
  (adjust the existing `fly`/`score` monkeypatches in `test_sitl_validation.py` to the new signatures only).
- [ ] **Step 5: Commit** `feat: gust cases on every SITL plant inside the shared gain-retune loop`.

### Task 15: The flight-gust gate, its tail-volume fix and the SITL → critic route

**Files:**
- Modify: `src/agent/critic.py` (`flight_gust_gate`, `_rule_fixes`), `src/agent/nodes.py` (`_gates`, `_adjust`),
  `src/agent/graph.py` (`_after_fcs`, `_after_critic`, the `generate_and_verify_fcs` edge)
- Test: `tests/test_flight_gust_gate.py`

**Interfaces:**
- Consumes: `FCSArtifacts.gust_cases`, `gust_passed` (Task 14); `GateResult.failed_cases` (Task 11).
- Produces:
  - `flight_gust_gate(fcs: Optional[FCSArtifacts]) -> Optional[GateResult]` — None before SITL has flown (or for a
    record without gust results); else `"flight_gust"`, failing when any case failed, detail per failed plant/case
    (`"sluggish vertical_gust: pitch 24° > 20° limit"`), `failed_cases` = the failed case names.
  - `nodes._gates` appends it when `fcs_artifacts` is present.
  - `_rule_fixes`: `vertical_gust` failed → `tail_volume_h` increase ("more pitch stiffness and damping against the
    vertical gust"); `lateral_gust` or `crosswind` failed → `tail_volume_v` increase. The gain retune already ran
    inside SITL (the spec's first fix); this is the second.
  - `_adjust` adds `"converged": False` to its update when it applies changes (a re-entry after SITL).
  - `graph._after_fcs(ctx)` replaces the fixed `generate_and_verify_fcs → compile_report` edge: `"design_critic"` when
    the flight-gust gate fails, the critic is not exhausted and `iteration_count < ctx.max_iterations`; else
    `"compile_report"`. `_after_critic`: converged with `fcs_artifacts` already present → `"compile_report"` (never
    re-fly). `run_sizing` already clears `fcs_artifacts` and `sitl_error` (`nodes.py:199`), so a resized design flies
    again.

- [ ] **Step 1: Write the failing tests**

```python
def test_no_gate_before_sitl(): assert flight_gust_gate(None) is None
def test_a_vertical_gust_failure_raises_the_horizontal_tail_volume(): ...
def test_a_crosswind_failure_raises_the_vertical_tail_volume(): ...
def test_failed_gust_routes_back_to_the_critic(): ...  # _after_fcs(ctx)(state) == "design_critic"
def test_a_passing_or_exhausted_run_goes_to_the_report(): ...
def test_a_converged_design_that_already_flew_is_not_flown_again(): ...  # _after_critic -> "compile_report"
def test_a_knob_at_its_bound_exhausts_the_critic(): ...  # tail_volume_v at 0.10: no change -> critic_exhausted (Review Focus 5)
```

- [ ] **Step 2: Run** `HOST tests/test_flight_gust_gate.py` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `HOST tests/test_flight_gust_gate.py tests/test_agent.py tests/test_agent_e2e.py tests/test_agent_hooks.py` — PASS.
- [ ] **Step 5: Commit** `feat: flight-gust critic gate with the tail-volume fix after the gain retune`.

### Task 16: Report, Streamlit and web-API rows

**Files:**
- Modify: `src/ui/presenters.py` (`structure_rows`, `gust_case_rows`, `fcs_rows`), `src/ui/gate_text.py`
  (`GATE_WRITERS` for `flutter` and `flight_gust`), `src/ui/results_panel.py` (`_design_tabs`, `_agent_tabs`),
  `src/agent/report.py` (structure section, SITL section), `src/api/run_detail.py` (`_tables`)
- Test: `tests/test_gust_presenters.py`; extend `tests/test_api_run_detail.py`

**Interfaces:**
- Consumes: `StructureChecks` (Tasks 4/10), `FCSArtifacts.gust_cases` (Task 14), the gates (Tasks 11, 15).
- Produces:
  - `presenters.structure_rows(checks: StructureChecks) -> list[dict[str, str]]` — columns Check / Result / Limit /
    Status: "Wing gust load factor at V_C (U 15.2 m/s, AEP-83 Ed A UL5.3)" against n_limit (Status "sizes the spar"
    when above); each tail "gust panel load vs R35 (governing)"; each surface "Flutter speed (NACA TN 4197, estimate)"
    with Limit "≥ 1.22 V_D = … m/s TAS at … m" and Status "pass" / "fail" / "advisory"; then the notes.
  - `presenters.gust_case_rows(fcs: FCSArtifacts) -> list[dict[str, str]]` — one row per plant × case: peak bank,
    pitch range, in-pulse max alpha (reported), stall, track and altitude recovery against MAX_SETTLING_S, pass.
  - `fcs_rows` adds one "Gust and crosswind cases (AUTO leg)" row when `gust_passed` is not None.
  - Gate sentences: flutter → "A tail surface may flutter below 1.22 × the design dive speed: …" or "Flutter: not
    assessed (no laser-cut kit)."; flight_gust → "The aircraft did not hold the AUTO leg through the gust or
    crosswind: …".
  - Report: section "Gust loads and flutter" after the CAD section (the table plus the flagged estimates: TN 4197
    calibrated on AR 0.5–3 fins, tail GJ from the carbon member only, the K_gt bound, downwash factor 1, no balancing
    load, gust values AEP-83 Ed A); the SITL section adds the gust table.
  - API `_tables` adds `"structure": table(presenters.structure_rows(...)) if view.cad and view.cad.structure_checks
    else None` and `"gust_flight": table(presenters.gust_case_rows(view.fcs)) if view.fcs and view.fcs.gust_cases
    else None`; texts are the presenter strings, verbatim.
  - Streamlit: the structure table under the CAD rows; the gust table under the SITL table (Flight test tab); the
    gate sentences in the Critic tab through `GATE_WRITERS`.

- [ ] **Step 1: Write the failing tests**

```python
def test_structure_rows_cite_the_sources_and_mark_advisory_surfaces(): ...
def test_gust_rows_list_every_plant_and_case(): ...
def test_old_records_render_with_no_new_rows(): ...  # cad without structure_checks, fcs without gust_cases (Review Focus 1)
def test_gate_sentences_for_flutter_and_flight_gust(): ...  # incl. "not assessed" for gated=False
def test_report_has_the_gust_and_flutter_section(tmp_path): ...
def test_api_run_detail_returns_the_new_tables_verbatim(): ...  # in tests/test_api_run_detail.py
```

- [ ] **Step 2: Run** `HOST tests/test_gust_presenters.py tests/test_api_run_detail.py` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `HOST tests/test_gust_presenters.py tests/test_api_run_detail.py tests/test_ui.py tests/test_gate_text.py
  tests/test_report_pdf.py tests/test_streamlit_free.py` — PASS.
- [ ] **Step 5: Commit** `feat: gust, flutter and flight-gust rows in the report, Streamlit and the web API`.

### Task 17: Golden re-baselines with reasons

**Files:**
- Modify: `tests/data/golden/propulsion_matching/**` (via `scripts/regenerate_layout_golden.py`, on the host and again
  in Docker for `vsp_geometry`), `tests/test_fpv_isolation.py` (`FIXED_WING_GOLDEN_DIGEST`), the pinned values the
  notes list, the `tests/golden.py` and `scripts/regenerate_layout_golden.py` docstrings (add this re-baseline to
  their dated list)
- Modify: `docs/superpowers/plans/2026-12-16-gust-flutter-notes.md` ("Re-baseline" section)

- [ ] **Step 1: Run the full host suite** sharded by file (`HOST <7 files at a time>`) and list every failure. Each
  must be in "Expected golden moves"; anything else goes back to its task and is fixed first.
- [ ] **Step 2: Record each moved golden or pin with its reason**, before → after and the load case that governs
  (shape: "g1 wing root tube A → B: V_C gust n > n_limit (Task 6)"; "g1 htail spar C → D: gust panel load > R35
  (Task 7)"; "sizing snapshots gain `service_ceiling_m` (Task 9)"). Figures come from the regenerated snapshots, never
  estimates.
- [ ] **Step 3: Regenerate** with `/Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python scripts/regenerate_layout_golden.py`
  on the host, then `vsp_geometry` in Docker (the same script in the image); update the digest pin and the listed pins.
- [ ] **Step 4: Run** `HOST tests/test_layout_golden.py tests/test_fpv_isolation.py tests/test_fpv_golden.py`, then the
  full host suite — PASS; `DOCKER tests/test_layout_golden.py` — PASS. The FPV goldens must not move (no FPV code
  changed); if they do, it is a bug.
- [ ] **Step 5: Commit** `test: re-baseline goldens for gust load cases and flutter-driven tubes (reasons in notes)`.

### Task 18: Docker acceptance runs

**Files:**
- Create: `tests/test_sitl_gust_docker.py`
- Modify: `docs/superpowers/plans/2026-12-16-gust-flutter-notes.md` ("Acceptance" section)

**Interfaces:**
- Consumes: everything above; `sitl_available()` (skip on the host).

- [ ] **Step 1: Write the Docker test** (skipped when `arduplane` is missing):

```python
@pytest.mark.parametrize("case", ["g1", "g1_vtail"])
def test_gust_cases_fly_on_every_plant(case, tmp_path): ...
    # generate_and_verify_fcs on the saved design: fcs.gust_cases covers nominal/hot/sluggish x vertical_gust/
    # lateral_gust/crosswind, each with finite metrics or an error; sitl_report.json has "gust_cases"; the truth log
    # shows wind during each event, and the telemetry airspeed moved during the vertical gust (the pitot saw it)
```

- [ ] **Step 2: Run** `DOCKER tests/test_sitl_gust_docker.py tests/test_sitl_validation.py tests/test_sitl_rc_loss.py
  tests/test_api_runs_docker.py` — PASS.
- [ ] **Step 3: Full runs** for `g1`, `g1_vtail`, `g2_vtail`, `g3` and the EPP mission (the `src/ui/examples.py`
  missions dumped to JSON) through `python -m src.main --spec FILE` in the image with SITL on, the LLM provider's
  variables passed through by name from the host environment (`-e NAME`, never a value on the command line).
- [ ] **Step 4: Record** per run: run id, status, iterations, MTOW, the structure table (gust n, governing tail loads,
  flutter margins), the SITL gust table per plant, the gates and the critic's moves. Each design passes, or fails a new
  gate with its shortfall reported (spec Acceptance). **If every plant of every design fails the gust cases on
  recovery time alone, STOP and show the user the measured recovery times** before changing anything: the limit is
  the spec's "existing settling time" (3.0 s, SRS 4.4), which the navigation and height loops may not meet.
- [ ] **Step 5: Run** the full Docker suite sharded by file — PASS; record the counts.
- [ ] **Step 6: Commit** `test: Docker acceptance of the gust and crosswind flight cases; results in notes`.

---

## Self-review

1. **Spec coverage.** Gust standard and the Ed A record: Task 1. Pratt/K_g, tails 425/443, V-tail cos Γ / sin Γ:
   Task 2. Flutter Eq. 18, 1.22 V_D, range gating, TAS at the ceiling: Tasks 3, 9–11. Tail GJ from its own build:
   Task 4. Reference margins shown before the gates are locked: Task 5 (STOP). Wing gust case at V_C and V_Cmax with
   q at that speed: Task 6. Tail max(R35, gust increment; balancing load not available, reported) and the tail boom:
   Tasks 4, 7. EPP gust into the foam's existing checks and rod: Tasks 6–8. Critic fixes: structural (lightest passing
   tube, existing refusal) Tasks 6–7; flutter (D-box, stiffer spar, else the shortfall) Tasks 9–11; flight (retune,
   then tail volume) Tasks 14–15. SITL injection in the JSBSim model, distance → time, wind-relative airspeed:
   Task 12. AUTO leg, pass criteria, all three plants, shared retune: Tasks 13–14. FoS < 1.5 warning: Tasks 1, 11.
   One gradient 12.5 c̄: Task 12. Crosswind 10 kt, borrowed and flagged: Tasks 1, 12. Report/UI/API: Task 16. Goldens
   with reasons: Task 17. Docker acceptance: Task 18. The non-goals (continuous turbulence, 2-DOF flutter,
   fuselage/lift-boom/rotor gust loads, ground-handling crosswind, sideslip wing loads, multiple gradients) have no
   task, by design.
2. **Step scan.** Each code step names its file, signature and pinned values; the bodies left to the implementer are
   fixed by the signature and the tests. No "TBD"; the two STOPs (Task 5, conditional Task 18 Step 4) name their
   triggers.
3. **Type consistency.** `WingGustBasis` / `WingGustCase` / `wing_gust_cases` (Task 2) are used in Tasks 4, 6–8;
   `GustTorque` and `SparTorsion.gusts` (Task 6) only there; `PanelGeometry` / `FlutterEstimate` / `estimate_flutter`
   (Task 3) in Tasks 4, 9, 10; `StructureChecks` (Task 4) in Tasks 10, 11, 16; `WindEvent` / `WindCase` (Task 12) in
   Task 13; `GustCaseScore` / `GustLimits` (Task 13) in Task 14; `GustCaseResult` / `gust_cases` / `gust_passed`
   (Task 14) in Tasks 15–16; `GateResult.failed_cases` (Task 11) in Task 15; `tail_panel_load_n` keeps its signature
   (Task 7) and `r35_panel_load_n` holds the old body for Task 4's comparison.
4. **Review Focus.** Five lines, each with its test in the owning task (Tasks 3; 9/10/14/16; 11; 13/14; 15).
5. **Proportion.** Signatures, values and assertions only; no function bodies beyond the hand-worked numbers.

# Gust loads and flutter — results notes

**User decision on the gate semantics (Task 5 STOP):** 2026-12-16, verbatim: gates — "Yes, as designed (Recommended)" (gust loads as extra spar/tail load cases; tail flutter gated inside TN 4197's range; wing flutter advisory); Group 3 designs without a kit — "Mark 'not assessed' (Recommended)".

## Task 5: reference margins (not gated)

Computed on branch `feat/gust-flutter` at `25843c4` (Tasks 1–4 complete) plus `01b7826` (this script, its test and
these notes; no `src/` change), with `scripts/gust_flutter_margins.py`. Command:

    PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables \
      .venv/bin/python scripts/gust_flutter_margins.py

Inputs: `tests.reference_designs.CASES[case]` sized through the kit/mass closure exactly as `tests/golden.py` does
(`size_as_built(..., DEFAULT_ASSUMPTIONS, DEFAULT_FABRICATION, seed_database(tmp))`); the kit layout is the closure's
own (`default_station_layout` on `kit_fuselage_diameter_m(..., anchor_m=built.pod_anchor_m)`); spar
`wing_spar_choice`; tails `tail_spar_tubes` (built-up) or `epp_tail_spars` (EPP); flutter altitude
`CASES[case].service_ceiling_m`. Every figure below is the script's output, pasted verbatim.

How to read the columns:
- **TN 4197**: "gated" = panel AR and t/c inside TN 4197's calibrated range (AR 0.5–3, t/c 0.01–0.1, inclusive;
  NACA four-digit sections at their designated t/c, ledger ruling); "advisory" = outside, estimate only.
- **GJ source**: what is credited at the panel's 50 % station. Wing: the spar tube (+ balsa D-box when fitted — none
  of these designs has one). Tails: the carbon member only; ribs, film and foam credited with nothing (conservative).
  EPP wing: tube only, foam credited with nothing.
- **V_f** and **1.22·V_D** are both true airspeed at the service ceiling; **V_f / req** is the margin (≥ 100 % passes).
- **GJ factor to pass** = (1.22·V_D / V_f)², since Eq. 18 gives V_f ∝ √G_E ∝ √GJ (a test pins this against
  `estimate_flutter`). It is what a critic fix (D-box, stiffer tube) must multiply the 50 %-station GJ by.
- **V_f at G 4 / 5.5 GPa**: the same estimate re-run with the carbon shear modulus at the low end the sources note
  calls defensible (4 GPa) and at Rock West's CLT estimate before the round-down (5.5 GPa). The default is 5 GPa
  (ledger ruling: conservative round-down of a vendor CLT estimate, not a tested value). For tube-only GJ,
  V_f ∝ √G: ±10 % on G is about ±5 % on V_f.
- **Wing spar interaction ratio**: R25, FS·√((σ/σ_allow)² + (τ/τ_allow)²), checked at each member's inboard end as
  `plan_spar` sizes it. "Existing cases" = today's flight (and hover) cases; the gust rows apply the plan's Task 6
  case (elliptic moment of n_gust·W/2, wing torque at the gust's own q with the n_gust lift). > 1 fails.
- **max abs(n) vs n_limit**: the larger of the up-gust n and the down-gust |2 − n| against n_limit = 4.

### Script output

Settings: n_limit 4, ultimate FS 1.5, carbon G 5e+09 Pa, balsa G 1.3e+08 Pa; TN 4197 calibrated range AR 0.5-3, t/c 0.01-0.1 (inside: gated; outside: advisory)
FoS check (AEP-83 UL2.3): no warning

### g1 (pod_boom_tractor, Group 1, wing sd7037, ceiling 500 m)

MTOW 4.061 kg; W/S 12.46 kg/m² (wing 0.3258 m², c̄ 0.1648 m, AR 12.000, a 5.3227 /rad); V_C 18.00, V_D 25.20, V_Cmax 22.68 m/s EAS; μ_g 23.204, K_g 0.7164

| gust case | V (m/s EAS) | U_de (m/s) | n up | n down | max abs(n) vs n_limit 4 |
|---|---|---|---|---|---|
| V_C | 18.00 | 15.2 | 6.227 | -4.227 | +55.7 % |
| V_Cmax | 22.68 | 7.6 | 4.293 | -2.293 | +7.3 % |

| tail surface | gust panel load (N) | R35 panel load (N) | governs |
|---|---|---|---|
| htail | 11.88 | 10.56 | gust |
| vtail | 20.81 | 20.27 | gust |

Wing spar (14x12 mm to y=0.179 m, 12x10 mm to y=0.376 m, 10x8 mm to y=0.573 m, 8x6 mm to y=0.770 m, 6x4 mm to y=0.966 m, 4x0 mm to y=0.989 m; D-box none): R25 interaction ratio (FS 1.5, > 1 fails) — existing cases 0.720; V_C gust 1.107; V_Cmax gust 0.767

| surface | panel AR | t/c | TN 4197 | GJ (N·m²) | GJ source | V_f (m/s TAS) | 1.22·V_D (m/s TAS) | V_f / req | GJ factor to pass | V_f at G 4 / 5.5 GPa |
|---|---|---|---|---|---|---|---|---|---|---|
| wing | 5.706 | 0.0921 | advisory | 2.898 | 10x8 mm tube | 25.24 | 31.50 | 80.1 % | 1.56 | 22.57 / 26.47 |
| htail | 1.646 | 0.1000 | gated | 0.040 | 3x0 mm tube (ribs/film/foam: none) | 28.57 | 31.50 | 90.7 % | 1.22 | 25.56 / 29.97 |
| vtail | 1.256 | 0.1000 | gated | 0.126 | 4x0 mm tube (ribs/film/foam: none) | 27.91 | 31.50 | 88.6 % | 1.27 | 24.96 / 29.27 |

### g1_vtail (single_boom_vtail_pusher, Group 1, wing sd7037, ceiling 500 m)

MTOW 4.857 kg; W/S 12.47 kg/m² (wing 0.3896 m², c̄ 0.1802 m, AR 12.000, a 5.3227 /rad); V_C 18.00, V_D 25.20, V_Cmax 22.68 m/s EAS; μ_g 21.221, K_g 0.7041

| gust case | V (m/s EAS) | U_de (m/s) | n up | n down | max abs(n) vs n_limit 4 |
|---|---|---|---|---|---|
| V_C | 18.00 | 15.2 | 6.138 | -4.138 | +53.4 % |
| V_Cmax | 22.68 | 7.6 | 4.237 | -2.237 | +5.9 % |

| tail surface | gust panel load (N) | R35 panel load (N) | governs |
|---|---|---|---|
| vtail_pair | 24.67 | 25.49 | r35 |

Wing spar (14x12 mm to y=0.364 m, 12x10 mm to y=0.561 m, 10x8 mm to y=0.758 m, 8x6 mm to y=0.954 m, 6x4 mm to y=1.081 m; D-box none): R25 interaction ratio (FS 1.5, > 1 fails) — existing cases 0.905; V_C gust 1.375; V_Cmax gust 0.953

| surface | panel AR | t/c | TN 4197 | GJ (N·m²) | GJ source | V_f (m/s TAS) | 1.22·V_D (m/s TAS) | V_f / req | GJ factor to pass | V_f at G 4 / 5.5 GPa |
|---|---|---|---|---|---|---|---|---|---|---|
| wing | 5.721 | 0.0921 | advisory | 2.898 | 10x8 mm tube | 21.00 | 31.50 | 66.7 % | 2.25 | 18.78 / 22.02 |
| vtail_pair | 1.750 | 0.1000 | gated | 0.511 | 6x4 mm tube (ribs/film/foam: none) | 38.18 | 31.50 | 121.2 % | 0.68 | 34.15 / 40.04 |

### g2_vtail (single_boom_vtail_pusher, Group 3, wing mh32, ceiling 500 m)

MTOW 27.619 kg; W/S 17.81 kg/m² (wing 1.5510 m², c̄ 0.3595 m, AR 12.000, a 5.3227 /rad); V_C 22.00, V_D 30.80, V_Cmax 27.72 m/s EAS; μ_g 15.194, K_g 0.6524

| gust case | V (m/s EAS) | U_de (m/s) | n up | n down | max abs(n) vs n_limit 4 |
|---|---|---|---|---|---|
| V_C | 22.00 | 15.2 | 5.073 | -3.073 | +26.8 % |
| V_Cmax | 27.72 | 7.6 | 3.566 | -1.566 | -10.9 % |

| tail surface | gust panel load (N) | R35 panel load (N) | governs |
|---|---|---|---|
| vtail_pair | 134.17 | 171.79 | r35 |

Flutter: not assessed (no kit) — structure: model estimate (no kit: Group 3: laser-cut construction covers Group 1–2 designs only); 1 closure pass(es); closure budget (12 closure passes + 1 CAD re-size) x 156 sizings each = 2028 sizings

### g3 (pod_boom_tractor, Group 3, wing naca4415, ceiling 4000 m)

MTOW 296.689 kg; W/S 56.58 kg/m² (wing 5.2437 m², c̄ 0.6610 m, AR 12.000, a 5.3227 /rad); V_C 40.00, V_D 56.00, V_Cmax 50.40 m/s EAS; μ_g 26.254, K_g 0.7322

| gust case | V (m/s EAS) | U_de (m/s) | n up | n down | max abs(n) vs n_limit 4 |
|---|---|---|---|---|---|
| V_C | 40.00 | 15.2 | 3.616 | -1.616 | -9.6 % |
| V_Cmax | 50.40 | 7.6 | 2.648 | -0.648 | -33.8 % |

| tail surface | gust panel load (N) | R35 panel load (N) | governs |
|---|---|---|---|
| htail | 416.89 | 602.89 | r35 |
| vtail | 714.25 | 1157.54 | r35 |

Flutter: not assessed (no kit) — structure: model estimate (no kit: Group 3: laser-cut construction covers Group 1–2 designs only); 1 closure pass(es); closure budget (12 closure passes + 1 CAD re-size) x 156 sizings each = 2028 sizings

### g1_epp_hand (single_boom_vtail_pusher, Group 1, wing sd7037, ceiling 500 m)

MTOW 3.861 kg; W/S 5.12 kg/m² (wing 0.7542 m², c̄ 0.2507 m, AR 12.000, a 5.3227 /rad); V_C 18.00, V_D 25.20, V_Cmax 22.68 m/s EAS; μ_g 6.264, K_g 0.4767

| gust case | V (m/s EAS) | U_de (m/s) | n up | n down | max abs(n) vs n_limit 4 |
|---|---|---|---|---|---|
| V_C | 18.00 | 15.2 | 9.469 | -7.469 | +136.7 % |
| V_Cmax | 22.68 | 7.6 | 6.335 | -4.335 | +58.4 % |

| tail surface | gust panel load (N) | R35 panel load (N) | governs |
|---|---|---|---|
| vtail_pair | 71.72 | 30.45 | gust |

Wing spar (18x16 mm to y=0.828 m, 16x14 mm to y=1.024 m, 14x12 mm to y=1.221 m, 12x10 mm to y=1.417 m, 10x8 mm to y=1.504 m; D-box none): R25 interaction ratio (FS 1.5, > 1 fails) — existing cases 0.607; V_C gust 1.425; V_Cmax gust 0.965

| surface | panel AR | t/c | TN 4197 | GJ (N·m²) | GJ source | V_f (m/s TAS) | 1.22·V_D (m/s TAS) | V_f / req | GJ factor to pass | V_f at G 4 / 5.5 GPa |
|---|---|---|---|---|---|---|---|---|---|---|
| wing | 5.805 | 0.0921 | advisory | 19.360 | 18x16 mm tube (foam: none) | 27.25 | 31.50 | 86.5 % | 1.34 | 24.37 / 28.58 |
| vtail_pair | 1.848 | 0.1000 | gated | 1.374 | 8x6 mm tube (ribs/film/foam: none) | 19.58 | 31.50 | 62.2 % | 2.59 | 17.52 / 20.54 |

### What gating would change (one line per case)

- **g1**: wing gust n at V_C 6.227 (+55.7 % over n_limit) puts the existing spar at interaction 1.107 → heavier
  spar expected (Task 6); both tails' gust panel loads govern over R35 (htail 11.88 vs 10.56 N, vtail 20.81 vs
  20.27 N) → tail spars re-checked at the gust load (Task 7); htail flutter 90.7 % and vtail 88.6 %, gated → stiffer
  tail tubes expected (GJ ×1.22 and ×1.27); wing flutter 80.1 % is advisory (AR 5.706 outside the range), not gated.
- **g1_vtail**: wing spar at 1.375 under the V_C gust (n 6.138) → heavier spar expected; V-tail panel R35 governs
  (24.67 vs 25.49 N), no tail change from the gust; V-tail flutter 121.2 %, gated, passes; wing flutter 66.7 %
  advisory (GJ ×2.25 to reach it).
- **g2_vtail**: Group 3, no kit — flutter not assessed (not gated); gust n at V_C 5.073 exceeds n_limit, and the
  V-tail R35 load governs (134.17 vs 171.79 N); no kit part changes because there is no kit.
- **g3**: Group 3, no kit — flutter not assessed; gust n 3.616 and 2.648 are both below n_limit 4 and R35 governs
  both tails: no change.
- **g1_epp_hand**: wing gust n at V_C 9.469 (+136.7 %) puts the shared EPP spar at 1.425 → heavier spar expected
  (Task 6, the EPP selection shares it); V-tail gust load 71.72 N governs over R35 30.45 N → heavier EPP tail spar
  (Task 7) and foam checks at the gust (Task 8); V-tail flutter 62.2 %, gated → stiffer tail tube expected
  (GJ ×2.59, the largest shortfall); wing flutter 86.5 % advisory.

### Summary

Every gust row is driven by the V_C case (15.2 m/s Ed A gust); V_Cmax (7.6 m/s) stays at or below the existing
spar's capacity in every kit design (0.767, 0.953, 0.965). The three Group 1 designs all fail the new wing gust load
case at V_C (spar interaction 1.107, 1.375, 1.425): Task 6 will make each wing spar heavier. Under the proposed gate
semantics, flutter would fail for three gated tails — g1 htail (90.7 %), g1 vtail (88.6 %) and the EPP V-tail
(62.2 %) — and pass for the g1_vtail V-tail (121.2 %). Every wing is outside TN 4197's range (panel AR about 5.7),
so the wing flutter shortfalls (80.1 %, 66.7 %, 86.5 %) are advisory only. The planned critic fixes must deliver at
the panel's 50 % station: a tail tube with GJ ×1.22 (g1 htail), ×1.27 (g1 vtail) and ×2.59 (EPP V-tail); for the
advisory wings a D-box or stiffer spar giving GJ ×1.56 (g1), ×2.25 (g1_vtail), ×1.34 (EPP). Note that Task 6's
heavier gust spar will itself raise the wing GJ before any flutter fix runs, so these wing factors are upper bounds
on what the flutter fix adds.

Carbon-G sensitivity: no gated verdict changes between G = 4 GPa and 5.5 GPa — the three failing tails still fail at
5.5 GPa (29.97, 29.27, 20.54 m/s against 31.50) and the g1_vtail V-tail still passes at 4 GPa (34.15 m/s). The
tube-only margins move by about −10 % / +5 % across that range (V_f ∝ √G; e.g. g1 wing 25.24 m/s at 5 GPa,
22.57 at 4 GPa, 26.47 at 5.5 GPa), since 4 GPa is 20 % below the 5 GPa default and 5.5 GPa 10 % above it.

Caveats for the review:
- The tails' GJ credits the carbon member alone (TAIL_TORSION_NOTE); a covered, ribbed tail is stiffer, so the tail
  margins are conservative.
- The EPP spar's ratios — "existing cases" (0.607) and the gust ratios (V_C 1.425, V_Cmax 0.965), whose torque
  comes from the same `aero_torque_nm` on the layout's chord — use the built-up kit's torsion source
  (`kit_spar_torsion`); the EPP
  sizing's own torque (`spar_tube._wing_torsion`) uses the same R30 `aero_torque_nm` and the same q formula
  (`flight_q_pa`), but on its inputs' tapered chord rather than the layout's, so the two may differ slightly; this
  script does not call the EPP path itself.
- The tail gust panel loads include no trim balancing load (NO_BALANCING_NOTE).
- FoS check: the ultimate FS 1.5 meets AEP-83 UL2.3's 1.5 — no warning.

## Expected golden moves

(none before Task 6c2 — Tasks 6–17 append here)

### Task 6c2 (2026-12-17, user decision): overwrap joiner lap sized on the DP460 composite row

Reason for every row: overwrap joiner lap sized on the DP460 composite row, 6.89 MPa (1000 psi), not the aluminium
round-down 15 MPa (user decision 2026-12-17). Re-baselined to what the code computes. g2, g2_vtail and g3 (no kit:
model estimate) and g1_epp_hand (lap held at the 2·OD floor, 40 mm) did not move.

| golden / pin | old | new |
|---|---|---|
| `g1/sizing.json`, `g1/layout.json`, `g1/vsp_geometry.json` (Docker) | MTOW 4.06142 kg; wing 0.227728 kg | MTOW 4.06178 kg; wing 0.228044 kg |
| `tests/test_as_built_closure.py::test_g1_settles_on_its_kit` | 4.0614 | 4.0618 |
| `tests/test_ui_requirements.py` G1_VTAIL_REFERENCE_MTOW_KG | 4.857 | 4.868 |
| `tests/test_fpv_isolation.py` FIXED_WING_GOLDEN_DIGEST | 3029312a...cf18 | 5fb74f17...17e3 |

### Task 6e (2026-12-17): sizing snapshots gain `root_thickness_scale`

Reason: `SizingOutput.root_thickness_scale` (default 1.0) is new, and the sizing snapshots compare every key. No
value moved: at scale 1.0 the polar, the EPP depth envelope and every sizing figure are unchanged (the wing drag
delta is exactly 0.0, and `parasite_drag_coefficient` adds it as `+ 0.0`). Left for Task 17, like Task 9's
`service_ceiling_m`.

| test id | moved by | why |
|---|---|---|
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g1-sizing]` | Task 6e | new key `"root_thickness_scale": 1.0`, no value change |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g2-sizing]` | Task 6e | the same |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g3-sizing]` | Task 6e | the same |
| `tests/test_fpv_isolation.py::test_fixed_wing_run_outputs_match_the_goldens` | Task 6e | the same (it compares g1's sizing snapshot) |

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

### Task 6 (2026-12-18): wing gust load cases at V_C and V_Cmax

Reason for every row unless it says otherwise: "V_C gust, bonded insert (Task 6/6b)". The CS-VLA 341 gust cases
(AEP-83 Ed A UL5.3) load the spar, socket, R31 pin and R27/R32 plates. At the default knobs g1 and g1_hand lose
their kits (the critic's levers recover them: g1 at root ×1.06, g1_hand at root ×1.15 and AR 9.07), g1_epp_hand
no longer sizes, g1_vtail builds with root inserts, and every pin a saved g1/g2 fixture or a stand-in overload
(n_limit 6.3, ×1.425) fed moves. Measured on the host over 80 test files that touch the spar, kit, closure, mass
model and goldens (`task6-logs/wider-*.log`: 1921 passed, 140 failed, 43 errors, over the 140 distinct test ids listed). One row is
pre-existing and not Task 6's (`test_mesh_export`). Docker goldens were not run. Left for Task 17.

| test id | moved by | why |
|---|---|---|
| `tests/test_aero_cad.py::test_balancing_hits_static_margin_without_collisions[g2]` | Task 6 | packing results move: kits refused / g2 refusal text under the gust |
| `tests/test_aero_cad.py::test_g2_vtail_pusher_packs_no_kit_and_says_why` | Task 6 | packing results move: kits refused / g2 refusal text under the gust |
| `tests/test_aero_cad.py::test_packed_kit_notes_the_folding_prop_when_the_clearance_needs_one` | Task 6 | packing results move: kits refused / g2 refusal text under the gust |
| `tests/test_as_built_closure.py::test_built_epp_structure_skips_sizing_own_spar_check` | Task 6 | closure pins (MTOW, passes, kit built) move under the gust |
| `tests/test_as_built_closure.py::test_closed_design_books_the_reported_ledger` | Task 6 | closure pins (MTOW, passes, kit built) move under the gust |
| `tests/test_as_built_closure.py::test_closed_design_is_a_fixed_point` | Task 6 | closure pins (MTOW, passes, kit built) move under the gust |
| `tests/test_as_built_closure.py::test_closure_converges_with_kit_mass_booked` | Task 6 | closure pins (MTOW, passes, kit built) move under the gust |
| `tests/test_as_built_closure.py::test_entry_points_agree_on_mtow` | Task 6 | closure pins (MTOW, passes, kit built) move under the gust |
| `tests/test_as_built_closure.py::test_g1_settles_on_its_kit` | Task 6 | closure pins (MTOW, passes, kit built) move under the gust |
| `tests/test_as_built_closure.py::test_kit_model_resize_past_group2_keeps_the_plain_state` | Task 6 | closure pins (MTOW, passes, kit built) move under the gust |
| `tests/test_as_built_closure.py::test_kit_refusal_is_no_kit_not_an_exception` | Task 6 | closure pins (MTOW, passes, kit built) move under the gust |
| `tests/test_as_built_ledger.py::test_every_kit_item_maps_once_and_sums_to_kit_mass[g1_epp_hand]` | Task 6 | the reference kits (g1, g1_hand, g1_epp_hand) are refused under the V_C gust at the default knobs |
| `tests/test_as_built_ledger.py::test_every_kit_item_maps_once_and_sums_to_kit_mass[g1_hand]` | Task 6 | the reference kits (g1, g1_hand, g1_epp_hand) are refused under the V_C gust at the default knobs |
| `tests/test_as_built_ledger.py::test_every_kit_item_maps_once_and_sums_to_kit_mass[g1]` | Task 6 | the reference kits (g1, g1_hand, g1_epp_hand) are refused under the V_C gust at the default knobs |
| `tests/test_as_built_ledger.py::test_gear_and_wiring_are_booked_under_their_keys` | Task 6 | the reference kits (g1, g1_hand, g1_epp_hand) are refused under the V_C gust at the default knobs |
| `tests/test_as_built_ledger.py::test_ledger_rejects_a_bad_gear_or_wiring_mass[-0.1-0.0]` | Task 6 | the reference kits (g1, g1_hand, g1_epp_hand) are refused under the V_C gust at the default knobs |
| `tests/test_as_built_ledger.py::test_ledger_rejects_a_bad_gear_or_wiring_mass[0.0-nan]` | Task 6 | the reference kits (g1, g1_hand, g1_epp_hand) are refused under the V_C gust at the default knobs |
| `tests/test_as_built_ledger.py::test_ledger_rejects_a_bad_gear_or_wiring_mass[inf-0.0]` | Task 6 | the reference kits (g1, g1_hand, g1_epp_hand) are refused under the V_C gust at the default knobs |
| `tests/test_avionics_placement.py::test_epp_example_kit_builds_on_the_gated_pod` | Task 6 | the EPP / g1 kit is refused or moves under the gust |
| `tests/test_avionics_placement.py::test_kit_openings_stay_clear_of_the_gps_mast_and_pitot[g1]` | Task 6 | the EPP / g1 kit is refused or moves under the gust |
| `tests/test_cad_rerun.py::test_a_failed_restore_on_keep_first_keeps_the_backup_and_names_it` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_a_failed_snapshot_keeps_the_first_design_and_cad` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_a_rerun_cad_design_error_keeps_the_first_design_and_cad` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_a_rerun_that_loses_the_kit_keeps_the_first_design_and_cad` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_a_resize_design_error_keeps_the_first_design_and_cad` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_a_resize_past_the_group_2_cap_reports_the_resized_design_without_a_kit` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_a_shell_model_packing_has_no_ledger` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_an_interrupt_restores_the_first_files` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_an_unexpected_error_is_raised_as_is_when_the_restore_fails` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_an_unexpected_rerun_error_restores_the_first_files_and_is_raised` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_cad_uses_the_closure_pod_anchor` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_closed_aero_cad_reruns_once_and_never_twice` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_cycle_resolved_designs_skip_the_rerun` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_execute_writes_the_resized_design_and_ignores_the_first_cads_leftovers` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_size_from_cad_keeps_a_cycle_resolved_label` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_the_agent_cad_node_reruns_and_hands_on_the_resized_design` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_the_agent_node_keeps_the_first_design_when_the_rerun_loses_the_kit` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_the_cad_artifacts_carry_the_ledger_and_pod` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_the_cad_ledger_books_the_final_mass_items` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_the_cad_pod_matches_the_closure_pod` | Task 6 | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cost_references.py::test_g1_worked_example_matches_the_estimate` | Task 6 | g1 worked example's kit (and cost) moves under the gust |
| `tests/test_dbox_ladder.py::test_build_sheet_names_the_dbox_thickness` | Task 6 | the gust-sized spar (inserts) changes the D-box ladder result on the reference kit |
| `tests/test_dbox_ladder.py::test_g1_hand_builds_with_a_ladder_dbox` | Task 6 | the gust-sized spar (inserts) changes the D-box ladder result on the reference kit |
| `tests/test_dbox_ladder.py::test_g1_hand_ladder_kit_nests_and_exports` | Task 6 | the gust-sized spar (inserts) changes the D-box ladder result on the reference kit |
| `tests/test_epp_performance.py::test_epp_sizing_is_within_a_small_multiple_of_built_up_sizing` | Task 6 | EPP example no longer sizes / moves under the gust |
| `tests/test_epp_sizing.py::test_wing_spar_is_the_smallest_stock_tube_passing_strength_and_stiffness` | Task 6 | EPP spar under the gust is a larger root; the test's own 'smaller tube fails' check omits the gust cases |
| `tests/test_epp_sizing.py::test_wing_spar_mass_is_the_shared_selection_as_cut` | Task 6 | EPP spar under the gust is a larger root; the test's own 'smaller tube fails' check omits the gust cases |
| `tests/test_epp_spar_inserts.py::test_epp_at_a_light_overload_keeps_the_lighter_insert_layout` | Task 6 | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top |
| `tests/test_epp_spar_inserts.py::test_epp_at_the_brief_overload_takes_the_16mm_root_with_an_insert` | Task 6 | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top |
| `tests/test_epp_spar_inserts.py::test_epp_at_the_gust_need_refuses_naming_the_sleeve_shortfall` | Task 6 | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top |
| `tests/test_epp_spar_inserts.py::test_epp_refusal_carries_the_multiplier` | Task 6 | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top |
| `tests/test_epp_spar_inserts.py::test_epp_without_overload_is_unchanged` | Task 6 | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top |
| `tests/test_epp_spar_inserts.py::test_sleeve_mass_books_the_continuous_tube_in_one_piece_and_no_step_overlap` | Task 6 | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top |
| `tests/test_epp_spar_inserts.py::test_sleeve_runs_the_next_tube_through_and_credits_it_like_an_insert` | Task 6 | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top |
| `tests/test_epp_spar_inserts.py::test_the_18mm_sleeve_at_the_gust_need_reports_its_foam_shortfall` | Task 6 | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top |
| `tests/test_epp_spar_inserts.py::test_the_sleeve_wins_when_it_is_the_lighter_build` | Task 6 | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top |
| `tests/test_epp_spar_inserts.py::test_the_sleeves_bond_refusal_names_the_sleeve` | Task 6 | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top |
| `tests/test_epp_stiffness.py::test_epp_spar_returns_the_lightest_passing_spar` | Task 6 | EPP lightest spar moves 27 -> 28 mm under the gust |
| `tests/test_explorer_kit_basis.py::test_a_lever_bisects_against_kit_closed_feasibility` | Task 6 | g1_hand no longer closes on its kit at the default knobs under the gust |
| `tests/test_explorer_kit_basis.py::test_a_reference_failing_only_as_built_searches_its_levers_on_the_kit` | Task 6 | g1_hand no longer closes on its kit at the default knobs under the gust |
| `tests/test_explorer_kit_basis.py::test_the_case_closes_on_the_model_estimate_and_fails_as_built` | Task 6 | g1_hand no longer closes on its kit at the default knobs under the gust |
| `tests/test_fabrication_export.py::test_build_sheet_has_a_wing_stiffness_section` | Task 6 | g1 build sheet: no D-box / pin e/d moves under the gust |
| `tests/test_fabrication_export.py::test_build_sheet_refuses_a_dbox_covering_without_a_sheet_thickness` | Task 6 | g1 build sheet: no D-box / pin e/d moves under the gust |
| `tests/test_fabrication_export.py::test_build_sheet_says_no_dbox_without_a_dbox_covering` | Task 6 | g1 build sheet: no D-box / pin e/d moves under the gust |
| `tests/test_fabrication_fittings.py::test_g1_crutch_fits_the_bed_whole` | Task 6 | g1 crutch length moves with the kit pod under the gust |
| `tests/test_fabrication_kit.py::test_boom_end_pusher_notes_the_motor_wiring` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_kit.py::test_dbox_covering_area_and_mass` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_kit.py::test_dbox_strip_spans_the_leading_edge_to_the_web_on_both_panels` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_kit.py::test_every_reference_design_in_group_1_2_gets_a_kit[g1]` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_kit.py::test_folding_prop_note_follows_the_flag_for_a_tractor_too` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_kit.py::test_g1_builds_its_kit_again` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_kit.py::test_g2_vtail_kit_refuses_at_its_root_doubler` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_kit.py::test_joins_describe_every_split` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_kit.py::test_saved_g2_kit_refuses_at_its_root_doubler` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_kit.py::test_tractor_kit_unchanged_after_generalisation` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_kit.py::test_vtail_kit_parts_and_tubes_do_not_intersect[g1]` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_kit.py::test_vtail_root_block_in_the_tail_cone_clears_every_part[g1-0.3-True]` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_kit.py::test_vtail_root_block_in_the_tail_cone_clears_every_part[g1-0.35-False]` | Task 6 | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change |
| `tests/test_fabrication_parts.py::test_a_real_wing_rib_steps_at_the_dbox_web` | Task 6 | g1's saved kit has no D-box once the gust adds inserts (the D-box-rib tests assume one) |
| `tests/test_fabrication_parts.py::test_dbox_ribs_are_smaller_than_the_plain_ones` | Task 6 | g1's saved kit has no D-box once the gust adds inserts (the D-box-rib tests assume one) |
| `tests/test_fabrication_parts.py::test_every_dbox_wing_rib_keeps_its_spar_web` | Task 6 | g1's saved kit has no D-box once the gust adds inserts (the D-box-rib tests assume one) |
| `tests/test_fabrication_pod.py::test_kit_pod_widens_until_the_overwrap_fits_between_the_plates` | Task 6 | kit pod moves under the gust |
| `tests/test_fabrication_structure.py::test_g1_g2_still_build_kits_with_positive_margin[g1]` | Task 6 | overwrap layers 4 -> 6 (socket sees the gust moment); R27/R32 plate loads now take the gust n (by design); pin e/d text 1.50 -> 1.49 |
| `tests/test_fabrication_structure.py::test_g2_packs_no_kit_and_says_why` | Task 6 | overwrap layers 4 -> 6 (socket sees the gust moment); R27/R32 plate loads now take the gust n (by design); pin e/d text 1.50 -> 1.49 |
| `tests/test_fabrication_structure.py::test_kit_has_an_overwrap_and_its_mass_counts` | Task 6 | overwrap layers 4 -> 6 (socket sees the gust moment); R27/R32 plate loads now take the gust n (by design); pin e/d text 1.50 -> 1.49 |
| `tests/test_fabrication_structure.py::test_plate_loads_are_the_wing_shear_and_the_limit_lift` | Task 6 | overwrap layers 4 -> 6 (socket sees the gust moment); R27/R32 plate loads now take the gust n (by design); pin e/d text 1.50 -> 1.49 |
| `tests/test_foam_checks.py::test_epp_kits_run_the_foam_checks` | Task 6 | EPP fixture moves/refused under the gust |
| `tests/test_foam_parts.py::test_foam_never_interferes_with_the_kit[pusher]` | Task 6 | EPP kit fixture refused: the gust-sized 40 mm root has no socket |
| `tests/test_foam_parts.py::test_kit_mass_agrees_with_sizing_within_tolerance[pusher]` | Task 6 | EPP kit fixture refused: the gust-sized 40 mm root has no socket |
| `tests/test_fpv_isolation.py::test_fixed_wing_run_outputs_match_the_goldens` | Task 6 | g1 sizing snapshot moves (kit refused at the defaults under the gust) |
| `tests/test_kit_quantities.py::test_epp_foam_is_grouped_by_kind` | Task 6 | kit mass/lines move (gust inserts, no D-box) or the EPP kit is refused |
| `tests/test_kit_quantities.py::test_g1_kit_lines_with_the_default_price_list` | Task 6 | kit mass/lines move (gust inserts, no D-box) or the EPP kit is refused |
| `tests/test_kit_spar_inserts.py::test_a_kit_without_inserts_is_unchanged` | Task 6 | 6b/6d tests built on n_limit 6.3 stand-ins; the real gust cases now stack on top (or 'no inserts' premise for g1 gone) |
| `tests/test_kit_spar_inserts.py::test_every_kit_path_agrees_with_the_sizing_spar_mass[epp_over]` | Task 6 | 6b/6d tests built on n_limit 6.3 stand-ins; the real gust cases now stack on top (or 'no inserts' premise for g1 gone) |
| `tests/test_kit_spar_inserts.py::test_every_kit_path_agrees_with_the_sizing_spar_mass[epp_sleeve]` | Task 6 | 6b/6d tests built on n_limit 6.3 stand-ins; the real gust cases now stack on top (or 'no inserts' premise for g1 gone) |
| `tests/test_kit_spar_inserts.py::test_inserts_do_not_count_as_clashes[epp_over]` | Task 6 | 6b/6d tests built on n_limit 6.3 stand-ins; the real gust cases now stack on top (or 'no inserts' premise for g1 gone) |
| `tests/test_kit_spar_inserts.py::test_inserts_do_not_count_as_clashes[epp_sleeve]` | Task 6 | 6b/6d tests built on n_limit 6.3 stand-ins; the real gust cases now stack on top (or 'no inserts' premise for g1 gone) |
| `tests/test_kit_structure.py::test_pod_areal_density_matches_the_kit_pods` | Task 6 | kit structure mass moves under the gust |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g1_kit-kit]` | Task 6 | g1 layout/kit/sizing move with the gust (g1 kit refused at the defaults; g1_kit gains inserts); g2/g3 sizing key-only (Task 6e) |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g1-kit]` | Task 6 | g1 layout/kit/sizing move with the gust (g1 kit refused at the defaults; g1_kit gains inserts); g2/g3 sizing key-only (Task 6e) |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g1-layout]` | Task 6 | g1 layout/kit/sizing move with the gust (g1 kit refused at the defaults; g1_kit gains inserts); g2/g3 sizing key-only (Task 6e) |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g1-sizing]` | Task 6 | g1 layout/kit/sizing move with the gust (g1 kit refused at the defaults; g1_kit gains inserts); g2/g3 sizing key-only (Task 6e) |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g2-sizing]` | Task 6 | g1 layout/kit/sizing move with the gust (g1 kit refused at the defaults; g1_kit gains inserts); g2/g3 sizing key-only (Task 6e) |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g3-sizing]` | Task 6 | g1 layout/kit/sizing move with the gust (g1 kit refused at the defaults; g1_kit gains inserts); g2/g3 sizing key-only (Task 6e) |
| `tests/test_lightest_stock.py::test_custom_stock_where_od_order_is_not_mass_order_builds_the_lighter_root` | Task 6 | reference wing roots move: g1_vtail 14x12 -> 16x14 (+insert), g1_hand 20x16 -> 28x24; custom-stock case refused |
| `tests/test_lightest_stock.py::test_the_references_keep_their_wing_root[g1_hand]` | Task 6 | reference wing roots move: g1_vtail 14x12 -> 16x14 (+insert), g1_hand 20x16 -> 28x24; custom-stock case refused |
| `tests/test_lightest_stock.py::test_the_references_keep_their_wing_root[g1_vtail]` | Task 6 | reference wing roots move: g1_vtail 14x12 -> 16x14 (+insert), g1_hand 20x16 -> 28x24; custom-stock case refused |
| `tests/test_matched_at_own_mass.py::test_a_lighter_tail_sizes_a_lighter_light_pusher` | Task 6 | the light pusher's MTOW moves with the gust-sized spar |
| `tests/test_mesh_export.py::test_design_warnings_flag_a_missing_viewer_model` | Task 6 | PRE-EXISTING (not Task 6): the test's SimpleNamespace sizing lacks overwrap_pod_growth, which design_warnings reads since 6f2 |
| `tests/test_min_pod_width.py::test_sizing_model_stand_in_the_width_lets_the_epp_spar_carry_x1425_at_the_root_cap` | Task 6 | 6f2 stand-in (x1.425 through n_limit) plus the real gust: no longer builds at the probe width |
| `tests/test_overwrap_gap.py::test_the_kit_gate_reports_the_cause_of_its_refusal` | Task 6 | the kit gate now refuses on a socket capacity cause under the gust |
| `tests/test_overwrap_pod_growth.py::test_a_pod_the_overwrap_does_not_drive_has_none_of_its_growth` | Task 6 | g1_hand loses its default kit under the gust (overwrap 163 vs 120 mm); growth pins move |
| `tests/test_overwrap_pod_growth.py::test_no_growth_record_when_the_overwrap_does_not_drive_the_pod` | Task 6 | g1_hand loses its default kit under the gust (overwrap 163 vs 120 mm); growth pins move |
| `tests/test_overwrap_pod_growth.py::test_the_growth_is_costed_in_pod_mass_and_cd0` | Task 6 | g1_hand loses its default kit under the gust (overwrap 163 vs 120 mm); growth pins move |
| `tests/test_overwrap_pod_growth.py::test_the_live_g1_hand_closes_with_its_overwrap_growth` | Task 6 | g1_hand loses its default kit under the gust (overwrap 163 vs 120 mm); growth pins move |
| `tests/test_overwrap_pod_growth.py::test_the_overwrap_drives_g1_hands_default_pod` | Task 6 | g1_hand loses its default kit under the gust (overwrap 163 vs 120 mm); growth pins move |
| `tests/test_pin_holes.py::test_a_pin_passes_at_its_chosen_station` | Task 6 | the kit fixture (g1 / EPP) is refused under the V_C gust |
| `tests/test_pin_holes.py::test_g1_pin_passes_at_its_chosen_station` | Task 6 | the kit fixture (g1 / EPP) is refused under the V_C gust |
| `tests/test_pod_search_mt11.py::test_mt11_epp_pod_builds_just_under_the_cap` | Task 6 | the kit pod search results move with the gust-sized spar |
| `tests/test_pod_search_mt11.py::test_reported_payload_rail_grows_with_the_pod_until_the_kit_builds` | Task 6 | the kit pod search results move with the gust-sized spar |
| `tests/test_reference_agreement.py::test_a_settled_reference_is_sized_on_its_own_kit[g1_epp_hand]` | Task 6 | the references no longer settle on their own kit at the default knobs (g1, g1_hand, g1_epp_hand) or move (g1_vtail) |
| `tests/test_reference_agreement.py::test_a_settled_reference_is_sized_on_its_own_kit[g1_hand]` | Task 6 | the references no longer settle on their own kit at the default knobs (g1, g1_hand, g1_epp_hand) or move (g1_vtail) |
| `tests/test_reference_agreement.py::test_a_settled_reference_is_sized_on_its_own_kit[g1_vtail]` | Task 6 | the references no longer settle on their own kit at the default knobs (g1, g1_hand, g1_epp_hand) or move (g1_vtail) |
| `tests/test_reference_agreement.py::test_a_settled_reference_is_sized_on_its_own_kit[g1]` | Task 6 | the references no longer settle on their own kit at the default knobs (g1, g1_hand, g1_epp_hand) or move (g1_vtail) |
| `tests/test_root_blend_geometry.py::test_g1_joint_depth_admits_a_16mm_tube_at_1_06` | Task 6 | g1 root choice at x1.06 moves with the gust cases |
| `tests/test_root_blend_geometry.py::test_the_root_choice_checks_the_stiffness_on_the_blended_section` | Task 6 | g1 root choice at x1.06 moves with the gust cases |
| `tests/test_root_blend.py::test_a_thicker_epp_root_extends_the_foam_reach_of_the_18mm_sleeve` | Task 6 | EPP sleeve-reach / g1 CD0 pins move with the gust-sized design |
| `tests/test_root_blend.py::test_the_epp_foam_reach_of_the_18mm_sleeve_at_the_reference_scales` | Task 6 | EPP sleeve-reach / g1 CD0 pins move with the gust-sized design |
| `tests/test_root_blend.py::test_the_root_drag_enters_cd0_times_the_finish_and_misc_factors` | Task 6 | EPP sleeve-reach / g1 CD0 pins move with the gust-sized design |
| `tests/test_root_choice.py::test_a_lenient_ask_caches_its_strict_choice` | Task 6 | the test's constructed g1 stock/layout no longer carries the V_C gust (13 mm tube needs x1.13) |
| `tests/test_root_choice.py::test_a_root_whose_root_doubler_refuses_gives_way_to_the_next` | Task 6 | the test's constructed g1 stock/layout no longer carries the V_C gust (13 mm tube needs x1.13) |
| `tests/test_root_choice.py::test_a_root_whose_wing_box_plates_refuse_gives_way_to_the_next` | Task 6 | the test's constructed g1 stock/layout no longer carries the V_C gust (13 mm tube needs x1.13) |
| `tests/test_root_choice.py::test_the_wing_spar_choice_is_memoised` | Task 6 | the test's constructed g1 stock/layout no longer carries the V_C gust (13 mm tube needs x1.13) |
| `tests/test_root_choice.py::test_when_every_root_refuses_the_refusal_names_each` | Task 6 | the test's constructed g1 stock/layout no longer carries the V_C gust (13 mm tube needs x1.13) |
| `tests/test_spar_insert_plan.py::test_a_design_that_passes_gets_no_inserts` | Task 6 | premise 'g1 passes plain' no longer true: the V_C gust needs inserts on g1's saved layout |
| `tests/test_spar_insert_plan.py::test_lightest_root_uses_inserts_only_when_no_plain_root_passes` | Task 6 | premise 'g1 passes plain' no longer true: the V_C gust needs inserts on g1's saved layout |
| `tests/test_ui_requirements.py::test_vtail_example_from_the_picker_sizes_to_its_reference_mtow` | Task 6 | G1_VTAIL_REFERENCE_MTOW_KG 4.868 -> 5.129 under the gust |
| `tests/test_wing_capacity_gate.py::test_the_kit_pod_search_forecasts_g1_hands_growth_unchanged_by_a_root_step` | Task 6 | 6g pins on g1_hand's forecast and the EPP plain refusal move with the real gust |
| `tests/test_wing_capacity_gate.py::test_the_plain_epp_refusal_at_a_blended_root_names_the_station_that_binds` | Task 6 | 6g pins on g1_hand's forecast and the EPP plain refusal move with the real gust |
| `tests/test_wiring.py::test_build_sheet_electrical_section_with_kit` | Task 6 | the EPP kit fixture is refused under the V_C gust (overwrap gap) |


## Task 6: margins with the gust cases and inserts

Run 2026-12-18 on feat/gust-flutter after Task 6 (c34b0b5), host, `scripts/gust_flutter_margins.py` at the default
knobs (each design closed by `size_as_built` with no overrides). The wing gust cases are CS-VLA 341 at V_C and V_Cmax
with the AEP-83 Ed A UL5.3 gust velocities (15.2 / 7.6 m/s). At the default knobs g1 builds no kit (the closure keeps
the model estimate) and g1_epp_hand does not size; both are wing-capacity failures the critic's levers (Task 6g) act
on. Their lever paths, walked with the critic's own decision code (`.superpowers/.../task6-logs/lever_walk.py`, a
copy of Task 6g's probe on DEFAULT_FABRICATION), follow the tables.

Settings: n_limit 4, ultimate FS 1.5, carbon G 5e+09 Pa, balsa G 1.3e+08 Pa; TN 4197 calibrated range AR 0.5-3, t/c 0.01-0.1 (inside: gated; outside: advisory)
FoS check (AEP-83 UL2.3): no warning

### g1 (pod_boom_tractor, Group 1, wing sd7037, ceiling 500 m)

MTOW 4.278 kg; W/S 12.46 kg/m² (wing 0.3432 m², c̄ 0.1691 m, AR 12.000, a 5.3227 /rad); V_C 18.00, V_D 25.20, V_Cmax 22.68 m/s EAS; μ_g 22.609, K_g 0.7129

| gust case | V (m/s EAS) | U_de (m/s) | n up | n down | max abs(n) vs n_limit 4 |
|---|---|---|---|---|---|
| V_C | 18.00 | 15.2 | 6.202 | -4.202 | +55.0 % |
| V_Cmax | 22.68 | 7.6 | 4.277 | -2.277 | +6.9 % |

| tail surface | gust panel load (N) | R35 panel load (N) | governs |
|---|---|---|---|
| htail | 12.57 | 11.21 | gust |
| vtail | 22.11 | 21.53 | gust |

Flutter: not assessed (no kit) — structure: model estimate (no kit: no stock tube can sleeve the 12 mm spar tube as a fuselage socket and carry the 56 N·m centreline moment (the 12 mm root carries bonded inserts) (the 12x10 mm root; the other roots tried were refused too: 14x12 mm: no stock tube can sleeve the 14 mm spar tube as a fuselage socket and carry the 56 N·m centreline moment (the 14 mm root carries bonded inserts))); 1 closure pass(es); closure budget (12 closure passes + 1 CAD re-size) x 156 sizings each = 2028 sizings

### g1_vtail (single_boom_vtail_pusher, Group 1, wing sd7037, ceiling 500 m)

MTOW 5.129 kg; W/S 12.47 kg/m² (wing 0.4114 m², c̄ 0.1852 m, AR 12.000, a 5.3227 /rad); V_C 18.00, V_D 25.20, V_Cmax 22.68 m/s EAS; μ_g 20.652, K_g 0.7003

| gust case | V (m/s EAS) | U_de (m/s) | n up | n down | max abs(n) vs n_limit 4 |
|---|---|---|---|---|---|
| V_C | 18.00 | 15.2 | 6.109 | -4.109 | +52.7 % |
| V_Cmax | 22.68 | 7.6 | 4.219 | -2.219 | +5.5 % |

| tail surface | gust panel load (N) | R35 panel load (N) | governs |
|---|---|---|---|
| vtail_pair | 26.29 | 27.16 | r35 |

Wing spar (16x14 mm to y=0.227 m, 14x12 mm to y=0.424 m, 12x10 mm to y=0.621 m, 10x8 mm to y=0.817 m, 8x6 mm to y=1.014 m, 6x4 mm to y=1.111 m; D-box none): R25 interaction ratio (FS 1.5, > 1 fails) — existing cases 0.733; V_C gust 1.108; V_Cmax gust 0.769

| surface | panel AR | t/c | TN 4197 | GJ (N·m²) | GJ source | V_f (m/s TAS) | 1.22·V_D (m/s TAS) | V_f / req | GJ factor to pass | V_f at G 4 / 5.5 GPa |
|---|---|---|---|---|---|---|---|---|---|---|
| wing | 5.723 | 0.0921 | advisory | 5.270 | 12x10 mm tube | 26.80 | 31.50 | 85.1 % | 1.38 | 23.97 / 28.11 |
| vtail_pair | 1.752 | 0.1000 | gated | 0.511 | 6x4 mm tube (ribs/film/foam: none) | 35.73 | 31.50 | 113.4 % | 0.78 | 31.96 / 37.48 |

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

### g1_epp_hand (not sized)

Not sized at the default knobs: Neither powertrain closes the mission: electric: EPP foam wing does not close: at 3.2 kg no stock spar works (spar insertion 55 mm (fuselage skin to centreline) is shorter than the 60 mm needed for the 20 mm spar tube; with bonded inserts: no stock tube can sleeve the 22 mm spar tube as a fuselage socket and carry the 90 N·m centreline moment); series hybrid: EPP foam wing does not close: at 4.3 kg no stock spar works (spar insertion 56 mm (fuselage skin to centreline) is shorter than the 60 mm needed for the 20 mm spar tube; with bonded inserts: no stock tube fits the wing at y = 0.056 m (the 25 mm tube needs ×0.85 its bending capacity))


### Lever paths under the real gust cases (Task 6g critic, capacity gate only)

| design | default knobs | lever path | end | MTOW before Task 6 → at the end |
|---|---|---|---|---|
| g1 | kit refused: on the 127.5 mm analytic pod the 12 mm insert root needs 61.2 mm of bond, 55.2 mm available; the pod search's widest pod (203.7 mm) refuses on the socket of the 12 / 14 mm insert roots (56 N·m) | root ×1.03 (kept, still refused), ×1.06 (kept: kit builds) | converged at root ×1.06: plain 16x14 root (no insert), 14x12 / 12x10 / 10x8 / 8x6 / 6x4 / 4 mm rod; socket 18x16; centre moment 52.5 N·m; pin 3 mm at 64 N; spar 119.0 g; kit pod 164.7 mm; governing case V_C at every member but the tip rod | 4.06178 → 4.0864 kg (+0.6 %) |
| g1_vtail | kit builds on a 173.9 mm pod | none | converged at the defaults: 16x14 root with a 14x12 insert (y 0–0.167 m, credited to 0.119 m), 14x12 with a 12x10 insert (y 0.185–0.276 m), 12x10 / 10x8 / 8x6 / 6x4; socket 20x16; centre moment 72.4 N·m; pin 3 mm at 81 N; spar 192.2 g; governing case V_C | 4.86780 → 5.1286 kg (+5.4 %) |
| g1_hand | kit refused: the overwrap (163 mm) does not fit the plates (120 mm) on the 221.9 mm pod | root ×1.03 … ×1.15 (each kept: an overwrap_gap refusal carries no measure, so `step_helped` keeps it; the refusal did not change), AR 12 → 10.43 → 9.07 | converged at root ×1.15, AR 9.07: 24x20 root (no insert), 20x18 / 18x16 / 16x14; socket 28x24; centre moment 168.6 N·m; spar 681.9 g; kit pod 215.4 mm with 41.1 mm overwrap growth (+88 g); V_C n 8.00 | 7.001 (kit-closed) → 5.9832 kg (AR 9.07) |
| g1_epp_hand | does not size (electric: at 3.2 kg the 20 mm root's insertion 55 < 60 mm, the insert fallback's 22 mm socket cannot carry 90 N·m; hybrid: 25 mm tube ×0.85) | root ×1.03, ×1.06, ×1.09 (kept), ×1.12 (undone: did not reduce), AR 12 → 10.43, EPP pod width 145.0 → 191.3 mm | **stopped**: the levers ended at 15.5 kg against the 9.07 kg hand-launch limit after root ×1.09, pod 196 mm, AR 10.43 (the wider pod moved the joint out, and the root tube, socket and MTOW grew: 7.8 kg at the 145 mm width) | 3.86136 → not sized |

EPP minimum pod width, re-derived on the real gust cases (ledger, 6f2 M-7): no g1_epp_hand design closes under the
gusts, so the trigger cannot be read on a closed design. On the walk it fires at pass 5 (root ×1.09 after the ×1.12
undo, AR 10.43; cause insertion: 55 mm of 84 mm for the 28 mm tube), and each width step raised the sized MTOW
(3.5 → 7.8 → 15.5 kg) instead of relieving the root.

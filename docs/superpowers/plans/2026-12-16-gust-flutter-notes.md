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

Moved by Task 6 unless a row says otherwise. The CS-VLA 341 gust cases (AEP-83 Ed A UL5.3) load the spar, socket, R31
pin and R27/R32 plates. At the default knobs g1 and g1_hand lose their kits (the critic's levers recover them),
g1_epp_hand no longer sizes (fix round 1: it builds at a gust rating, decision A), g1_vtail builds with root
inserts, and every pin a saved g1/g2 fixture or a stand-in overload (n_limit 6.3, ×1.425) fed moves. Measured on the
host over 80 test files that touch the spar, kit, closure, mass model and goldens (`task6-logs/wider-*.log`: 1921
passed, 140 failed, 43 errors at setup). Each row gives that test's own cause, from its first error; the fixture or
pin it names is what Task 17 re-pins, with "V_C gust, bonded insert (Task 6/6b)" as the reason. Docker goldens were
not run.

| test id | outcome | why (per test) |
|---|---|---|
| `tests/test_aero_cad.py::test_balancing_hits_static_margin_without_collisions[g2]` | failed | packing results move: kits refused / g2 refusal text under the gust; first error: `AssertionError: assert 'No laser kit...C-18 2.9050))' == 'No laser kit...C-18 2.9050))'` |
| `tests/test_aero_cad.py::test_g2_vtail_pusher_packs_no_kit_and_says_why` | failed | packing results move: kits refused / g2 refusal text under the gust; first error: `AssertionError: assert (None is None and 'No laser kit...ded inserts))' == 'No laser kit...C-18 2.9050))'` |
| `tests/test_aero_cad.py::test_packed_kit_notes_the_folding_prop_when_the_clearance_needs_one` | failed | packing results move: kits refused / g2 refusal text under the gust; first error: `AssertionError: assert ('Motor wirin...lly landing)') == ('Motor wirin...lly landing)')` |
| `tests/test_as_built_closure.py::test_built_epp_structure_skips_sizing_own_spar_check` | failed | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_as_built_closure.py::test_closed_design_books_the_reported_ledger` | failed | closure pins (MTOW, passes, kit built) move under the gust; first error: `assert False` |
| `tests/test_as_built_closure.py::test_closed_design_is_a_fixed_point` | failed | pinned value moves under the V_C gust: 5.128591496680678 → 5.005509936967239 |
| `tests/test_as_built_closure.py::test_closure_converges_with_kit_mass_booked` | failed | closure pins (MTOW, passes, kit built) move under the gust; first error: `AssertionError: assert ('kit (cycle-r...el breakdown)' == 'kit'` |
| `tests/test_as_built_closure.py::test_entry_points_agree_on_mtow` | failed | closure pins (MTOW, passes, kit built) move under the gust; first error: `AssertionError: assert 'model estimate' == 'kit'` |
| `tests/test_as_built_closure.py::test_g1_settles_on_its_kit` | failed | closure pins (MTOW, passes, kit built) move under the gust; first error: `AssertionError: assert (None is not None)` |
| `tests/test_as_built_closure.py::test_kit_model_resize_past_group2_keeps_the_plain_state` | failed | g1_epp_hand no longer sizes under the V_C gust: the 22 mm insert root's socket cannot carry 90 N·m |
| `tests/test_as_built_closure.py::test_kit_refusal_is_no_kit_not_an_exception` | failed | closure pins (MTOW, passes, kit built) move under the gust; first error: `AssertionError: assert False` |
| `tests/test_as_built_ledger.py::test_every_kit_item_maps_once_and_sums_to_kit_mass[g1_epp_hand]` | failed | the kit is refused under the V_C gust: the centreline overwrap (83 mm) does not fit the plates (46 mm) |
| `tests/test_as_built_ledger.py::test_every_kit_item_maps_once_and_sums_to_kit_mass[g1_hand]` | failed | the kit is refused under the V_C gust: the centreline overwrap (163 mm) does not fit the plates (120 mm) |
| `tests/test_as_built_ledger.py::test_every_kit_item_maps_once_and_sums_to_kit_mass[g1]` | failed | saved g1's kit is refused under the V_C gust: no socket sleeves its 12/14 mm insert roots at 56 N·m |
| `tests/test_as_built_ledger.py::test_gear_and_wiring_are_booked_under_their_keys` | failed | saved g1's kit is refused under the V_C gust: no socket sleeves its 12/14 mm insert roots at 56 N·m |
| `tests/test_as_built_ledger.py::test_ledger_rejects_a_bad_gear_or_wiring_mass[-0.1-0.0]` | failed | saved g1's kit is refused under the V_C gust: no socket sleeves its 12/14 mm insert roots at 56 N·m |
| `tests/test_as_built_ledger.py::test_ledger_rejects_a_bad_gear_or_wiring_mass[0.0-nan]` | failed | saved g1's kit is refused under the V_C gust: no socket sleeves its 12/14 mm insert roots at 56 N·m |
| `tests/test_as_built_ledger.py::test_ledger_rejects_a_bad_gear_or_wiring_mass[inf-0.0]` | failed | saved g1's kit is refused under the V_C gust: no socket sleeves its 12/14 mm insert roots at 56 N·m |
| `tests/test_avionics_placement.py::test_epp_example_kit_builds_on_the_gated_pod` | failed | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_avionics_placement.py::test_kit_openings_stay_clear_of_the_gps_mast_and_pitot[g1]` | failed | saved g1's kit is refused under the V_C gust: no socket sleeves its 12/14 mm insert roots at 56 N·m |
| `tests/test_cad_rerun.py::test_a_failed_restore_on_keep_first_keeps_the_backup_and_names_it` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `AssertionError: assert (False)` |
| `tests/test_cad_rerun.py::test_a_failed_snapshot_keeps_the_first_design_and_cad` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `AssertionError: assert ('CAD re-run s...greement gate' == 're-run faile...ft on device)'` |
| `tests/test_cad_rerun.py::test_a_rerun_cad_design_error_keeps_the_first_design_and_cad` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `AssertionError: assert ('CAD re-run s...greement gate' == 're-run faile...tation packs)'` |
| `tests/test_cad_rerun.py::test_a_rerun_that_loses_the_kit_keeps_the_first_design_and_cad` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `assert (1 == 2)` |
| `tests/test_cad_rerun.py::test_a_resize_design_error_keeps_the_first_design_and_cad` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `AssertionError: assert ('CAD re-run s...greement gate' == 're-run faile...(mass spiral)'` |
| `tests/test_cad_rerun.py::test_a_resize_past_the_group_2_cap_reports_the_resized_design_without_a_kit` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_a_shell_model_packing_has_no_ledger` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `assert None is not None` |
| `tests/test_cad_rerun.py::test_an_interrupt_restores_the_first_files` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `Failed: DID NOT RAISE KeyboardInterrupt` |
| `tests/test_cad_rerun.py::test_an_unexpected_error_is_raised_as_is_when_the_restore_fails` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `Failed: DID NOT RAISE RuntimeError` |
| `tests/test_cad_rerun.py::test_an_unexpected_rerun_error_restores_the_first_files_and_is_raised` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `Failed: DID NOT RAISE RuntimeError` |
| `tests/test_cad_rerun.py::test_cad_uses_the_closure_pod_anchor` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `AttributeError: 'NoneType' object has no attribute 'pod_diameter_m'` |
| `tests/test_cad_rerun.py::test_closed_aero_cad_reruns_once_and_never_twice` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `AssertionError: assert [] == [({'wing': 0....81196779968))]` |
| `tests/test_cad_rerun.py::test_cycle_resolved_designs_skip_the_rerun` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `AssertionError: assert None is not None` |
| `tests/test_cad_rerun.py::test_execute_writes_the_resized_design_and_ignores_the_first_cads_leftovers` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod |
| `tests/test_cad_rerun.py::test_size_from_cad_keeps_a_cycle_resolved_label` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `assert None is not None` |
| `tests/test_cad_rerun.py::test_the_agent_cad_node_reruns_and_hands_on_the_resized_design` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `KeyError: 'sizing_results'` |
| `tests/test_cad_rerun.py::test_the_agent_node_keeps_the_first_design_when_the_rerun_loses_the_kit` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `KeyError: 'sizing_results'` |
| `tests/test_cad_rerun.py::test_the_cad_artifacts_carry_the_ledger_and_pod` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `TypeError: 'NoneType' object is not iterable` |
| `tests/test_cad_rerun.py::test_the_cad_ledger_books_the_final_mass_items` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `AssertionError: assert (None is not None)` |
| `tests/test_cad_rerun.py::test_the_cad_pod_matches_the_closure_pod` | failed | saved/closed g1 builds no kit at the default knobs under the V_C gust (closure keeps the model estimate), so the CAD re-run has no kit ledger / pod; first error: `AssertionError: assert None is not None` |
| `tests/test_cost_references.py::test_g1_worked_example_matches_the_estimate` | failed | g1 worked example's kit (and cost) moves under the gust; first error: `assert 23 == 25` |
| `tests/test_dbox_ladder.py::test_build_sheet_names_the_dbox_thickness` | failed | the kit is refused under the V_C gust: the centreline overwrap (163 mm) does not fit the plates (120 mm) |
| `tests/test_dbox_ladder.py::test_g1_hand_builds_with_a_ladder_dbox` | failed | the kit is refused under the V_C gust: the centreline overwrap (163 mm) does not fit the plates (120 mm) |
| `tests/test_dbox_ladder.py::test_g1_hand_ladder_kit_nests_and_exports` | failed | the kit is refused under the V_C gust: the centreline overwrap (163 mm) does not fit the plates (120 mm) |
| `tests/test_epp_performance.py::test_epp_sizing_is_within_a_small_multiple_of_built_up_sizing` | failed | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_epp_sizing.py::test_wing_spar_is_the_smallest_stock_tube_passing_strength_and_stiffness` | failed | EPP spar under the gust is a larger root; the test's own 'smaller tube fails' check omits the gust cases; first error: `assert (False or not True)` |
| `tests/test_epp_sizing.py::test_wing_spar_mass_is_the_shared_selection_as_cut` | failed | EPP spar under the gust is a larger root; the test's own 'smaller tube fails' check omits the gust cases; first error: `assert 1.1108671623093511 < 1.1` |
| `tests/test_epp_spar_inserts.py::test_epp_at_a_light_overload_keeps_the_lighter_insert_layout` | failed | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top; first error: `assert (TubeStock(od...id_m=0.014),)) == (TubeStock(od...id_m=0.012),))` |
| `tests/test_epp_spar_inserts.py::test_epp_at_the_brief_overload_takes_the_16mm_root_with_an_insert` | failed | pinned value moves under the V_C gust: 0.2034568254981167 → 0.21309658180300997 |
| `tests/test_epp_spar_inserts.py::test_epp_at_the_gust_need_refuses_naming_the_sleeve_shortfall` | failed | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top; first error: `AssertionError: assert 'no stock tub... y = 233.8 mm' == 'no stock tub... y = 154.8 mm'` |
| `tests/test_epp_spar_inserts.py::test_epp_refusal_carries_the_multiplier` | failed | pinned value moves under the V_C gust: 1.4839901428039728 → 1.484089722161191 |
| `tests/test_epp_spar_inserts.py::test_epp_without_overload_is_unchanged` | failed | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top; first error: `assert [TubeStock(od..., id_m=0.006)] == [TubeStock(od..., id_m=0.004)]` |
| `tests/test_epp_spar_inserts.py::test_sleeve_mass_books_the_continuous_tube_in_one_piece_and_no_step_overlap` | failed | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top |
| `tests/test_epp_spar_inserts.py::test_sleeve_runs_the_next_tube_through_and_credits_it_like_an_insert` | failed | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top; first error: `assert (0.2968014484...8014484757718) == approx((0.288...64 ± 3.4e-07))` |
| `tests/test_epp_spar_inserts.py::test_the_18mm_sleeve_at_the_gust_need_reports_its_foam_shortfall` | failed | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top; first error: `AssertionError: assert 'the 18 mm sl... y = 233.8 mm' == 'the 18 mm sl... y = 154.8 mm'` |
| `tests/test_epp_spar_inserts.py::test_the_sleeve_wins_when_it_is_the_lighter_build` | failed | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top; first error: `assert (True and TubeStock(od_...8, id_m=0.016) == TubeStock(od_...6, id_m=0.014)` |
| `tests/test_epp_spar_inserts.py::test_the_sleeves_bond_refusal_names_the_sleeve` | failed | 6c tests built on n_limit stand-ins for the EPP need; the real gust cases now stack on top; first error: `AssertionError: assert 'the bonded 1...o centreline)' == 'the bonded 1...o centreline)'` |
| `tests/test_epp_stiffness.py::test_epp_spar_returns_the_lightest_passing_spar` | failed | EPP lightest spar moves 27 -> 28 mm under the gust; first error: `assert (0.028, 0.024) == (0.027, 0.024)` |
| `tests/test_explorer_kit_basis.py::test_a_lever_bisects_against_kit_closed_feasibility` | failed | g1_hand no longer closes on its kit at the default knobs under the gust; first error: `AssertionError: assert not True` |
| `tests/test_explorer_kit_basis.py::test_a_reference_failing_only_as_built_searches_its_levers_on_the_kit` | failed | g1_hand no longer closes on its kit at the default knobs under the gust; first error: `AssertionError: the confirm ate the lever budget` |
| `tests/test_explorer_kit_basis.py::test_the_case_closes_on_the_model_estimate_and_fails_as_built` | failed | g1_hand no longer closes on its kit at the default knobs under the gust; first error: `AssertionError: assert not True` |
| `tests/test_fabrication_export.py::test_build_sheet_has_a_wing_stiffness_section` | failed | g1 build sheet: no D-box / pin e/d moves under the gust; first error: `TypeError: unsupported operand type(s) for *: 'NoneType' and 'int'` |
| `tests/test_fabrication_export.py::test_build_sheet_refuses_a_dbox_covering_without_a_sheet_thickness` | failed | g1 build sheet: no D-box / pin e/d moves under the gust; first error: `Failed: DID NOT RAISE ValueError` |
| `tests/test_fabrication_export.py::test_build_sheet_says_no_dbox_without_a_dbox_covering` | failed | g1 build sheet: no D-box / pin e/d moves under the gust; first error: `AssertionError: assert (False)` |
| `tests/test_fabrication_fittings.py::test_g1_crutch_fits_the_bed_whole` | failed | pinned value moves under the V_C gust: 0.5868 → 0.5963254243829181 |
| `tests/test_fabrication_kit.py::test_boom_end_pusher_notes_the_motor_wiring` | failed | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change; first error: `AssertionError: assert ('Bond the 12... y = 203 mm.') == ()` |
| `tests/test_fabrication_kit.py::test_dbox_covering_area_and_mass` | failed | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change; first error: `AssertionError: assert (False)` |
| `tests/test_fabrication_kit.py::test_dbox_strip_spans_the_leading_edge_to_the_web_on_both_panels` | failed | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change; first error: `StopIteration` |
| `tests/test_fabrication_kit.py::test_every_reference_design_in_group_1_2_gets_a_kit[g1]` | failed | none: passes since fix round 1 (C2: the helper uses `build_kit.clash_exempt`) |
| `tests/test_fabrication_kit.py::test_folding_prop_note_follows_the_flag_for_a_tractor_too` | failed | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change; first error: `AssertionError: assert ('Bond the 12...lly landing)') == ('Folding pro...ly landing)',)` |
| `tests/test_fabrication_kit.py::test_g1_builds_its_kit_again` | failed | saved g1's kit is refused under the V_C gust: no socket sleeves its 12/14 mm insert roots at 56 N·m |
| `tests/test_fabrication_kit.py::test_g2_vtail_kit_refuses_at_its_root_doubler` | failed | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change; first error: `AssertionError: assert 'no stock tub...ded inserts))' == 'WR-01: the b...C-18 2.9050))'` |
| `tests/test_fabrication_kit.py::test_joins_describe_every_split` | failed | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change; first error: `AssertionError: assert (('C-1a + C-1b...x = 0.409 m',) == ()` |
| `tests/test_fabrication_kit.py::test_saved_g2_kit_refuses_at_its_root_doubler` | failed | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change; first error: `AssertionError: assert 'WR-01: the b...C-18 2.9050))' == 'WR-01: the b...C-18 2.9050))'` |
| `tests/test_fabrication_kit.py::test_tractor_kit_unchanged_after_generalisation` | failed | kits move under the gust: root inserts appear (the test's MITRE_LABELS lists only SK-*/SP-*1, while build_kit.clash_exempt exempts root inserts in the mitre, 6d), D-box gone, refusal texts change; first error: `AssertionError: g1_kit` |
| `tests/test_fabrication_kit.py::test_vtail_kit_parts_and_tubes_do_not_intersect[g1]` | failed | none: passes since fix round 1 (C2: the helper uses `build_kit.clash_exempt`) |
| `tests/test_fabrication_kit.py::test_vtail_root_block_in_the_tail_cone_clears_every_part[g1-0.3-True]` | failed | none: passes since fix round 1 (C2: the helper uses `build_kit.clash_exempt`) |
| `tests/test_fabrication_kit.py::test_vtail_root_block_in_the_tail_cone_clears_every_part[g1-0.35-False]` | failed | none: passes since fix round 1 (C2: the helper uses `build_kit.clash_exempt`) |
| `tests/test_fabrication_parts.py::test_a_real_wing_rib_steps_at_the_dbox_web` | failed | g1's saved kit has no D-box once the gust adds inserts (the D-box-rib tests assume one); first error: `TypeError: unsupported operand type(s) for *: 'float' and 'NoneType'` |
| `tests/test_fabrication_parts.py::test_dbox_ribs_are_smaller_than_the_plain_ones` | failed | g1's saved kit has no D-box once the gust adds inserts (the D-box-rib tests assume one); first error: `assert 0.10413489577816903 < 0.10413489577816903` |
| `tests/test_fabrication_parts.py::test_every_dbox_wing_rib_keeps_its_spar_web` | failed | g1's saved kit has no D-box once the gust adds inserts (the D-box-rib tests assume one); first error: `assert False` |
| `tests/test_fabrication_pod.py::test_kit_pod_widens_until_the_overwrap_fits_between_the_plates` | failed | the kit is refused under the V_C gust: the centreline overwrap (135 mm) does not fit the plates (133 mm) |
| `tests/test_fabrication_structure.py::test_g1_g2_still_build_kits_with_positive_margin[g1]` | failed | overwrap layers 4 -> 6 (socket sees the gust moment); R27/R32 plate loads now take the gust n (by design); pin e/d text 1.50 -> 1.49; first error: `AssertionError: assert 6 == 4` |
| `tests/test_fabrication_structure.py::test_g2_packs_no_kit_and_says_why` | failed | overwrap layers 4 -> 6 (socket sees the gust moment); R27/R32 plate loads now take the gust n (by design); pin e/d text 1.50 -> 1.49; first error: `AssertionError: assert (None is None and 'No laser kit...C-18 2.9050))' == 'No laser kit...C-18 2.9050))'` |
| `tests/test_fabrication_structure.py::test_kit_has_an_overwrap_and_its_mass_counts` | failed | overwrap layers 4 -> 6 (socket sees the gust moment); R27/R32 plate loads now take the gust n (by design); pin e/d text 1.50 -> 1.49; first error: `assert (Overwrap(layers=6, layer_thickness_m=0.00025, lap_m=0.052454757257623864, od_m=0.019, mass_kg=0.012977329053652977) is not None and 6 == 4)` |
| `tests/test_fabrication_structure.py::test_plate_loads_are_the_wing_shear_and_the_limit_lift` | failed | pinned value moves under the V_C gust: 389.8976544706383 → 511.49922654212753 |
| `tests/test_foam_checks.py::test_epp_kits_run_the_foam_checks` | failed | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_foam_never_interferes_with_the_kit[pusher]` | failed | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_kit_mass_agrees_with_sizing_within_tolerance[pusher]` | failed | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_fpv_isolation.py::test_fixed_wing_run_outputs_match_the_goldens` | failed | g1 sizing snapshot moves (kit refused at the defaults under the gust); first error: `assert '{\n "airfoil... 2.0293644\n}' == '{\n "airfoil...1.97743976\n}'` |
| `tests/test_kit_quantities.py::test_epp_foam_is_grouped_by_kind` | failed | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_kit_quantities.py::test_g1_kit_lines_with_the_default_price_list` | failed | pinned value moves under the V_C gust: 1.138961773378437 → 1.116900660770515 |
| `tests/test_kit_spar_inserts.py::test_a_kit_without_inserts_is_unchanged` | failed | 6b/6d tests built on n_limit 6.3 stand-ins; the real gust cases now stack on top (or 'no inserts' premise for g1 gone); first error: `AssertionError: assert not [TubePart(label='SP-R1-I1', role='spar_insert', tube=TubeStock(od_m=0.012, id_m=0.01), length_m=0.14823158340845363, s..., ` |
| `tests/test_kit_spar_inserts.py::test_every_kit_path_agrees_with_the_sizing_spar_mass[epp_over]` | failed | stand-in or constructed load plus the real V_C gust: the 18 mm tube needs ×1.38 at y = 0.066 m (the test's premise predates the gust cases) |
| `tests/test_kit_spar_inserts.py::test_every_kit_path_agrees_with_the_sizing_spar_mass[epp_sleeve]` | failed | stand-in or constructed load plus the real V_C gust: the 18 mm tube needs ×1.21 at y = 0.066 m (the test's premise predates the gust cases) |
| `tests/test_kit_spar_inserts.py::test_inserts_do_not_count_as_clashes[epp_over]` | failed | stand-in or constructed load plus the real V_C gust: the 18 mm tube needs ×1.38 at y = 0.066 m (the test's premise predates the gust cases) |
| `tests/test_kit_spar_inserts.py::test_inserts_do_not_count_as_clashes[epp_sleeve]` | failed | stand-in or constructed load plus the real V_C gust: the 18 mm tube needs ×1.21 at y = 0.066 m (the test's premise predates the gust cases) |
| `tests/test_kit_structure.py::test_pod_areal_density_matches_the_kit_pods` | failed | g1_epp_hand no longer sizes under the V_C gust: the 22 mm insert root's socket cannot carry 90 N·m |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g1_kit-kit]` | failed | g1 layout/kit/sizing move with the gust (g1 kit refused at the defaults; g1_kit gains inserts); g2/g3 sizing key-only (Task 6e); first error: `assert '{\n "parts":...]\n  }\n ]\n}' == '{\n "parts":...]\n  }\n ]\n}'` |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g1-kit]` | failed | g1 layout/kit/sizing move with the gust (g1 kit refused at the defaults; g1_kit gains inserts); g2/g3 sizing key-only (Task 6e); first error: `assert '{\n "no_kit"...inserts))"\n}' == '{\n "parts":...]\n  }\n ]\n}'` |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g1-layout]` | failed | g1 layout/kit/sizing move with the gust (g1 kit refused at the defaults; g1_kit gains inserts); g2/g3 sizing key-only (Task 6e); first error: `assert '{\n "airfoil...tion": 0.3\n}' == '{\n "airfoil...tion": 0.3\n}'` |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g1-sizing]` | failed | g1 layout/kit/sizing move with the gust (g1 kit refused at the defaults; g1_kit gains inserts); g2/g3 sizing key-only (Task 6e); first error: `assert '{\n "airfoil... 2.0293644\n}' == '{\n "airfoil...1.97743976\n}'` |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g2-sizing]` | failed | g1 layout/kit/sizing move with the gust (g1 kit refused at the defaults; g1_kit gains inserts); g2/g3 sizing key-only (Task 6e); first error: `assert '{\n "airfoil...4.11726913\n}' == '{\n "airfoil...4.11726913\n}'` |
| `tests/test_layout_golden.py::test_reference_outputs_unchanged[g3-sizing]` | failed | g1 layout/kit/sizing move with the gust (g1 kit refused at the defaults; g1_kit gains inserts); g2/g3 sizing key-only (Task 6e); first error: `assert '{\n "airfoil...7.93248465\n}' == '{\n "airfoil...7.93248465\n}'` |
| `tests/test_lightest_stock.py::test_custom_stock_where_od_order_is_not_mass_order_builds_the_lighter_root` | failed | reference wing roots move: g1_vtail 14x12 -> 16x14 (+insert), g1_hand 20x16 -> 28x24; custom-stock case refused |
| `tests/test_lightest_stock.py::test_the_references_keep_their_wing_root[g1_hand]` | failed | reference wing roots move: g1_vtail 14x12 -> 16x14 (+insert), g1_hand 20x16 -> 28x24; custom-stock case refused; first error: `assert ((0.028, 0.02...0.032, 0.028)) == ((0.02, 0.016), (0.022, 0.02))` |
| `tests/test_lightest_stock.py::test_the_references_keep_their_wing_root[g1_vtail]` | failed | reference wing roots move: g1_vtail 14x12 -> 16x14 (+insert), g1_hand 20x16 -> 28x24; custom-stock case refused; first error: `assert ((0.016, 0.01...0.018, 0.016)) == ((0.014, 0.01...0.016, 0.014))` |
| `tests/test_matched_at_own_mass.py::test_a_lighter_tail_sizes_a_lighter_light_pusher` | failed | pinned value moves under the V_C gust: 3.2712 → 3.3092121403169026 |
| `tests/test_mesh_export.py::test_design_warnings_flag_a_missing_viewer_model` | failed | PRE-EXISTING, not Task 6: the test's SimpleNamespace sizing lacks overwrap_pod_growth (read since 6f2) |
| `tests/test_min_pod_width.py::test_sizing_model_stand_in_the_width_lets_the_epp_spar_carry_x1425_at_the_root_cap` | failed | 6f2 stand-in (x1.425 through n_limit) plus the real gust: no longer builds at the probe width |
| `tests/test_overwrap_gap.py::test_the_kit_gate_reports_the_cause_of_its_refusal` | failed | the kit gate now refuses on a socket capacity cause under the gust; first error: `AssertionError: assert 'socket' is None` |
| `tests/test_overwrap_pod_growth.py::test_a_pod_the_overwrap_does_not_drive_has_none_of_its_growth` | failed | pinned value moves under the V_C gust: 0.1659 → 0.18089496540027597 |
| `tests/test_overwrap_pod_growth.py::test_no_growth_record_when_the_overwrap_does_not_drive_the_pod` | failed | g1_hand loses its default kit under the gust (overwrap 163 vs 120 mm); growth pins move; first error: `AssertionError: assert OverwrapPodGrowth(pod_without_m=0.1658901702999734, pod_m=0.18089496540027597, mass_kg=0.03878560588780937, cd0_delta=0.0017213` |
| `tests/test_overwrap_pod_growth.py::test_the_growth_is_costed_in_pod_mass_and_cd0` | failed | pinned value moves under the V_C gust: 0.044137154106134176 → 0.15777137734490795 |
| `tests/test_overwrap_pod_growth.py::test_the_live_g1_hand_closes_with_its_overwrap_growth` | failed | g1_hand loses its default kit under the gust (overwrap 163 vs 120 mm); growth pins move; first error: `assert (None is not None)` |
| `tests/test_overwrap_pod_growth.py::test_the_overwrap_drives_g1_hands_default_pod` | failed | pinned value moves under the V_C gust: 0.191 → 0.23398941908085807 |
| `tests/test_pin_holes.py::test_a_pin_passes_at_its_chosen_station` | failed | the kit is refused under the V_C gust: the centreline overwrap (83 mm) does not fit the plates (46 mm) |
| `tests/test_pin_holes.py::test_g1_pin_passes_at_its_chosen_station` | failed | saved g1's kit is refused under the V_C gust: no socket sleeves its 12/14 mm insert roots at 56 N·m |
| `tests/test_pod_search_mt11.py::test_mt11_epp_pod_builds_just_under_the_cap` | failed | pinned value moves under the V_C gust: 0.17636871673438473 → 0.17714515640148482 |
| `tests/test_pod_search_mt11.py::test_reported_payload_rail_grows_with_the_pod_until_the_kit_builds` | failed | the kit pod search results move with the gust-sized spar; first error: `assert [6.8, 7.2, 7.7] == [7.0, 7.4, 7.9]` |
| `tests/test_reference_agreement.py::test_a_settled_reference_is_sized_on_its_own_kit[g1_epp_hand]` | failed | g1_epp_hand no longer sizes under the V_C gust: the 22 mm insert root's socket cannot carry 90 N·m |
| `tests/test_reference_agreement.py::test_a_settled_reference_is_sized_on_its_own_kit[g1_hand]` | failed | the kit is refused under the V_C gust: the centreline overwrap (163 mm) does not fit the plates (120 mm) |
| `tests/test_reference_agreement.py::test_a_settled_reference_is_sized_on_its_own_kit[g1_vtail]` | failed | the references no longer settle on their own kit at the default knobs (g1, g1_hand, g1_epp_hand) or move (g1_vtail); first error: `AssertionError: assert 'kit (cycle-r...el breakdown)' == 'kit'` |
| `tests/test_reference_agreement.py::test_a_settled_reference_is_sized_on_its_own_kit[g1]` | failed | saved g1's kit is refused under the V_C gust: no socket sleeves its 12/14 mm insert roots at 56 N·m |
| `tests/test_root_blend_geometry.py::test_g1_joint_depth_admits_a_16mm_tube_at_1_06` | failed | pinned value moves under the V_C gust: 0.0153 → 0.01518020875279579 |
| `tests/test_root_blend_geometry.py::test_the_root_choice_checks_the_stiffness_on_the_blended_section` | failed | g1 root choice at x1.06 moves with the gust cases; first error: `AssertionError: assert 0.0025 == 0.003` |
| `tests/test_root_blend.py::test_a_thicker_epp_root_extends_the_foam_reach_of_the_18mm_sleeve` | failed | pinned value moves under the V_C gust: 0.1548 → 0.23381292572560775 |
| `tests/test_root_blend.py::test_the_epp_foam_reach_of_the_18mm_sleeve_at_the_reference_scales` | failed | EPP sleeve-reach / g1 CD0 pins move with the gust-sized design; first error: `assert [233.8, 298.5, 348.7] == [154.8, 237.3, 300.2]` |
| `tests/test_root_blend.py::test_the_root_drag_enters_cd0_times_the_finish_and_misc_factors` | failed | pinned value moves under the V_C gust: 0.48583250444140774 → 0.4864208331174488 |
| `tests/test_root_choice.py::test_a_lenient_ask_caches_its_strict_choice` | failed | stand-in or constructed load plus the real V_C gust: the 13 mm tube needs ×1.13 at y = 0.104 m (the test's premise predates the gust cases) |
| `tests/test_root_choice.py::test_a_root_whose_root_doubler_refuses_gives_way_to_the_next` | failed | stand-in or constructed load plus the real V_C gust: the 13 mm tube needs ×1.13 at y = 0.104 m (the test's premise predates the gust cases) |
| `tests/test_root_choice.py::test_a_root_whose_wing_box_plates_refuse_gives_way_to_the_next` | failed | stand-in or constructed load plus the real V_C gust: the 13 mm tube needs ×1.13 at y = 0.104 m (the test's premise predates the gust cases) |
| `tests/test_root_choice.py::test_the_wing_spar_choice_is_memoised` | failed | stand-in or constructed load plus the real V_C gust: the 13 mm tube needs ×1.13 at y = 0.104 m (the test's premise predates the gust cases) |
| `tests/test_root_choice.py::test_when_every_root_refuses_the_refusal_names_each` | failed | the test's constructed g1 stock/layout no longer carries the V_C gust (13 mm tube needs x1.13); first error: `AssertionError: assert False` |
| `tests/test_spar_insert_plan.py::test_a_design_that_passes_gets_no_inserts` | failed | premise 'g1 passes plain' no longer true: the V_C gust needs inserts on g1's saved layout; first error: `assert False` |
| `tests/test_spar_insert_plan.py::test_lightest_root_uses_inserts_only_when_no_plain_root_passes` | failed | premise 'g1 passes plain' no longer true: the V_C gust needs inserts on g1's saved layout; first error: `AssertionError: insert_roots called although a plain root passes` |
| `tests/test_ui_requirements.py::test_vtail_example_from_the_picker_sizes_to_its_reference_mtow` | failed | pinned value moves under the V_C gust: 4.868 → 5.128591496680678 |
| `tests/test_wing_capacity_gate.py::test_the_kit_pod_search_forecasts_g1_hands_growth_unchanged_by_a_root_step` | failed | 6g pins on g1_hand's forecast and the EPP plain refusal move with the real gust |
| `tests/test_wing_capacity_gate.py::test_the_plain_epp_refusal_at_a_blended_root_names_the_station_that_binds` | failed | 6g pins on g1_hand's forecast and the EPP plain refusal move with the real gust |
| `tests/test_wiring.py::test_build_sheet_electrical_section_with_kit` | failed | the kit is refused under the V_C gust: the centreline overwrap (83 mm) does not fit the plates (46 mm) |
| `tests/test_epp_performance.py::test_g1_epp_hand_mtow_and_structure_masses_are_unchanged` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_epp_performance.py::test_g1_epp_hand_wing_spar_tubes_are_unchanged` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_epp_performance.py::test_g1_epp_hand_block_sizes_are_unchanged` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_epp_performance.py::test_panels_split_into_equal_segments_no_longer_than_limit` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_left_wing_panels_mirror_the_right` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_spar_channel_matches_tube_od_plus_clearance` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_control_surfaces_cut_at_hinge_line` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_pusher_ruddervator_cut_at_hinge_line` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_servo_pocket_is_cut_in_the_aileron_panel` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_no_ribs_stringers_film_or_dbox_on_epp_surfaces` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_root_rib_and_vtail_root_block_kept` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_epp_tail_spars_are_what_sizing_booked` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_foam_mass_is_solid_volume_times_density` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_packed_epp_kit_carries_the_foam_in_its_mass` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_pusher_and_tractor_nose_block_placement` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_belly_pad_runs_from_the_gimbal_bay_to_the_wing_trailing_edge` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_build_sheet_notes_the_tightest_belly_landing_margin` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_spar_note_when_the_kit_moved_the_spar_joint` | error (setup) | the kit is refused under the V_C gust: the centreline overwrap (107 mm) does not fit the plates (47 mm) |
| `tests/test_foam_parts.py::test_reference_pusher_spar_does_not_seat_in_its_sized_pod` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_spar_note_when_the_kit_settings_reselect_the_spar` | error (setup) | the kit is refused under the V_C gust: the centreline overwrap (107 mm) does not fit the plates (47 mm) |
| `tests/test_foam_parts.py::test_spar_note_when_the_default_stock_cannot_build_a_spar_at_the_kit_joint` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_spar_note_when_the_insertion_reselects_the_root` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_block_note_when_the_built_blocks_differ_from_what_sizing_booked` | error (setup) | the kit is refused under the V_C gust: the centreline overwrap (107 mm) does not fit the plates (47 mm) |
| `tests/test_foam_parts.py::test_nose_block_covers_the_nose_tip_of_a_long_pod` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_servo_pocket_keeps_a_web_to_the_spar_channel` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_parts.py::test_the_as_built_ledger_books_the_sleeve_under_the_wing` | error (setup) | stand-in or constructed load plus the real V_C gust: the 18 mm tube needs ×1.21 at y = 0.066 m (the test's premise predates the gust cases) |
| `tests/test_kit_spar_inserts.py::test_a_same_side_oversize_is_caught` | error (setup) | stand-in or constructed load plus the real V_C gust: the 18 mm tube needs ×1.21 at y = 0.066 m (the test's premise predates the gust cases) |
| `tests/test_kit_spar_inserts.py::test_epp_kit_at_overload_cuts_its_insert` | error (setup) | stand-in or constructed load plus the real V_C gust: the 18 mm tube needs ×1.38 at y = 0.066 m (the test's premise predates the gust cases) |
| `tests/test_kit_spar_inserts.py::test_sleeved_epp_root_cuts_one_continuous_tube` | error (setup) | stand-in or constructed load plus the real V_C gust: the 18 mm tube needs ×1.21 at y = 0.066 m (the test's premise predates the gust cases) |
| `tests/test_kit_spar_inserts.py::test_sleeved_epp_build_sheet` | error (setup) | stand-in or constructed load plus the real V_C gust: the 18 mm tube needs ×1.21 at y = 0.066 m (the test's premise predates the gust cases) |
| `tests/test_kit_spar_inserts.py::test_the_foam_is_relieved_for_the_sleeve` | error (setup) | stand-in or constructed load plus the real V_C gust: the 18 mm tube needs ×1.21 at y = 0.066 m (the test's premise predates the gust cases) |
| `tests/test_root_blend_geometry.py::test_an_epp_kit_builds_on_the_blended_root` | error (setup) | the kit is refused under the V_C gust: the centreline overwrap (100 mm) does not fit the plates (43 mm) |
| `tests/test_root_blend_geometry.py::test_the_epp_root_rib_is_the_blended_section` | error (setup) | the kit is refused under the V_C gust: the centreline overwrap (100 mm) does not fit the plates (43 mm) |
| `tests/test_root_blend_geometry.py::test_sizing_books_the_epp_wing_foam_on_the_blended_section` | error (setup) | the kit is refused under the V_C gust: the centreline overwrap (100 mm) does not fit the plates (43 mm) |
| `tests/test_as_built_closure.py::test_epp_hand_settles_on_its_kit` | error (setup) | g1_epp_hand no longer sizes under the V_C gust: the 22 mm insert root's socket cannot carry 90 N·m |
| `tests/test_as_built_closure.py::test_first_pass_resizes_kit_designs_on_the_kit_structure_model` | error (setup) | g1_epp_hand no longer sizes under the V_C gust: the 22 mm insert root's socket cannot carry 90 N·m |
| `tests/test_foam_export.py::test_one_step_file_per_foam_part` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_export.py::test_root_and_tip_dxf_in_millimetres_with_channel_hinge_and_chord_line` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_export.py::test_build_sheet_foam_table_columns` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_export.py::test_foam_parts_are_in_the_kit_solids_and_viewer_group` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_export.py::test_profiles_have_the_leading_edge_at_x_zero` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_export.py::test_assembly_steps_cover_tail_roots_and_servo_only_with_ailerons` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_foam_export.py::test_rerun_removes_stale_foam_files` | error (setup) | the EPP kit fixture's spar under the V_C gust needs a 40 mm root whose 675 N·m centreline moment no stock socket carries |
| `tests/test_agent_outputs.py::test_a_built_up_hand_launch_lists_limits_but_no_epp_estimates` | failed (fix round 1 run) | the report fixture's EPP design no longer sizes at the default knobs under the V_C gust (SparTubeError from the insert fallback); a run now rates it (decision A) |
| `tests/test_agent_outputs.py::test_report_falls_back_to_default_fabrication_settings[bad_json]` | failed (fix round 1 run) | the same EPP report fixture no longer sizes at the default knobs under the V_C gust |
| `tests/test_agent_outputs.py::test_report_falls_back_to_default_fabrication_settings[invalid]` | failed (fix round 1 run) | the same EPP report fixture no longer sizes at the default knobs under the V_C gust |
| `tests/test_agent_outputs.py::test_report_falls_back_to_default_fabrication_settings[missing]` | failed (fix round 1 run) | the same EPP report fixture no longer sizes at the default knobs under the V_C gust |
| `tests/test_agent_outputs.py::test_report_lists_epp_estimates_and_hand_launch_limits` | failed (fix round 1 run) | the same EPP report fixture no longer sizes at the default knobs under the V_C gust |
| `tests/test_agent_outputs.py::test_report_shows_the_run_fabrication_settings_not_the_defaults` | failed (fix round 1 run) | the same EPP report fixture no longer sizes at the default knobs under the V_C gust |
| `tests/test_pipeline.py::test_warnings_flag_mass_growth_margin_and_collisions` | failed (fix round 1 run) | g1 at the default knobs is now a model estimate (its kit refused under the V_C gust), so the warnings carry the mass-growth line, not the as-built agreement text the test expects |

### Task 7 (2026-12-18): tail and tail-boom gust loads (CS-VLA 425/443)

Reason for every row: each tail panel now takes the larger of its R35 load and its CS-VLA 425/443 gust increment at
V_C and V_Cmax (K_gt at its 0.88 upper bound, no balancing load), so the EPP tail spars that sizing books grow and
every EPP sizing moves (the built-up tails and booms change only the kit, not sizing). Measured on the host over the
same 80 test files as Task 6, on this tree and on an export of 38df6c2 (`task7-logs/wide-before.log`,
`wide-after.log`: 144 → 145 failed, 43 → 43 errors; `task7-logs/b.txt`/`a.txt`, `be.txt`/`ae.txt` for the diff).

| test id | outcome | why (per test) |
|---|---|---|
| `tests/test_matched_at_own_mass.py::test_the_od_first_variant_no_longer_reports_the_stale_design` | failed (new) | the light pusher (EPP) books gust-sized tail spars: MTOW 3.29 → 3.62 kg, so its pack is matched as 3S3P, not 3S4P |
| `tests/test_as_built_gate.py::test_hand_launched_kits_with_a_gearless_ledger_say_no_gear[raptor_epp_hand-…]` | failed (moved by Task 6, not listed then; fails the same at 38df6c2) | the raptor EPP hand launch no longer closes under the V_C wing gust (NeitherPowertrainError: the 40 mm root's socket cannot carry ~679 N·m) |

Already failing since Task 6 (rows above); only the value in the first error moves with the EPP tail spars. Task 17
re-pins them on the final code, so no new row: the EPP-kit fixtures' socket moment 675 → 679 N·m (20 foam-export,
foam-checks, EPP-kit, agent-output and payload tests); g1_epp_hand's insert-root socket 90 → 88 N·m
(`test_epp_hand_settles_on_its_kit`, `test_kit_model_resize_past_group2_keeps_the_plain_state`,
`test_pod_areal_density_matches_the_kit_pods`, `test_a_settled_reference_is_sized_on_its_own_kit[g1_epp_hand]`);
the sleeved / overloaded EPP stand-ins' refusal station y 0.066 → 0.063 m; the EPP overwrap 83/46 → 100/43 mm and
107/47 → 112/49 mm; the 18 mm sleeve's foam reach [233.8, 298.5, 348.7] → [227.8, 293.8, 345.0] mm;
`test_a_lighter_tail_sizes_a_lighter_light_pusher` 3.3092 → 3.3287 kg; `test_mt11_epp_pod_builds_just_under_the_cap`
0.1771 → 0.1793 m; `test_reported_payload_rail_grows_with_the_pod_until_the_kit_builds` [6.8, 7.2, 7.7] → [6.6, 7.1,
7.5]; `test_the_root_drag_enters_cd0_times_the_finish_and_misc_factors`, `test_epp_refusal_carries_the_multiplier`,
`test_epp_at_the_brief_overload_takes_the_16mm_root_with_an_insert`, `test_sleeve_runs_the_next_tube_through_…` and
`test_the_sleeve_wins_when_it_is_the_lighter_build` (the EPP sleeve no longer the lighter build at the new mass).

Reference designs at their Task 6 end states (`task7-logs/probe-before.log`, `probe-after.log`, `g1_hand-*.log`;
per-panel loads, R35 vs gust):

| design | surface: R35 → gust (governs) | tail spars | boom 40x36 (moment, torsion, ratio; no boom-end motor) | MTOW, kit |
|---|---|---|---|---|
| g1 (root ×1.06) | htail 10.63 / 11.96 N (gust); fin 20.41 / 20.96 N (gust) | unchanged: 3 mm rod / 4 mm rod | 1.3 → 1.4 N·m, 2.54 → 2.61 N·m, 0.015 | 4.0864 kg unchanged; builds |
| g1_vtail (defaults) | V-tail panel 27.16 / 26.29 N (R35) | unchanged 6x4 | unchanged 2.6 N·m, 9.02 N·m, 0.052 | 5.1286 kg unchanged; builds |
| g1_hand (AR 9.07) | htail 33.49 / 49.17 N (gust); fin 48.62 / 121.49 N (gust, ×2.5) | htail 8x6 unchanged; fin 10x8 → 12x10 | 9.3 → 15.1 N·m, 17.1 → 36.5 N·m, 0.100 → 0.212 | 6.5604 → 5.9832 kg; builds (see below) |
| g1_epp_hand (rated 9.4 m/s) | V-tail panel 28.19 / 41.07 N (gust) | unchanged 8x6 | 3.5 → 5.2 N·m, 14.9 → 21.7 N·m, 0.086 → 0.126 | 3.6149 kg unchanged; builds |

g1_hand's 0.58 kg drop is the kit/no-kit cycle resolving to a different pass, not a lighter structure: both trees
build pass 1 at 5.983 kg on a 215.4 mm pod; at 38df6c2 pass 2 (6.560 kg, 230.4 mm pod) also built and pass 3 was
refused, so the resolver kept pass 2; with the tail gust pass 2 (6.574 kg) is refused on the overwrap (125 mm vs 119
mm of plates), so it keeps pass 1 (as built 6.359 kg, +6.3 %, against 6.783 kg, +3.4 %). The structure source is
"kit (cycle-resolved; model breakdown)" in both. No test pins either path.

#### Task 7 fix round 1 (2026-12-19): K_gt from the yaw radius of gyration (review I1), EPP tail settings (I2)

No further golden move: over the same 80 files (`task7-logs/wide-fix1.log`: 145 failed, 43 errors) the failing set
and every first error are identical to Task 7's (`ae.txt` vs `f1e.txt`). CS-VLA 443's K_gt now comes from a yaw
radius of gyration estimated from the booked masses on the layout (`fabrication/yaw_inertia.py`); the EPP tail spars
keep 0.88 (sizing books them before its breakdown exists), so EPP sizing does not move. Reference loads
(`task7-logs/probe-fix1.log`; per panel, R35 / gust):

| design | K (m), l_t (m), K_gt | fin / V-tail panel | tail spars | boom 40x36 (moment, torsion, ratio) |
|---|---|---|---|---|
| g1 (root ×1.06) | 0.297, 0.400, 0.849 | fin 20.41 / 20.21 N → R35 now governs (was gust 20.96 at 0.88) | unchanged 3 / 4 mm rods | 1.3 N·m, 2.54 N·m, 0.015 |
| g1_vtail | 0.332, 0.407, 0.843 | 27.16 / 25.18 N, R35 | unchanged 6x4 | unchanged, 0.052 |
| g1_hand (AR 9.07) | 0.565, 0.487, 0.769 | fin 48.62 / 106.11 N (was 121.49), gust | fin 12x10 still (htail 8x6) | 14.0 N·m, 31.8 N·m, 0.185 (was 0.212) |
| g1_epp_hand (9.4 m/s) | 0.475, 0.345, 0.809 | 28.19 / 37.76 N (the spar is booked at 41.07 N, K_gt 0.88), gust | unchanged 8x6 | 4.7 N·m, 19.9 N·m, 0.115 |

g1_hand's resolved pass stays pass 1 (5.983 kg, as built 6.359 kg, pinned). At the as-built mass (K-70) the
hand-launch mass (9.07 kg), kit cap (Group 1) and reserve (17.3 % >= 15 %) hold; the stall does not: 8.59 m/s
against the 8.33 m/s hand-launch stall cap. Not a Task 7 move: at 38df6c2 its resolution (6.560 kg, as built
6.783 kg) fails the same check at 8.47 m/s (`task7-logs/g1_hand-limits-base.log`). The design is sized onto the stall
cap, so any cycle-resolved kit heavier as built breaks it.

### Task 8 (2026-12-19): EPP foam crush and bond checks at the gust cases

No golden move. The foam wing's crush and bond checks now also run at the wing gust cases (V_C, V_Cmax; the design's
gust rating), and a tail panel's foam lift is its spar's max(R35, gust) load. Over the same 80 files plus
`tests/test_foam_gust.py` (`task8-logs/wide-after.log`: 145 failed, 1867 passed, 19 skipped, 43 errors; the 6 more
passed are the new tests), the failing set and every first error are identical to Task 7's fix round 1
(`task8-logs/before-ids.txt` vs `after-ids.txt`, `before-first-errors.txt` vs `after-first-errors.txt`: both diffs
empty). Manoeuvre-case messages are unchanged; only a failing gust case adds "at the V_C gust".

g1_epp_hand at its 9.4 m/s rating (`task8-logs/epp-foam-gust.log`; defaults 210 kPa crush, 300 kPa bond): the gust
governs every foam check, and the highest use is 0.148 (V-tail bond at the V_C gust; wing crush 0.039 at V_C, wing
bond 0.067 at V_Cmax), so the kit still builds at 3.6149 kg and the rating stays 9.4 m/s (`rating_closes` 9.4 yes,
9.5 no on the centreline overwrap, not the foam). On the same geometry at the full 15.2 m/s gusts the foam would
still be at 0.156, so the foam never binds before the spar. At the default knobs there is no design to check (the
Task 6 wing-capacity failure). The rating search already counts the foam: its closure builds the kit, which runs
these checks (pinned by `test_the_rating_closure_counts_a_foam_check_refusal_at_the_gust`).

Fix round 1 (review minors): the tail's pitching moment now takes the governing case's q, and a gust case's Cm0 its
own speed's Reynolds number. On g1_epp_hand at 9.4 m/s (`task8-logs/fix1-epp-foam-gust.log`) the V-tail bond moves
44.37 → 51.08 kPa (use 0.148 → 0.170; V_C q 198.4 Pa vs the R30 170.1 Pa), and the V_Cmax wing bond moves
7.56 → 7.72 and 20.15 → 20.31 kPa (Cm0 −0.0802 at cruise → −0.0838 at V_Cmax's Re); nothing else moves. The kit
still builds at 3.6149 kg and the rating stays 9.4 m/s (9.5 is refused on the overwrap). Still no golden move: over
the 12 foam/EPP/gust files (`task8-logs/fix1-wider.log`: 18 failed, 152 passed, 32 errors) the failing set (50) is
the sweep's, and no first error is new.

### Task 9 (2026-12-19): wing flutter in the spar choice (D-box, then a stiffer spar, where gated)

**Snapshot move only: `service_ceiling_m` joins every sizing snapshot.** `SizingOutput.service_ceiling_m` (the
requirement's ceiling; plain `Optional`, not `exclude_if`, as the plan asks) is the altitude of the TN 4197 estimate
(`structure_checks.flutter_altitude_m`; 3000 m, the requirement default, for records without it). Every saved or golden
sizing snapshot gains the key on re-baseline; no value in it moves.

**No design move.** The wing spar choice now carries the wing's TN 4197 estimate on `stiffness.flutter`, and requires
it only where the panel is inside TN 4197's calibrated range (AR 0.5–3, t/c 1–10 %; spec decision 2). Every reference
wing is outside it (panel AR 4.4–5.8), so it is advisory and the choice is unchanged — checked against the choice
made with `require_flutter=False` at each design's lever-walk end (`task9-logs/flutter_probe.log`, altitude = the
recorded 500 m ceiling, 1.22 V_D = 31.5 m/s TAS):

| design (end state) | root / D-box | panel AR, t/c | GJ at 50 % (N·m²) | V_f (m/s TAS) | margin | status | choice moved |
|---|---|---|---|---|---|---|---|
| g1 (root ×1.06, 4.0864 kg) | 16x14 / none | 5.705, 0.0921 | 2.898 | 25.1 | 0.796 | advisory (short 6.4 m/s) | no |
| g1_vtail (defaults, 5.1286 kg) | 16x14 / none | 5.723, 0.0921 | 5.270 | 26.8 | 0.851 | advisory (short 4.7 m/s) | no |
| g1_hand (AR 9.07, 5.9832 kg) | 24x20 / none | 4.367, 0.0870 | 84.32 | 35.7 | 1.132 | advisory (passes) | no |
| g1_epp_hand (rated 9.4 m/s, 3.6149 kg) | 18x16 / none (foam) | 5.787, 0.0921 | 13.31 | 24.3 | 0.771 | advisory (short 7.2 m/s) | no |

What the requirement can and cannot do (for the Task 11 gate's reading): on a built-up wing the D-box is the
effective fix (g1: bare 24.9 → 28.2 m/s with the 1.5 mm sheet on the saved record). The "stiffer spar" (the next
root) rarely raises the GJ at the 50 % station: outboard members are set by the depth there, and on g1 the 15.2 mm
joint depth leaves one root that builds. On a foam wing the 50 % member is the largest tube the foam depth admits
whatever the root, so no root closes a gated shortfall; the lightest spar is kept with its shortfall. Flutter never
refuses a kit, never moves the capacity levers or the gust rating (they read refusals only, unchanged).

Unrelated pre-existing failure fixed in passing: `tests/test_epp_stiffness.py::test_kit_builds_the_spar_inputs_sizing_built`
failed at BASE 4101b3f (`pytest.approx(None)` on Task 6's `gust_rating_ms`, unrecorded); it now compares non-floats
with `==` (needed anyway for the new `airfoil_name` field).

Sweep: Task 8's 81 files plus `tests/test_flutter_choice.py` (`task9-logs/wide-after.log`: 144 failed, 1884 passed,
19 skipped, 43 errors in 1:37:04). The failing/erroring id set is Task 8's minus the test fixed above
(`task9-logs/t8-ids.txt` vs `after-ids.txt`); no new failure. The sizing-snapshot key appears only where snapshots
are compared, which already fail on Task 6's recorded design moves.

### Task 10 (2026-12-19): tail flutter in the tail spar choice; the kit and CAD carry the structure checks

**Design move: gated tails take a stiffer stock tube.** Every reference tail panel is inside TN 4197's calibrated
range (panel AR 1.26–1.84, t/c 0.10), so it is gated. A built-up tail now takes the lightest stock tube that carries
its R35/gust load, fits the root depth and reaches 1.22 V_D (`structure_checks.tail_flutter_accept`: the member as
the kit runs it, `tail_spar_end_m`; a tube that ends inboard of the 50 % station gets no credit). An EPP tail takes the
lightest telescoping spar that reaches it (`spar_tube.epp_tail_spar`). When no tube closes it, the strength tube is
kept and the shortfall is reported (`Kit.structure`), never refused. Each design at its lever-walk end, BASE b3d37df
against this tree (`task10-logs/tail_probe.py`; `probe-base.log`, `probe-head.log`, `probe-head-epp91.log`; ceiling
500 m, 1.22 V_D = 31.5 m/s TAS):

| design (end state) | tail | BASE tube, margin | Task 10 tube, margin | builds | MTOW BASE → Task 10 |
|---|---|---|---|---|---|
| g1 (root ×1.06) | htail | 3 mm rod, 90.1 % (needs ×1.23 GJ) | 4 mm rod, 159.9 % | yes | 4.0864 → 4.0919 kg |
| g1 | vtail (fin) | 4 mm rod, 88.0 % (×1.29) | 6x4, 177.1 % | yes | |
| g1_vtail (defaults) | vtail_pair | 6x4, 113.4 % | 6x4, 113.4 % (unchanged) | yes | 5.1286 → 5.1286 kg |
| g1_hand (AR 9.07) | htail | 8x6, 57.0 % (×3.07) | 12x10, 111.7 % | yes | 5.9832 → 5.9832 kg (sized) |
| g1_hand | vtail (fin) | 12x10, 85.0 % (×1.38) | 14x12, 109.1 % | yes | |
| g1_epp_hand (rated) | vtail_pair | 8x6, 68.1 % (×2.16) at 9.4 m/s | 12x10, 129.8 % at 9.1 m/s | yes | 3.6149 kg @ 9.4 → 3.6938 kg @ 9.1 m/s |

No reference tail is left short: every gated tail closes with a stock tube, so none carries a shortfall to Task 11.

g1_epp_hand's gust rating moves 9.4 → 9.1 m/s (`task10-logs/rating-epp-head.log`: 15.2 no, 7.6 yes, 11.4 no,
9.5 no, 8.5 yes, 9.0 yes, 9.2 no, 9.1 yes). The 12x10 V-tail spars add 11.5 g per panel in sizing
(`epp-tail-probe.log`: 20.3 → 31.8 g), and at 9.4 m/s the kit-model re-size then refuses the wing spar (insertion
68 mm < 72 mm for the 24 mm root): the design was on the edge of its rating (9.5 m/s already refused).

EPP sizing panel against the kit's record: sizing has no fuselage, so its tail flutter panel runs from the axis
(`spar_tube.tail_flutter_panel`; g1_epp_hand AR 2.000, L 0.576 m), while the kit's record runs it from the root rib
(AR 1.833, L 0.513 m). The kit takes sizing's selection unchanged, so the two share the tubes. Here the mismatch
costs nothing: the kit's root-rib panel needs the same 12x10 (10x8 gives about 96 %; fix round 1, the reviewer's hand
check). The latent edge: sizing's panel is always the longer, so its AR is always the larger, and a panel near AR 3
could be advisory in sizing (not stiffened) yet gated in the kit's record (a shortfall for the Task 11 gate).

Moves, for Task 17:

| test | moved | why |
|---|---|---|
| `tests/test_wing_gust_cases.py::test_g1_epp_hand_builds_its_kit_at_its_gust_rating` | failed | pins the 9.4 m/s rating and 3.615 kg; the rating is now 9.1 m/s at 3.6938 kg (stiffer V-tail spars). At 9.4 the closure refuses: insertion 68 < 72 mm |
| `tests/test_foam_gust.py::test_the_rating_closure_counts_a_foam_check_refusal_at_the_gust` | failed | closes g1_epp_hand at 9.4 m/s, which no longer closes; re-pin at the new 9.1 m/s rating |
| `tests/test_tail_gust_cases.py::test_g1_hand_resolves_its_kit_cycle_to_pass_one` | failed | pass-2 note mass moved; still cycle-resolved, MTOW unchanged: `structure_source` stays "kit (cycle-resolved; model breakdown)" at 5.9832 kg; the note's pass 2 moves 6.574 -> 6.606 kg (kit no: overwrap 126 mm vs 119 mm plates) and the as-built mass 6.3588 -> 6.3894 kg with the stiffer tail spars (`task10-logs/fix1-g1-hand-notes.log`, `fix1-g1-hand-x.log`) |
| `tests/test_lightest_stock.py::test_the_g1_epp_tail_panel_keeps_the_8x6_tube` | re-pinned in Task 10 | gated, that panel now takes 10x8; the test pins the strength pick (K-35), so it now passes `require_flutter=False` |
| `tests/test_fabrication_tail.py::test_each_tail_spar_is_the_lightest_stock_that_passes_and_fits` | re-stated in Task 10 | K-35 now reads: every lighter tube fails strength or, where gated, the flutter requirement |

Golden snapshots: `CADArtifacts.structure_checks` is left out of the record when None (as the capacity fields are),
so a design without a kit gains no key; a packed kit's CAD record gains it (value change for Task 17 wherever a CAD
snapshot of a kit design is compared). Kit masses of g1 and g1_hand move with the tail tubes.

Sweep: Task 8's 81 files plus `tests/test_flutter_choice.py` (`task10-logs/wide-after.log`: 147 failed, 1893 passed,
19 skipped, 43 errors in 1:39:42). Against Task 9's ids (`task9-logs/after-ids.txt` vs `task10-logs/after-ids.txt`)
the three moves above are new; nothing else.

### Task 11 (2026-12-19): the flutter critic gate and the UL2.3 safety-factor warning

**No design move.** The gate only reads `CADArtifacts.structure_checks`; no sizing, kit or spar choice changes. Each
reference kit at its lever-walk end through `critic.flutter_gate` (`task11-logs/gate_probe.py`, `gate-probe.log`;
ceiling 500 m, 1.22 V_D = 31.5 m/s TAS):

| design (end state) | status | warned | wing (advisory) | gated tails |
|---|---|---|---|---|
| g1 (root ×1.06) | pass | yes | 25.1 m/s, margin 0.80, panel AR 5.7 | htail 50.4, vtail 55.8 m/s |
| g1_vtail (defaults) | pass | yes | 26.8 m/s, margin 0.85, panel AR 5.7 | vtail_pair 35.7 m/s |
| g1_hand (AR 9.07) | pass | no | 35.7 m/s, margin 1.13, panel AR 4.4 | htail 35.2, vtail 34.4 m/s |
| g1_epp_hand (rated 9.1 m/s) | pass | yes | 23.7 m/s, margin 0.75, panel AR 5.8 | vtail_pair 40.9 m/s |

(g1_epp_hand's wing margin is 0.75 at its 9.1 m/s rating; Task 9's 0.771 was at 9.4 m/s.)

Moves, for Task 17 (run outputs, not pinned data: no file under `tests/data` snapshots gate rows):

| where | moved | why |
|---|---|---|
| `gate_results`, `critic_log` gates, report gate list, API gate rows of every run | a seventh gate row, `flutter`, after `wing_capacity` | the new gate; "not gated" with detail "not assessed (no laser-cut kit)" when the CAD record has no `structure_checks` (no kit, or a record saved before Task 10); a kit design passes it with a warning when its advisory wing estimate is below 1.22 V_D (g1, g1_vtail, g1_epp_hand) |
| `CADArtifacts.structure_checks.flutter[0]` | a `fix_tried` key only on a gated wing no fix closed | omitted when None, so every current record keeps its shape |
| run warnings | the UL2.3 line when the user sets `safety_factor` < 1.5 | none at the default 1.5 |
| `tests/test_agent.py::test_gates_on_a_balanced_design_pass` | re-pinned in Task 11 | the gate list gains `flutter` (not gated: the saved g1_vtail record predates `structure_checks`) |
| `tests/test_results_summary.py` (4 checks-line counts) | re-pinned in Task 11 | a quick check counts `flutter` as one more check not run; `flight_gust` (Task 15) is left to the "simulated flight" part |

Sweep: Task 10's 82 files plus `tests/test_flutter_gate.py`, run in four chunks (`task11-logs/wide-chunk0-3.log`:
147 failed, 1910 passed, 19 skipped, 43 errors). The failing and erroring ids (`task11-logs/after-ids.txt`, 190) are
the same as Task 10's (`task10-logs/after-ids.txt`): nothing new, nothing fixed.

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
| g1_vtail | kit builds on a 173.9 mm pod | none | converged at the defaults: 16x14 root with a 14x12 insert (y 0–0.167 m, credited to 0.119 m), 14x12 with a 12x10 insert (y 0.185–0.276 m), 12x10 / 10x8 / 8x6 / 6x4; socket 20x16; centre moment 72.4 N·m; pin 3 mm at 81 N; spar 192.2 g; governing case V_C at every member but the 6x4 tip, which flight governs | 4.86780 → 5.1286 kg (+5.4 %) |
| g1_hand | kit refused: the overwrap (163 mm) does not fit the plates (120 mm) on the 221.9 mm pod | no root steps: the kit pod search forecasts the overwrap gap flat at the next root step (43.5 → 43.5 mm at AR 12, 36.0 → 36.0 mm at AR 10.43; ruling B1, an overwrap_gap refusal is measured by its gap; ruling, fix round 1: every AR step re-opens the root lever, gated by that forecast), AR 12 → 10.43 → 9.07 | converged at root ×1.00, AR 9.07: kit builds on a 230.4 mm pod with 50.0 mm overwrap growth (+109 g; forecast 50.0 → 50.0 mm at ×1.03, so the root stays) (`task6-logs/fix1-lever-walk-g1_hand.log`, `fix1-reopen-walk-g1_hand.log`). The earlier 5.983 kg end (root ×1.15) came from re-closing the design at each root step; the forecast judges the root on a fixed sizing. Ruling: accept the forecast-gated rule; recovering the 0.58 kg (judge a root step on the re-closed design) is logged to the engineer-feedback "optimise once the spec is met" queue | 7.001 (kit-closed) → 6.560 kg (AR 9.07) |
| g1_epp_hand | does not size (electric: at 3.2 kg the 20 mm root's insertion 55 < 60 mm, the insert fallback's 22 mm socket cannot carry 90 N·m; hybrid: 25 mm tube ×0.85) | root ×1.03, ×1.06, ×1.09 (kept), ×1.12 (undone: did not reduce), AR 12 → 10.43, EPP pod width 145.0 → 191.3 mm | **stopped**: the levers ended at 15.5 kg against the 9.07 kg hand-launch limit after root ×1.09, pod 196 mm, AR 10.43 (the wider pod moved the joint out, and the root tube, socket and MTOW grew: 7.8 kg at the 145 mm width) then **gust-rated** (user decision A, 2026-12-18): the levers put back to root ×1.00, no pod width, AR 12, and the rating searched over 15.2, 7.6, 11.4, 9.5, 8.5, 9.0, 9.2, 9.3, 9.4 m/s → **rated 9.4 m/s**: kit builds, plain 18x16 root (no insert or sleeve), 16x14 / 14x12 / 12x10 / 10x8; socket 20x18; spar 248.1 g; kit pod 176.0 mm; V_C n 6.316, V_Cmax (4.7 m/s) n 4.349; warning "rated to 9.4 m/s gust, below STANAG 4703's 15.2 m/s" (`task6-logs/fix1-rating-g1_epp_hand.log`, `fix1-epp-rated.log`) | 3.86136 → 3.615 kg (rated 9.4 m/s) |

EPP minimum pod width, re-derived on the real gust cases (ledger, 6f2 M-7): no g1_epp_hand design closes under the
gusts, so the trigger cannot be read on a closed design. On the walk it fires at pass 5 (root ×1.09 after the ×1.12
undo, AR 10.43; cause insertion: 55 mm of 84 mm for the 28 mm tube), and each width step raised the sized MTOW
(3.5 → 7.8 → 15.5 kg) instead of relieving the root.

## Re-baseline record (Task 17)

Every changed golden value or test row, with its old value, its new value and its cause (task and mechanism). New
values come from running the real code on the host (`task17-logs/`); none is hand-set. The Step 1 sweep at e2caf4f
(`task17-logs/full1/`: 4664 passed, 154 failed, 43 errors, 42 skipped) failed on 197 ids: 196 recorded above and one
regression (next entry), fixed before any re-baseline.

### 2026-12-20: regression fixed first (not a re-baseline)

`tests/test_fabrication_ui.py::test_kit_file_names_come_from_one_dependency_free_module` failed from d30e30d (Task 15
fix round 1): `src/ui/presenters` imported `src.agent.critic`, whose capacity levers reach `src.tools.fabrication`
and build123d. Fixed in 682f1c3: the gate rows and texts moved to `src/agent/critic_text.py` (critic re-exports
them). The test is unchanged; a guard test covers presenters, gust_presenters and critic_text. `src.ui.results_summary`
has imported fabrication since the plan base (75a2c87; through `agent.report` and `ui.gate_text`), so the guard does
not cover it (`task17-logs/regression-import-check.log`).

### 2026-12-20, group (a): the closed g1 with no kit at the default knobs

Cause for every row: the V_C wing gust (Task 6, CS-VLA 341 at AEP-83 Ed A UL5.3's 15.2 m/s) refuses g1's kit at the
default knobs (no socket sleeves its 12/14 mm insert roots at 56 N·m; the closure keeps the model estimate), and
g1_vtail closes cycle-resolved at the defaults (`kit (cycle-resolved; model breakdown)`; the CAD re-run is skipped,
K-60). The kit paths are re-based onto root ×1.06, g1's lever end (Task 6g critic, `task6-logs/lever-walk-g1.log`),
where both close plainly on their kit (`task17-logs/closure_probe.log`: g1 4.0919 kg, pod 164.7 mm, 4 passes, source
`kit`; g1_vtail 4.9118 kg, 4 passes, source `kit`; g1_vtail at the defaults 5.1286 kg, cycle-resolved). Rows that
pin the default-knob behaviour are re-pinned to it.

| test id | old | new | cause |
|---|---|---|---|
| `tests/test_cad_rerun.py` (20 rows recorded under Task 6: `test_cad_uses_the_closure_pod_anchor` … `test_the_agent_cad_node_reruns_and_hands_on_the_resized_design`) | `closed_g1`, `vtail_closed`, `size_from_cad` and the agent states at the default knobs | the same at `{root_thickness_scale: 1.06}` (`ROOT_AT_THE_LEVERS_END`); `test_execute_writes_…` hands `run_design` that closure (`pipeline.size_as_built` patched: run_design sizes at the defaults) | Task 6: g1 no kit, g1_vtail cycle-resolved at the defaults; 38 passed (`task17-logs/a-cad-rerun.log`, then the one re-run) |
| `tests/test_as_built_closure.py` `g1_closed`, `vtail_closed`, `test_closed_design_is_a_fixed_point`, `test_the_cache_returns_a_copy` (rows `test_closure_converges_with_kit_mass_booked`, `test_closed_design_books_the_reported_ledger`, `test_closed_design_is_a_fixed_point`) | default knobs (5.1286 → 5.0055 kg moved, cycle-resolved) | root ×1.06 | Task 6, as above |
| `tests/test_as_built_closure.py::test_g1_settles_on_its_kit` | 4.0618 kg, pod 0.1638 m (defaults) | 4.0919 kg (measured 4.091919776), pod 0.1647 m, at root ×1.06 | Task 6 lever end; +Task 10's stiffer tail tubes (4.0864 → 4.0919) |
| `tests/test_as_built_closure.py::test_kit_refusal_is_no_kit_not_an_exception` | first note starts "structure: model estimate (no kit: WR-01: no wing bolt" | "… (no kit: no stock tube fits the wing at y = 0.166 m" | Task 6: G1_KIT_REFUSED's kit is now refused at the wing spar under the V_C gust, before the bolt |
| `tests/test_as_built_closure.py::test_entry_points_agree_on_mtow` | `structure_source == "kit"` | `"model estimate"` (the three entry points still agree on MTOW) | Task 6: g1 builds no kit at the default knobs |
| `tests/test_pipeline.py::test_warnings_flag_mass_growth_margin_and_collisions` | the as-built agreement line ("As-built agreement", "+27.0 %") | the generic line "As-built mass 5.43 kg is +27% vs sized MTOW 4.28 kg …" (`task17-logs/a-pipeline-warnings.log`) | Task 6: g1 at the defaults is a model estimate (4.2779 kg) |
| `tests/test_reference_agreement.py::test_a_settled_reference_is_sized_on_its_own_kit[g1]`, `[g1_vtail]` | default knobs | root ×1.06 (`SETTLED_KNOBS`) | Task 6, as above |
| `tests/test_cost_references.py::test_g1_worked_example_matches_the_estimate` | g1 at the default knobs (model estimate: 23 lines vs the doc's 25) | g1 at root ×1.06 (kit); the worked example doc is unchanged and matches | Task 6 lever end |
| `tests/test_ui_requirements.py` `G1_VTAIL_REFERENCE_MTOW_KG` | 4.868 | 5.1286 | Task 6: g1_vtail's 16x14 root takes a 14x12 insert and its 14x12 member a 12x10 insert under the V_C gust (notes, Task 6 lever paths: 4.86780 → 5.1286) |

### 2026-12-20, group (b), part 1: EPP fixtures that no longer size

Cause for every row: under the full V_C wing gust (Task 6) the EPP designs do not size (the 40 mm root's socket
cannot carry ~679 N·m; g1_epp_hand's 22 mm insert root's socket 88 N·m), and Task 6 decision A builds an EPP design
at its gust rating. Each fixture is re-based onto its own rating, found with the product's `search_gust_rating` on
the fixture's own path (`task17-logs/epp_fixture_rating.py`, `epp_fixture_rating.log`: the 0.1 m/s grid value the
bisection returns, at which size_aircraft then build_kit builds the kit: a closing rating, not necessarily the
highest, because closing is not a single band in U; see "the gust rating's caveat" below): the Raptor EPP pusher **10.1 m/s** (15.2 and 11.4 do not
size; 10.4 and 10.2 are refused on the centreline overwrap) and the 0.6 h light pusher **11.3 m/s**. g1_epp_hand
uses the closure's recorded rating, 9.1 m/s (Task 10). The constants live in `tests/reference_designs.py`
(`RAPTOR_EPP_PUSHER_RATING_MS`, `RAPTOR_EPP_LIGHT_PUSHER_RATING_MS`, `G1_EPP_HAND_GUST_RATING_MS`, `rated()`); the
Raptor EPP tractor still sizes at the defaults (3.2461 kg, `b-tractor-probe.log`) and is unchanged.

| test id / pin | old | new | cause |
|---|---|---|---|
| `tests/cad_helpers.epp_case` and its pusher fixtures (`test_foam_parts` pusher and light_pusher, `test_foam_export`, `test_foam_checks` pusher, `test_kit_quantities`, `test_avionics_placement`): the 35 rows recorded as "the EPP kit fixture's spar under the V_C gust needs a 40 mm root …" plus `test_foam_parts::test_panels_split_into_equal_segments_no_longer_than_limit` | sized at the full gust (no sizing) | sized at the fixture's rating (`gust_rating_ms=`) | Task 6 / decision A; all pass (`task17-logs/b1/`) |
| `tests/test_payload_booking.py` (5 Raptor rows) and `tests/test_agent_outputs.py` (6 EPP report rows) | Raptor sized at the full gust | at 10.1 m/s (`RAPTOR_RATED`) | Task 6 / decision A; 13 and 23 passed |
| `tests/test_epp_performance.py` baselines (`test_g1_epp_hand_mtow_and_structure_masses_are_unchanged`, `…_wing_spar_tubes_are_unchanged`, `…_block_sizes_…`, the timing guard) | K-35: MTOW 3.5631727408905123 kg; wing 0.71260, tail 0.32486, foam_blocks 0.085347, fuselage 0.23923, tail_boom 0.056066 kg; root torque 1.3890788 N·m; spar 0.2408201 kg; tip 0.0333457 m; reversal 30.152794 m/s; segments 18x16 … 10x8 to y 1.44495 m | at 10.1 m/s: MTOW 3.611461174291412 kg; wing 0.72472, tail 0.35510, foam_blocks 0.085990, fuselage 0.24141, tail_boom 0.056721 kg; root torque 2.6251021 N·m; spar 0.2433172 kg; tip 0.0343718 m; reversal 29.928393 m/s; segments 18x16 … 10x8 to y 1.45471 m; socket 20x18, pad 22.5 mm, nose 40 mm unchanged (`b-epp-performance-probe.log`). The test's `_wing_spar` helper now passes the design's `gust_rating_ms` | Task 6 (rated V_C gust in the spar load and torque) and Task 7 (gust-sized EPP tail spars) |
| `tests/test_as_built_closure.py::test_epp_hand_settles_on_its_kit` → renamed `test_epp_hand_resolves_to_its_kit_at_its_gust_rating` | settles on its kit: 11 passes, 3.86136 kg, pod 0.1667 m, sized = as built | at 9.1 m/s: cycle-resolved to its kit, 5 passes, 3.69382 kg (3.6938158144), pod 0.1760 m, as built 3.800 kg (+2.9 %; pass 4 at 4.615 kg refused on the overwrap) (`b-epp-closure-probe.log`) | Task 6 decision A + Task 10 (stiffer V-tail spars, rating 9.4 → 9.1) |
| `tests/test_as_built_closure.py::test_first_pass_resizes_kit_designs_on_the_kit_structure_model`, `test_kit_model_resize_past_group2_keeps_the_plain_state` | G1_EPP_HAND at the defaults | at 9.1 m/s (`EPP_RATED`; `_first_pass` and `_model` take knobs) | Task 6 / decision A |
| `tests/test_as_built_closure.py::test_built_epp_structure_skips_sizing_own_spar_check` | Raptor at the defaults | at 10.1 m/s | Task 6 / decision A |
| `tests/test_reference_agreement.py` `SETTLED_KIT_CASES` | g1, g1_vtail, g1_hand, g1_epp_hand | g1, g1_vtail (rows `[g1_hand]`, `[g1_epp_hand]` removed) | g1_hand at its AR 9.07 lever end (Tasks 6/7/10) and g1_epp_hand at 9.1 m/s close cycle-resolved, not settled; their closures are pinned elsewhere |
| `scripts/derive_kit_pod_density.py` (`test_kit_structure::test_pod_areal_density_matches_the_kit_pods`) | g1_epp_hand closed at the defaults | closed at 9.1 m/s (`REFERENCE_KNOBS`) | Task 6 / decision A — **open, see below** |

**Open (needs a decision, not re-baselined):** at its rated closed state g1_epp_hand's kit pod areal density is
1.5458 kg/m² (1.55 to 3 s.f.; `task17-logs/b-pod-density.log`) against `kit_structure.KIT_POD_AREAL_DENSITY_KG_M2 =
1.50`. The constant feeds g1_epp_hand's first closure pass and is meant to reproduce itself; moving it is a product
change the notes do not list, so `test_pod_areal_density_matches_the_kit_pods` is left failing.

### 2026-12-20, group (b), part 2: the remaining EPP fixtures

Cause for every row: as part 1 (Task 6, decision A): at the full V_C gust these EPP kits are refused, so each fixture is
built at a gust rating found with the product's `search_gust_rating` (0.1 m/s grid) on the fixture's own path and on
the premise the test states (`task17-logs/b3/b3_probe.py`, logs in `task17-logs/b3/`). g1_epp_hand's fixtures use its
closure rating, 9.1 m/s, where the probe shows they build (`designs-9.1.log`, `blend-9.1.log`).

| test id / pin | old | new | cause |
|---|---|---|---|
| `tests/test_foam_checks.py::test_epp_kits_run_the_foam_checks` (the tractor) | Raptor EPP tractor at the full gust: refused first on the centreline overwrap (97 mm vs plates 52 mm) | at `RAPTOR_EPP_TRACTOR_RATING_MS` = **9.1 m/s**, the largest grid value that reaches the nose-block refusal the test pins (`tractor.log`: 9.2 refuses on the overwrap 90/46 mm; 9.1: FB-NOSE 0.364 MPa, 68 mm cap); regex unchanged | Task 6 / decision A |
| `tests/test_foam_parts.py` `light_pusher` (`test_spar_note_when_the_kit_moved_the_spar_joint`, `test_spar_note_when_the_kit_settings_reselect_the_spar`) | `RAPTOR_EPP_LIGHT_PUSHER_RATING_MS` 11.3 m/s (largest rating that builds the kit): its sized pod cannot seat the 18 mm root (insertion 50 < 54 mm; insert socket 68 N·m refused) | **9.6 m/s**, the largest grid value at which the kit builds and the spar seats at sizing's pod with one "kit pod's joint" note (`light-spar-only.log`; 3.0184 kg) | Task 6 / decision A. Building is not monotone in U here (11.3, 10.4 build; 11.4, 9.9, 9.7 refused on the overwrap; 9.6 builds), against `search_gust_rating`'s stated assumption |
| `tests/test_foam_parts.py::test_block_note_when_the_built_blocks_differ_from_what_sizing_booked` | the light pusher's kit has no "EPP foam blocks" note | it has the reference's note: "belly pad 20.0 mm, nose block 40 mm as built, against 22.5 mm and 40 mm" | the premise holds at no rating (`light.log`, `light-spar-only.log`: the note at 7.6, 9.5 and 9.6 m/s): the light pusher sizes 3.0184 kg (was 2.965 kg) and books the 22.5 mm pad; the kit pod builds 20 mm |
| `tests/test_root_blend_geometry.py` `epp_design` (`test_an_epp_kit_builds_on_the_blended_root`, `test_the_epp_root_rib_is_the_blended_section`, `test_sizing_books_the_epp_wing_foam_on_the_blended_section`) | g1_epp_hand at x1.06, full gust: refused on the overwrap (84 vs 47 mm) | at x1.06 and 9.1 m/s: both kits (x1.06 and x1.0) build (`blend-9.1.log`, 2.4769 kg); all three pass unchanged | Task 6 / decision A |
| `tests/conftest.py` `designs` and `tests/test_wiring.py` `wired` (shared; `reference_designs.DESIGN_KNOBS`) | g1_epp_hand at the defaults: kit refused on the overwrap (101 vs 43 mm) | g1_epp_hand at 9.1 m/s (2.438625 kg; kit builds, `designs-9.1.log`); every other reference unchanged. Dependents re-run (`dep1..4.log`): `test_as_built_ledger[g1_epp_hand]`, `test_wiring::test_build_sheet_electrical_section_with_kit` pass; the cost, sizing, layouts, pack-loop and explorer files pass unchanged; every remaining failure is a recorded id of groups (d)/(e) | Task 6 / decision A |
| `tests/test_pin_holes.py::test_a_pin_passes_at_its_chosen_station` | pin load 37.730686 N | **72.8705838423132 N** (bolt M3 at 0.475 and the 55 % station unchanged; `dep1.log`) | g1_epp_hand at 9.1 m/s and the R31 pin loaded by the rated V_C gust torque (Task 6) |
| `tests/test_kit_spar_inserts.py` `EppInputs.settings` and `epp` (group (c), the 6d EPP stand-ins `epp_over`, `epp_sleeve`) | the 18x16 overload measured on the flight case alone (the gust cases the spar choice also loads stacked on top: ×1.21/×1.38 at y 0.066 m); g1_epp_hand at the full gust | the overload measured over every case the spar choice loads (`gusts=torsion.gusts`, so the scaled allowables give exactly `EPP_OVERLOAD`/`EPP_SLEEVE_OVERLOAD`); g1_epp_hand at 9.1 m/s | Task 6: the stand-in's premise ("18x16 is x over its capacity at the joint") restated over the real case set |

**Open (escalated; constant left at 1.50):** the ruling to set `KIT_POD_AREAL_DENSITY_KG_M2` to 1.55 does not reproduce
itself. With the constant at 1.55, g1_epp_hand at 9.1 m/s builds no kit (refused on the overwrap 92 vs 50 mm,
`task17-logs/d155/derive-at-1.55.log`), and the product's rating search (`rating_closes` at the defaults) moves its rating
to **9.0 m/s**, where the derivation gives 1.5427 (1.54) (`d155/rating-search-at-1.55.log`). At 1.54 the rating is
again 9.0 m/s and the derivation 1.5433 (1.54): **1.54 with a 9.0 m/s rating is the fixed point** of the script's
documented rule (`d155/rating-search-at-1.54.log`). Either value moves `G1_EPP_HAND_GUST_RATING_MS` 9.1 → 9.0 and every
g1_epp_hand pin at 9.1 (closure, epp_performance, the SITL rated flight, the fixtures above). Needs a ruling.

### 2026-12-20, density group: the kit pod density re-derived to its fixed point (coordinator ruling)

Cause for every row: **density re-derived to its fixed point; rating 9.1 → 9.0**. `KIT_POD_AREAL_DENSITY_KG_M2` 1.50 →
**1.54 kg/m²** by the derivation script's documented rule (the rounded value reproduces itself): at 1.50 the rating
is 9.1 m/s and the derivation 1.5458 (1.55); at 1.55 the rating is 9.0 and the derivation 1.5427 (1.54); at 1.54 the
rating is 9.0 and the derivation 1.5433 (1.54) (`task17-logs/d155/`). g1_epp_hand's gust rating, the product's search
(`rating_closes` at the defaults), is then **9.0 m/s** (`G1_EPP_HAND_GUST_RATING_MS`). Measured: `task17-logs/density/`
(`epp-closed-probe.log`, `run-0..5.log`, `after.log`).

| test id / pin | old | new |
|---|---|---|
| `src/tools/sizing/kit_structure.py` `KIT_POD_AREAL_DENSITY_KG_M2` (and the `pod_growth` docstring) | 1.50 | 1.54 (`test_kit_structure::test_pod_areal_density_matches_the_kit_pods` passes) |
| `tests/reference_designs.py` `G1_EPP_HAND_GUST_RATING_MS` (the derivation's `REFERENCE_KNOBS`, conftest `designs`, test_wiring `wired`, the root-blend and 6d EPP fixtures, the closure tests) | 9.1 | 9.0 (every fixture still builds its kit: `run-*.log`) |
| `tests/test_as_built_closure.py::test_epp_hand_resolves_to_its_kit_at_its_gust_rating` | 5 passes, 3.69382 kg, pod 0.1760 m | 3 passes, 3.79623 kg (3.796228405), pod 0.1778 m (0.177756); as built 3.909 kg (+3.0 %); pass 2 at 3.998 kg refused on the overwrap |
| `tests/test_wing_gust_cases.py::test_g1_epp_hand_builds_its_kit_at_its_gust_rating` (recorded, Task 6: "closes at 9.4 m/s, which no longer closes") | rating 9.4, MTOW 3.615 kg, pod 0.176 m, gusts [9.4, 4.7], "rated to 9.4 m/s" | the rating constant (9.0), 3.796 kg, pod 0.178 m, gusts [9.0, 4.5], "rated to 9.0 m/s"; the spar (plain 18x16 → 10x8, socket 20x18, no inserts) unchanged |
| `tests/test_foam_gust.py` `G1_EPP_HAND_RATING_MS` (fixes the recorded `test_the_rating_closure_counts_a_foam_check_refusal_at_the_gust`) and `test_gust_panel_lift_scales_with_the_gust_load_factor` | 9.4 m/s; gusts [9.4, 4.7] | the rating constant (9.0); gusts [9.0, 4.5] |
| `tests/test_pin_holes.py::test_a_pin_passes_at_its_chosen_station` | 72.8705838 N (at 9.1) | 72.8953341 N (at 9.0; station 55 %, bolt M3 at 0.475 unchanged) |
| `tests/test_overwrap_pod_growth.py::test_g1_at_n_6_3_prices_its_growth_on_the_kit_pod_density` | 0.043 kg (1.50 kg/m²) | 0.0446 kg (measured 0.04462) |
| `tests/test_overwrap_pod_growth.py::test_the_growth_text_states_both_pods_and_its_cost` | "at the kit pod's 1.50 kg/m² areal density" | "1.54 kg/m²" |
| `tests/test_rated_gust_flight.py` `RATING_MS`, `RATED_TEXT`, the note text | 9.1 m/s | 9.0 m/s (presenter and wind-event unit tests; no Docker SITL test pins the rating, so nothing is re-flown) |

Not re-pinned here (recorded, group (e)): the g1_hand pod-growth rows of `test_overwrap_pod_growth` (g1_hand loses its
default kit under the gust), whose hand-check line now reads 1.54 kg/m².

### 2026-12-20, group (c): the 6b/6c/6f2/6g stand-ins (coordinator ruling: load the gust cases as the spar choice does)

Cause for every row: the stand-ins (an n_limit or allowable scale that puts the 18x16 root at a factor over its
capacity) measured that factor on the flight case alone, while the product's spar choice also loads the wing's gust
cases (`load_cases(..., gusts=torsion.gusts)`); at the full gust those alone take g1_epp_hand's 18x16 to ×0.81 at the
55 mm joint (gust 57.9 vs flight 22.4 N·m) and stacked on top. Re-based: the tests' case functions load the gust
cases, and the EPP stand-ins run on g1_epp_hand at its gust rating (9.0 m/s), where the gust ratio is ×0.50, below
every factor, so the scaled flight case governs at the factor (`task17-logs/c/epp_cases_probe.log`). Measured:
`c/epp6c-probe.log`, `c/epp6c-values.log`, `c/min-pod-mtow.log`, `c/epp-refusal-probe.log`.

| test id / pin | old | new |
|---|---|---|
| `tests/test_epp_spar_inserts.py` `sized`, `_cases` (`test_epp_without_overload_is_unchanged` passes unchanged) | g1_epp_hand at the full gust; flight cases only | at its rating; gust cases loaded (`_overload` keeps the flight ratio) |
| `…::test_sleeve_runs_the_next_tube_through_and_credits_it_like_an_insert` | credit 0.288376 m, sleeve end 0.336376 m, step 0.547683 m | 0.294452, 0.342452, 0.604713 m (the rated wing is longer and deeper) |
| `…::test_sleeve_mass_books_the_continuous_tube_in_one_piece_and_no_step_overlap` | 5.8268246e-05 m³ | 6.043578525e-05 m³ |
| `…::test_epp_at_a_light_overload_keeps_the_lighter_insert_layout` | x1.02: 16x14 root with a 14x12 insert, 0.197095 kg | 18x16 root with a 16x14 insert, 0.194609 kg: the rated wing's foam admits 18 mm to 211.8 mm (was 154.8), so the 18 mm insert layout builds and is lightest; on the 16 mm root the insert layout (0.2047 kg) still beats the sleeve (0.2133 kg); the 18 mm sleeve cannot reach (230.3 mm needed) |
| `…::test_the_18mm_sleeve_at_the_gust_need_reports_its_foam_shortfall`, `…::test_epp_at_the_gust_need_refuses_naming_the_sleeve_shortfall` | reach 356.7 mm, foam 154.8 mm, root depth 19.0 mm | 363.1 mm, 211.8 mm, 19.6 mm |
| `…::test_the_sleeves_bond_refusal_names_the_sleeve` | 73.3 mm of bond | 73.4 mm |
| `…::test_epp_at_the_brief_overload_takes_the_16mm_root_with_an_insert` | 0.2034568 kg | 0.2111920 kg (16x14 + 14x12 insert unchanged) |
| `…::test_the_sleeve_wins_when_it_is_the_lighter_build` | the insert layout made heavier by bonding its root insert twice; sleeve 0.2063635 kg | three times: twice no longer lifts the 18 mm root's insert layout (0.2118 kg) over the 16 mm sleeve (0.2133 kg); the sleeve wins at 0.2132996 kg |
| `…::test_epp_refusal_carries_the_multiplier` | ×1.4839901 | ×1.4840611 |
| `tests/test_kit_spar_inserts.py` `EppInputs.settings`, `epp` (in 7ab49ad) | flight-only overload; full gust | over every case; at the rating |
| `tests/test_spar_insert_plan.py` `_cases_at` | flight (and hover) cases | plus `spar_gusts(inputs.torsion)`; the overloaded-g1 rows still pass |
| `tests/test_min_pod_width.py::test_sizing_model_stand_in_the_width_lets_the_epp_spar_carry_x1425_at_the_root_cap` | full gust; MTOW 2.4894 / 2.8215 kg | at the rating: the narrow pod still refuses, the 145.8 mm width builds (24x20 socket); MTOW 2.4950 / 2.8592 kg |
| `tests/test_wing_capacity_gate.py::test_the_plain_epp_refusal_at_a_blended_root_names_the_station_that_binds` | x1.425 stand-in at the full gust; y = 0.245 m | at the rating x1.425 builds (20x16 root, 24x20 socket); x1.5, the first factor probed that refuses, refuses as the test describes (20x16 root, no tube steps down at y = 0.246 m; inserts refused on bond length) |

Left for group (d) (saved g1 / g1_hand records): `test_spar_insert_plan::test_a_design_that_passes_gets_no_inserts`,
`…::test_lightest_root_uses_inserts_only_when_no_plain_root_passes`, the 5 `test_root_choice` rows (saved g1 with
constructed narrow stock), `test_wing_capacity_gate::test_the_kit_pod_search_forecasts_g1_hands_growth_unchanged_by_a_root_step`
and `test_kit_spar_inserts::test_a_kit_without_inserts_is_unchanged`.

### 2026-12-20: the gust rating's caveat (user ruling: keep the fast bisection, and say so)

Cause: `search_gust_rating` bisects the 0.1 m/s grid, and closing is not a single band in U (the light pusher builds at
11.3, 10.4 and 9.6 m/s, not at 11.4, 9.9 or 9.7: a pack or root step opens a second feasible band;
`task17-logs/monotone/FINDING.txt`). User ruling 2026-12-20: keep the bisection; every place that shows a rating says
it is one at which the kit builds, not necessarily the highest. One shared constant,
`gust_loads.GUST_RATING_CAVEAT` ("a gust rating at which the kit builds; the search does not guarantee it is the
highest that builds"), in `rating_warning` (gust-rating row in the report and Streamlit, the sizing summary, the
capacity gate, the run warnings), `structure_estimates` and `gust_flight_note` (also the API texts) and the critic's
`GUST_RATING_REASON`. The run warning no longer says "the largest gust"; the search's docstrings drop the monotone
claim and say it returns a closing rating. TDD: RED `task17-logs/caveat/red.log` (ImportError, no constant),
`red2.log` (constant only: 5 failed, 24 passed); GREEN `caveat/green3.log` (29 passed) and `green2.log` over the
rating-text consumers (275 passed; the only other failure is the recorded group (d) row
`test_wing_capacity_gate::test_the_kit_pod_search_forecasts_g1_hands_growth_unchanged_by_a_root_step`).

| test id / pin | old | new |
|---|---|---|
| `tests/test_gust_presenters.py::test_the_gust_rating_is_shown_plainly_as_a_limit_on_the_design` (Result) | "rated to 9.1 m/s gust, below STANAG 4703's 15.2 m/s" | the same + " (a gust rating at which the kit builds; the search does not guarantee it is the highest that builds)" |
| `tests/test_wing_gust_cases.py::test_g1_epp_hand_builds_its_kit_at_its_gust_rating` (sizing summary row) | "rated to 9.0 m/s gust, below STANAG 4703's 15.2 m/s" | the same + the caveat |
| `tests/test_gust_rating.py` `WARNING` | "rated to 11.3 m/s gust, below STANAG 4703's 15.2 m/s" | the same + the caveat |
| `tests/test_rated_gust_flight.py::test_the_rated_note_names_the_aircraft_as_the_one_flown_at_its_rating`, `::test_the_rating_warning_cites_the_aep83_edition_constant` | "…because the aircraft was {RATED_TEXT}; the"; "({AEP83_EDITION} UL5.3 at V_C;" | "…{RATED_TEXT} ({GUST_RATING_CAVEAT}); the"; ". {AEP83_EDITION} UL5.3 at V_C:" (the warning's sentence now ends after the caveat) |
| `tests/test_tail_gust_cases.py` `G1_EPP_HAND_RATING_MS` (coordinator ruling: it sized g1_epp_hand at 9.4 m/s as "its rating") | 9.4 | `G1_EPP_HAND_GUST_RATING_MS` (9.0, the product rating); the two EPP tests assert equalities, no value pinned, both pass (`caveat/tail-gust-9.0.log`: 21 passed; the one failure is the recorded Task 10 g1_hand row `test_g1_hand_resolves_its_kit_cycle_to_pass_one`, group (e)) |

### 2026-12-20, group (d): the saved kit records, the live g1/g1_hand kit rows, the goldens and the digest

Coordinator rulings (2026-12-20): the saved records under `tests/data/kit_designs/` are fixed test inputs and are
**not** regenerated (they are unchanged; saved g1 and saved g1_hand still build their kits through today's
`build_kit`, saved g2 and g2_vtail still refuse: `task17-logs/d/kit-records-probe.log`). Each failing row is either
(a) an expectation a plan mechanism moved, re-pinned, or (b) a premise the saved or live design can no longer meet,
re-premised onto real inputs that build. The live g1 and g1_hand kit rows opt into `lever_end_designs` (conftest),
sized at `reference_designs.LEVER_END_KNOBS`: g1 at root x1.06 (`task6-logs/lever-walk-g1.log`, group (a)), g1_hand
at AR 9.073724, root x1.00 (`task6-logs/fix1-lever-walk-g1_hand.log`, "Lever paths under the real gust cases";
`test_tail_gust_cases.G1_HAND_AR`); `DESIGN_KNOBS` is unchanged. Cause, unless a row says otherwise: the V_C wing
gust (Task 6) and its bonded inserts, overwrap and pin loads. Probes and runs: `task17-logs/d/`.

| test id / pin | kind | old | new |
|---|---|---|---|
| `test_as_built_ledger::test_every_kit_item_maps_once_and_sums_to_kit_mass[g1]`, `[g1_hand]`, `::test_gear_and_wiring_are_booked_under_their_keys`, `::test_ledger_rejects_a_bad_gear_or_wiring_mass` (3) | (b) | live g1 / g1_hand at the default knobs (kits refused) | `lever_end_designs` (`d/live-2.log`) |
| `test_avionics_placement::test_kit_openings_stay_clear_of_the_gps_mast_and_pitot[g1]` | (b) | live g1 at the defaults | `kit_placed_designs`: g1 at its lever end (g1_vtail unchanged) |
| `test_pin_holes::test_g1_pin_passes_at_its_chosen_station` | (b) + re-pin | default g1: bolt M3 at 37.5 %, 3 mm pin at 45 %, 11.252450677 x 0.45 / 0.075 N | lever-end g1: M3 at 47.5 %, 3 mm pin at 40 %, 67.45394108 N (`d/g1-pin-probe.log`) |
| `test_fabrication_kit::test_g1_builds_its_kit_again` | (b) | live g1 at the defaults (refused: no socket sleeves its insert roots at 56 N·m) | lever-end g1 (coordinator ruling 3: test-local, no `DESIGN_KNOBS` entry) |
| `test_fabrication_kit::test_saved_g2_kit_refuses_at_its_root_doubler`, `test_fabrication_structure::test_g2_packs_no_kit_and_says_why`, `test_aero_cad::test_balancing_hits_static_margin_without_collisions[g2]` | (a) | pin e/d 1.50, edge distance 9.8 mm | e/d 1.49, 9.7 mm (the R31 pin takes the V_C gust torque) |
| `test_fabrication_kit::test_g2_vtail_kit_refuses_at_its_root_doubler` → renamed `test_g2_vtail_kit_refuses_at_its_socket`; `test_aero_cad::test_g2_vtail_pusher_packs_no_kit_and_says_why` | (a) | WR-01 pin refusal, e/d 1.37 | refused first at the fuselage socket: no stock tube sleeves the 24 (or 28) mm insert root at 445 N·m |
| `test_fabrication_kit::test_boom_end_pusher_notes_the_motor_wiring`, `::test_folding_prop_note_follows_the_flag_for_a_tractor_too` | (a) | saved g1's kit notes `()` | the two insert bond notes (12x10 root to 148 mm, 10x8 step to 96 mm) (`d/saved-g1-kit-probe.log`) |
| `test_fabrication_kit::test_joins_describe_every_split` | (a) | saved g1: no joins (crutch 586.8 mm, K-51) | one join, "C-1a + C-1b: dovetail + doubler C-1-D1 at x = 0.409 m": the pod widens 165.9 → 180.9 mm for the 6-layer overwrap and the crutch (596.3 mm) exceeds the 590 mm bed |
| `test_fabrication_fittings::test_g1_crutch_fits_the_bed_whole` | (b) | saved g1, 0.5868 m | lever-end g1 (pod 165.5 mm), 0.5863 m, one piece (`d/crutch-probe.log`) |
| `test_fabrication_structure::test_kit_has_an_overwrap_and_its_mass_counts`, `::test_g1_g2_still_build_kits_with_positive_margin[g1]` | (a) | saved g1 overwrap 4 layers; pod 0.1658 m | 6 layers (the socket carries the gust's centreline moment); pod 0.1809 m |
| `test_fabrication_structure::test_plate_loads_are_the_wing_shear_and_the_limit_lift` | (a) | R27 shear = max(n_limit lift, hover) 389.898 N | the V_C up-gust n governs: max(gust n lift, hover) = 511.4992 N (the down load still n_limit) |
| `test_aero_cad::test_packed_kit_notes_the_folding_prop_when_the_clearance_needs_one` | (a) | g1_vtail notes: wiring, tail cone, folding prop | plus the two insert bond notes (14x12 root to 156 mm, 12x10 step to 99 mm) before the folding-prop note |
| `test_kit_quantities::test_g1_kit_lines_with_the_default_price_list` | (a) | 4 mm rod 0.264260 m x 4.31 = 1.13896 USD | 1.69205 USD: Task 10's tail flutter moves saved g1's htail spars 3 → 4 mm rod (2 x 173.6 mm) and its fin 4 mm rod → 6x4 (`d/g1-rod-probe.log`) |
| `test_overwrap_gap::test_the_kit_gate_reports_the_cause_of_its_refusal` | (a) | default loads build at 165.9 mm | refused there on the socket too; build at the kit pod (180.9 mm) |
| `test_fabrication_pod::test_kit_pod_widens_until_the_overwrap_fits_between_the_plates` | (b) | overwrap on `kit_spar_plan` (strength-lightest root) | on `stiffened_spar_plan` (the root the kit builds): saved g1_hand's 24x20 overwrap (135 mm) does not fit its 133 mm plates, so the kit takes 28x24 (`d/two-roots-probe.log`) |
| `test_lightest_stock::test_the_references_keep_their_wing_root[g1_vtail]`, `[g1_hand]` | (a) | g1_vtail 14x12 / 16x14; saved g1_hand 20x16 / 22x20 | 16x14 / 18x16; 28x24 / 32x28 |
| `test_lightest_stock::test_custom_stock_where_od_order_is_not_mass_order_builds_the_lighter_root` | (b), constructed-stock logic test (coordinator ruling) | saved g1 at 18.5 m/s on `NARROW_HEAVY_STOCK` through the build chain | `lightest_buildable` on the constructed 13 x 10.8 (52.4 mm², first in OD order) and 14 x 12 (52.0 mm²) roots: the lighter wins. No design builds a narrower-but-heavier root under the gust (`d/root-choice-probe*.log`, `d/root-choice-custom-probe.log`) |
| `test_spar_insert_plan::test_a_design_that_passes_gets_no_inserts`, `::test_lightest_root_uses_inserts_only_when_no_plain_root_passes`; `test_kit_spar_inserts::test_a_kit_without_inserts_is_unchanged` | (b) | saved g1 ("passes plain") | lever-end g1: a plain 16x14 root (`d/kit-records-probe.log`) |
| `test_root_choice::test_when_every_root_refuses_the_refusal_names_each`, `::test_the_wing_spar_choice_is_memoised`, `::test_a_lenient_ask_caches_its_strict_choice` | (b) | saved g1 at 18.5 m/s on `NARROW_HEAVY_STOCK` (builds no root: x1.10-1.13 at y = 0.104 m) | lever-end g1; the refusal leads with the 15x13 root's socket and names "16x14 mm: WM-R …" (`d/root-choice-probe.log`) |
| `test_root_choice::test_a_root_whose_wing_box_plates_refuse_gives_way_to_the_next`, `::test_a_root_whose_root_doubler_refuses_gives_way_to_the_next` | (b), injected-refusal stand-ins (coordinator ruling) | saved g1 on `NARROW_HEAVY_STOCK`, 14 → 13 mm | saved g1_hand on a pod 4 mm wider than its kit pod (238 mm), where 24x20 builds the kit through the whole chain and, with it refused, the spar choice (`stiffened_spar_plan`) selects 28x24 with no inserts; the probe did not then run `build_kit` on 28x24 at 238 mm (it does build the kit at the 234 mm kit pod); the refusal is injected on 24x20 only and the choice moves to 28x24 (`d/two-roots-probe.log`) |
| `test_wing_capacity_gate::test_the_kit_pod_search_forecasts_g1_hands_growth_unchanged_by_a_root_step` | (a) | saved g1_hand forecast 16.7 mm now and at x1.03 | 59.7 mm now and at x1.03; still no root step (`d/g1-hand-forecast-probe.log`) |
| D-box family: `test_dbox_ladder` (2), `test_fabrication_kit::test_dbox_covering_area_and_mass`, `::test_dbox_strip_spans_the_leading_edge_to_the_web_on_both_panels`, `test_fabrication_parts` (3 D-box rib rows), `test_fabrication_export` `bossed_kit` (the 3 build-sheet D-box rows) | (b), D-box stand-in (coordinator ruling, option 2) | saved g1_hand's (or the live g1_hand's) D-box wing | no reference wing needs a D-box under the gust: `stiffen_spar` adds one only when the bare spar fails aileron reversal, and the gust-sized roots pass bare (saved g1: inserts; saved g1_hand 28x24; g1_hand at its lever end 24x20; `d/live-1.log`). The D-box path is kept under test on saved g1_hand with `cad_helpers.DBOX_STAND_IN_SETTINGS` (carbon shear modulus x0.6, test-scoped): its bare spar fails reversal and the ladder's 2.5 mm sheet cures it (x0.4: too flexible even with 3 mm; a stock cut cannot do it: no sleeve then carries the 207 N·m socket moment; `d/dbox-standin-probe.log`). `test_dbox_ladder` keeps a real-design row: `test_g1_hand_needs_no_dbox_at_its_lever_end_under_the_gust` |
| `tests/data/golden/propulsion_matching/` (`scripts/regenerate_layout_golden.py` on the host; `g1/vsp_geometry.json`, `g2/vsp_geometry.json` in Docker): `g1/sizing.json`, `g1/layout.json`, `g1/kit.json`, `g1/vsp_geometry.json`, `g1_kit/kit.json`, `g2/sizing.json`, `g3/sizing.json` (`test_layout_golden` 6 rows) | golden | g1 kit-closed at the default knobs: MTOW 4.06178 kg, span 1.97743976 m, the tractor kit; g1_kit's kit without inserts; no `root_thickness_scale` / `service_ceiling_m` keys | g1 at the default knobs is the model estimate (its kit refused: no socket sleeves its 12/14 mm insert roots at 56 N·m): MTOW 4.27790 kg, span 2.0293644 m, `kit.json` the refusal; g1_kit's kit gains bonded root inserts; every sizing snapshot gains `root_thickness_scale` 1.0 and `service_ceiling_m` (Tasks 6e, 9); g1 params/jsbsim, g2 kit/params/jsbsim/vsp, g3 layout unchanged (`task17-logs/golden/regenerate-host.log`, `regenerate-docker-vsp.log`) |
| `tests/test_fpv_isolation.py` `FIXED_WING_GOLDEN_DIGEST` | digest | 5fb74f17…17e3 | 421e94ae…d805 (`golden/digest.log`); `tests/data/kit_designs` unchanged |
| `tests/data/g1_run_powertrain.json` (`test_fpv_isolation::test_fixed_wing_run_outputs_match_the_goldens`) | (a) | Li-ion 18650 2.5Ah 4S8P, Outrunner 2212-966KV, ESC 30A 4S | 2S16P, Outrunner 2212-1713KV, ESC 60A 2S: the run at the default knobs is g1's model estimate (4.27790 kg) and matches the golden's propulsion match (`golden/g1_run_powertrain_regen.py`, `g1-run-powertrain.log`) |
| `test_fabrication_kit::test_tractor_kit_unchanged_after_generalisation` | (a) | g1's kit snapshot has `parts` | g1's is `{"no_kit"}` (the refusal); g1_kit carries the tractor geometry |

Golden runs: host `test_layout_golden`, `test_fpv_isolation`, `test_fpv_golden` 25 passed, 2 skipped, then the
re-pinned powertrain 13 passed (`golden/host-golden.log`, `host-golden-2.log`); Docker `test_layout_golden` 16 passed
(`golden/docker-golden.log`). Group files: `d/live-2.log` 108 passed, `d/d-files-1.log` 268 passed (the 4 failures
fixed after it started), `d/d-files-2.log` 141 passed, `d/d-files-3.log` 287 passed (its one failure re-pinned,
`d/tractor-kit-2.log`). The full2 baseline (HEAD 4370a07, `task17-logs/full2/`): 4783 passed, 79 failed, 42 skipped,
no errors; every failure a recorded id.

### 2026-12-20, group (e): the remaining rows

Cause, unless a row says otherwise: the V_C wing gust (Task 6) and Task 7/10's gust- and flutter-sized tails. EPP
designs move to a gust rating at which their kit builds (Task 6 decision A), as in groups (b) and (c). Probes and runs:
`task17-logs/e/`.

| test id / pin | kind | old | new |
|---|---|---|---|
| `test_overwrap_pod_growth::test_the_overwrap_drives_g1_hands_default_pod`, `::test_the_growth_is_costed_in_pod_mass_and_cd0` | (a) | saved g1_hand pod 191.0 mm (174.3 mm without the overwrap's fit); growth 45 g | 234.0 mm (174.3 mm unchanged): 28x24 root under the gust; growth 162 g (1.54 x pi x 0.75 x 59.7 mm x 747.8 mm) (`e/pod-growth-probe.log`) |
| `test_overwrap_pod_growth::test_a_pod_the_overwrap_does_not_drive_has_none_of_its_growth`, `::test_no_growth_record_when_the_overwrap_does_not_drive_the_pod` | (b) | saved g1 (pod 165.9 mm, undriven) | under the gust the overwrap drives saved g1's pod (165.9 → 180.9 mm) and even the lever-end g1's (+0.8 mm); the undriven pod is g1_vtail's at root x1.06 (its group (a) lever end): 172.1 mm with and without the fit (`e/no-growth-probe.log`) |
| `test_overwrap_pod_growth::test_the_live_g1_hand_closes_with_its_overwrap_growth` | (b) | g1_hand closed at the default knobs | its kit is refused there (model estimate, no growth); closed at its lever end (AR 9.073724): kit cycle-resolved, pod 174.3 → 215.4 mm |
| `test_epp_sizing::test_wing_spar_is_the_smallest_stock_tube_passing_strength_and_stiffness`, `::test_wing_spar_mass_is_the_shared_selection_as_cut` | (a) | the "smaller tube fails strength" check on the flight case only; 24x20, both spars 0.91 kg (window 0.8-1.1) | the check loads the gust cases as the spar choice does (group (c) ruling); 28x24, 1.1108672 kg (`e/epp-sizing-probe.log`) |
| `test_epp_stiffness::test_epp_spar_returns_the_lightest_passing_spar` | (a) | 27x24 (custom) | 28x24 (notes, Task 6 table: "EPP lightest spar moves 27 -> 28 mm under the gust") |
| `test_explorer_kit_basis::test_the_case_closes_on_the_model_estimate_and_fails_as_built`, `::test_a_reference_failing_only_as_built_searches_its_levers_on_the_kit`, `::test_a_lever_bisects_against_kit_closed_feasibility` | (b), stand-in (coordinator ruling, option b) | g1_hand at the defaults: 6.932 kg model estimate, 7.001 kg kit-closed, ceiling 6.96 kg | under the gust no reference closes on the model estimate but fails as built (g1_hand's kit refused at the defaults: its closure ends on the 6.932 kg model estimate and closes; at its lever end kit and model differ by 0.8 g; g1's kit closes lighter than its model). `STAND_IN_KIT_EXTRA_KG` = 0.069 kg (the pre-gust gap; a stand-in figure) is booked on the real kit closure (`evaluator.size_as_built`), and the ceiling applied as sizing applies it (`hand_launch_limits`, `SizingDivergenceError`); the lever search and bisection run unchanged (`e/explorer-2.log`: 8 passed) |
| `test_matched_at_own_mass::test_a_lighter_tail_sizes_a_lighter_light_pusher`, `::test_the_od_first_variant_no_longer_reports_the_stale_design` | (b), stand-in (coordinator ruling) | lightest-first 3.2712 kg, OD-first 3.2938 kg (4P) | since Task 10 a gated EPP tail takes the first spar that closes its flutter requirement, the same tube in either order (3.540172 kg both, at the full gust and at 11.3 / 9.6 / 8.0 m/s; `e/tail-order-probe.log`); K-35's strength pick is tested with the tail's flutter gating off: 3.3287 / 3.6197 kg, OD-first 3P (Task 7's record: 3.29 → 3.62 kg, 3S3P) (`e/tail-order-unflagged-probe.log`) |
| `test_pod_search_mt11::test_mt11_epp_pod_builds_just_under_the_cap`, `::test_reported_payload_rail_grows_with_the_pod_until_the_kit_builds` | (b) + re-pin | the MT11 EPP variant at the full gust; pod 176.369 mm (the cap), refused 176.1 / builds 176.2 mm; rails [7.0, 7.4, 7.9] | at the full gust no pod up to the cap builds (overwrap 112 vs 83 mm, `e/mt11-probe.log`); at g1_epp_hand's 9.0 m/s rating K-52 holds again (no grid pod builds, the cap does; `e/mt11-rating-probe.log`): pod 176.386 mm, refused 176.2 / builds 176.3 mm, rails [6.9, 7.4, 7.9] (`e/mt11-rated-values.log`) |
| `test_root_blend` `epp_sized`, `epp_blended` (`::test_a_thicker_epp_root_extends_the_foam_reach_of_the_18mm_sleeve`, `::test_the_epp_foam_reach_of_the_18mm_sleeve_at_the_reference_scales`, `::test_the_root_drag_enters_cd0_times_the_finish_and_misc_factors`) | (b) + re-pin | g1_epp_hand at the full gust; reach 154.8 mm; [154.8, 237.3, 300.2] | at its 9.0 m/s rating (at the full gust the blended root also moves the spar and MTOW, so the drag row would not isolate the drag; at 9.0 the geometry is identical, `e/root-drag-probe.log`): reach 211.8 mm (group (c)'s figure); [211.8, 281.4, 335.1] (`e/root-blend-1.log`) |
| `test_root_blend_geometry::test_g1_joint_depth_admits_a_16mm_tube_at_1_06` | (a) | 15.3 mm | 15.18 mm: saved g1's kit pod widens 165.9 → 180.9 mm and the joint moves outboard |
| `test_root_blend_geometry::test_the_root_choice_checks_the_stiffness_on_the_blended_section` | (a) | SOFT thin-root sheet 3 mm; whole `WingStiffness` compared | 2.5 mm (the thin root is 14x12 with an insert under the gust; x1.06 still 2 mm, `e/soft-dbox-probe.log`); compared with `flutter` set aside: the choice carries Task 9's TN 4197 estimate there, `wing_stiffness` alone does not |
| `test_as_built_gate::test_hand_launched_kits_with_a_gearless_ledger_say_no_gear[raptor_epp_hand-…]` | (b) | the Raptor EPP hand launch sized at the full gust (does not size: no socket carries ~660 N·m) | sized at `RAPTOR_EPP_PUSHER_RATING_MS` (10.1 m/s, group (b)); the gate inputs unchanged |
| `test_tail_gust_cases::test_g1_hand_resolves_its_kit_cycle_to_pass_one` | (a) | pass 2 6.574 kg; as built 6.3588 kg; stall 8.59 m/s | 6.606 kg; 6.3894 kg; 8.61 m/s (Task 10's tail tubes; notes Task 10 table; `e/g1-hand-cycle-probe.log`) |
| `test_mesh_export::test_design_warnings_flag_a_missing_viewer_model` | fix (pre-existing since 6f2, recorded under Task 6) | the stand-in sizing lacks `overwrap_pod_growth` | it gains `overwrap_pod_growth=None`, `gust_rating_ms=None` |

Group files: `e/e-files-1.log` 63 passed, `e/e-files-2.log` 95 passed (its one failure fixed, `e/e-files-3.log` 44 passed),
`e/explorer-2.log` 8, `e/matched.log` 10, `e/mt11.log` 4 passed.

### 2026-12-20: final suites after groups (a)-(e)

Host, sharded (`task17-logs/full3/`, at 8b3be18): **4868 passed, 1 failed, 42 skipped, 0 errors**. The one failure,
`tests/test_epp_performance.py::test_epp_sizing_is_within_a_small_multiple_of_built_up_sizing`, is the wall-clock
guard (EPP sizing 7.34 s against 3 x 2.10 + 1 s with six shards and other sessions on the machine); it passes alone
(`final/epp-timing-isolated.log`) and passed in the full2 baseline. No recorded failure remains. Docker
(`final/docker-golden.log`): `test_layout_golden`, `test_fpv_isolation`, `test_fpv_golden` 28 passed. The FPV goldens
did not move.

### 2026-12-20, review fix round 1: the caveat where the rating is flown, the timing guard, the oversized test files

Cause (review I1, user ruling 2026-12-20 "every place that shows the rating carries `GUST_RATING_CAVEAT`"): the SITL
table's gust row (`gust_presenters.gust_summary_row`) and the gate sentence (`gate_text._flight_gust`) printed
`rated_flight_text` without the caveat. The caveat is added at both call sites as "({rated}; {caveat})" and not inside
`rated_flight_text`, because `gust_flight_note` already adds it after that text and would have doubled it. RED:
`task17-logs/fix1/red_caveat.log` (the new test `test_gust_rating::test_the_sitl_gust_row_and_the_gate_sentence_carry_the_caveat_when_the_rating_was_flown`
failed: row 'Result' lacked the caveat); GREEN `green_caveat1.log` / `green_caveat2.log`.

| test id / pin | old | new |
|---|---|---|
| `tests/test_rated_gust_flight.py::test_the_sitl_row_note_and_gate_sentence_say_the_rating_was_flown` (SITL row Result) | "9 of 9 passed ({RATED_TEXT})" | "9 of 9 passed ({RATED_TEXT}; {GUST_RATING_CAVEAT})" |
| same test (gate sentence, held) | "...through the gust and crosswind cases ({RATED_TEXT})." | "...cases ({RATED_TEXT}; {GUST_RATING_CAVEAT})." |
| same test (gate sentence, breached) | "...through the gust or crosswind ({RATED_TEXT}): vertical_gust." | "...crosswind ({RATED_TEXT}; {GUST_RATING_CAVEAT}): vertical_gust." |

No other pin moved (the full-gust flights print no rating text, so no caveat; asserted).

Timing guard (review I2): `tests/test_epp_performance.py::_timed_sizing` measures `time.process_time()` for both runs
(CPU seconds, so a loaded host cannot stretch the EPP run against the built-up run); `EPP_TIME_RATIO_MAX` and
`EPP_TIME_SLACK_S` unchanged. It passed 3 times alone and once with ten busy processes running (`fix1/timing_alone.log`,
`timing_loaded.log`).

Minors: K-32 (`test_dbox_ladder`): the old row's docstring claimed g1_hand takes the 3 mm sheet; at its lever end it
takes none (24x20 root, bare), so no real kit takes 3 mm. The docstring now says so and a labelled stand-in row
`test_g1_hand_3mm_dbox_kit_nests_and_exports` runs saved g1_hand with the carbon shear modulus x0.58
(`cad_helpers.DBOX_3MM_STAND_IN_SHEAR_MODULUS_FACTOR`; probe `fix1/k32_probe.log`: 0.59 gives 2.5 mm, 0.58 / 0.57 / 0.56
give 3 mm and nest and export; lower factors were not probed). `test_matched_at_own_mass._light_pusher`: the
stand-in now turns the flutter requirement off for the tail spar choice only (it wraps `spar_tube.epp_tail_spar` with
`require_flutter=False`, not a global `in_calibrated_range`); both pinned MTOWs unchanged (10 passed).
`test_root_choice`: the doubler row asserts 24x20 is chosen before the refusal is injected. The "both roots build through
the whole chain at 238 mm" wording (group (d), above, and the test comment) now matches `d/two-roots-probe.log`: at
238 mm 24x20 builds the kit; with it refused the spar choice selects 28x24, whose kit build at 238 mm was not run (it
builds the kit at the 234 mm kit pod). The Task 17 group (b) rating wording says the bisection returns a closing
rating, not the largest.

Test files split by theme as a pure move (same bodies; helpers in `tests/cad_helpers.py`, `tests/kit_helpers.py`,
fixtures in `tests/conftest.py`): `test_fabrication_kit.py` 851 -> 479 + `test_fabrication_kit_vtail.py` 334;
`test_aero_cad.py` 1385 -> 504 + `test_aero_cad_kit.py` 406 + `test_aero_cad_pusher.py` 448. 178 test ids identical
before and after (`fix1/collect_before.log`, `collect_after.log`, `ids_*.txt`); results `fix1/run_before.log`,
`run_after.log`.

Split proof: host `fix1/run_before.log` (HEAD: test_fabrication_kit + test_aero_cad) 165 passed, 13 skipped; `run_after.log`
(the five files) 165 passed, 13 skipped, the same 165 passed ids. Docker (the Docker-only OpenVSP rows,
`docker_before.log` / `docker_after.log`): 118 passed, 1 failed each; the one failure,
`test_aero_cad::test_e2e_vspaero_derivatives_are_physical[g1]` (a derivative sign assertion), fails identically at HEAD
before the split, so it is not caused by it. Importers of the moved helpers and the touched rows (`importers_run.log`):
348 passed, 3 skipped.


## Acceptance (Task 18, 2026-12-20)

Superseded by "Master merge: acceptance on the final merged tree" (end of these notes): the rows below are the
branch before the master merge (Custom 1.0 kg G1 payload).

Full agent runs in the Docker image, SITL on, gust cases on (`pipeline.run_sitl`: `SitlConfig(gust_cases=True,
gust_rating_ms=sizing.gust_rating_ms)`): `python -m src.main --spec FILE` with each `src/ui/examples.py` mission dumped
to JSON (`tests.reference_designs.CASES`). `--spec` runs use no LLM (`src/main.py` `_context`: `llm=None`); the provider
variables were passed by name only (`-e OPENROUTER_API_KEY -e ANTHROPIC_API_KEY -e ISR_FORGE_LLM_PROVIDER
-e ISR_FORGE_MODEL`). Logs and the per-run records: `.superpowers/sdd/2026-12-16-gust-flutter/task18-logs/runs/<key>/`
(`run.log`, `record.md`). "Recovery 6.00 s" means not settled inside the 6.0 s window (reported, never gated: user ruling
2026-12-19).

| Design | Run id | Status | Iter. | Sized / as-built MTOW | Gates that failed | Critic's moves |
|---|---|---|---|---|---|---|
| g1 (post-pod-fix, `runs/g1_podfix`) | 20261220T165015Z-g1-electric-fixed-wing | converged | 4 | 4.632 / 4.645 kg | iter. 0: wing_capacity; iter. 1: lift_to_drag, wing_capacity; iter. 2 and 3: wing_capacity | root ×1 → ×1.03; cd0_correction_area_m2 0 → 0.00239 (VSPAERO CD0 0.0259 vs sizing 0.0189), root ×1.03 → ×1.06; root ×1.09 tried, undone to ×1.06; SITL 9/9, L/D +6 % / +5 % |
| g1 (superseded by the row above: measured on the transient 203.7 mm pod, before the pod search compared the refusing check) | 20261220T114012Z-g1-electric-fixed-wing | converged | 1 | 4.649 / 4.661 kg | iter. 0: lift_to_drag, wing_capacity | cd0_correction_area_m2 0 → 0.0025 (VSPAERO CD0 0.0262 vs sizing 0.0189); root ×1 → ×1.03 |
| g1_vtail | 20261220T114012Z-g1-v-tail-pusher-fixed-wing | converged | 0 | 5.129 / 5.092 kg | none | none |
| g2_vtail | 20261220T114530Z-g2-v-tail-pusher-quadplane | converged | 0 | 27.619 / 27.579 kg | none | none (no kit: Group 3; flutter, structure not gated) |
| g3 | 20261220T114530Z-g3-hybrid-quadplane | not converged | 1 | 334.867 / 334.883 kg | lift_to_drag +29 % (band ±15 %) | tail_volume_h 0.5 → 0.4; reserve 0.10 → 0.15; then no fix (the known G3 high side, `tests/test_aero_cad.py` `LD_HIGH_SIDE_CASES`: parked-rotor drag VSPAERO does not see); SITL not flown |
| g1_hand | 20261220T114530Z-g1-hand-launched-fixed-wing | not converged | 2 | 5.983 / 6.384 kg | as_built_agreement: +6.7 % (±3 %), stall 8.61 m/s at 6.384 kg > 8.33 m/s hand-launch cap | AR 12 → 10.4 → 9.07 (wing_capacity); then no automatic fix; SITL not flown |
| g1_epp_hand (default cap 8) | 20261220T114012Z-g1-hand-launched-epp-fixed-win | not converged | 8 | did not size | pipeline (EPP wing does not close: socket / insertion at 8.6 kg) | root ×1.03 … ×1.15, pod width 0.148 m, AR 10.43; the iteration cap (8) came before the levers ended, so the gust-rating fallback never ran |
| g1_epp_hand (`--max-iterations 20`) | 20261220T115154Z-g1-hand-launched-epp-fixed-win | not converged | 10 | 3.796 / 4.065 kg (rated 9.0 m/s) | iter. 9 levers ended at 15.8 kg; iter. 10 as_built_agreement: +7.1 %, stall 8.62 m/s at 4.065 kg > 8.33 m/s cap | levers as above, then pod 0.182 m; iter. 9 levers put back and rated to 9.0 m/s; then no automatic fix; SM 0.090 (band 0.08–0.14, the SM gate acted before SITL); SITL not flown |

Structure (report "Gust loads and flutter"; kit designs only):

| Design | Wing gust n at V_C / V_Cmax | Tail panel loads (gust vs R35) | Flutter margins (1.22 V_D = 31.5 m/s TAS at 500 m) |
|---|---|---|---|
| g1 | 6.16 / 4.25 (U 15.2 / 7.6 m/s, K_g 0.71) | htail 13.7 N vs 12.4 (gust governs); vtail 23.2 vs 23.7 (R35) | wing 0.70 (advisory, AR 5.7); htail 1.17; vtail 1.40 |
| g1_vtail | 6.11 / 4.22 (K_g 0.70) | vtail_pair 25.0 N vs 27.2 (R35) | wing 0.85 (advisory, AR 5.7); vtail_pair 1.06 |
| g1_hand | 8.00 / 5.41 (K_g 0.38) | htail 49.2 vs 33.5 (gust); vtail 104.3 vs 48.6 (gust) | wing 1.13 (advisory, AR 4.4); htail 1.04; vtail 1.05 |
| g1_epp_hand (cap 20) | 6.03 / 4.17 (U 9.0 / 4.5 m/s rated, K_g 0.48) | vtail_pair 36.4 vs 29.8 (gust) | wing 0.88 (advisory, AR 5.8); vtail_pair 1.13 |

SITL gust cases (every flown design 9 of 9; bank limit ±45°, pitch ±20°; none stalled at the window end):

| Design (attempts, gain) | Plant | vertical_gust: bank, pitch, track/alt recovery | lateral_gust | crosswind |
|---|---|---|---|---|
| g1 (1, ×1.0) | nominal | 0.1°, -10.4..14.7°, 0.00/6.00 s | 5.6°, 2.0..6.5°, 6.00/3.36 s | 3.0°, 3.0..3.6°, 6.00/6.00 s |
| | hot | 0.1°, -6.4..14.1°, 6.00/6.00 s | 6.0°, 1.6..7.0°, 1.88/3.16 s | 2.8°, 3.0..3.5°, 6.00/6.00 s |
| | sluggish | 0.2°, -13.8..12.1°, 0.00/6.00 s | 5.2°, 1.6..6.3°, 6.00/6.00 s | 3.3°, 2.9..3.9°, 6.00/6.00 s |
| g1_vtail (2, ×1.333) | nominal | 0.1°, -7.9..13.8°, 6.00/6.00 s | 6.7°, 1.6..7.7°, 6.00/2.98 s | 3.4°, 2.9..3.7°, 6.00/6.00 s |
| | hot | 0.1°, -6.0..13.2°, 0.00/6.00 s | 6.7°, 1.9..7.4°, 5.46/2.50 s | 3.1°, 2.8..3.6°, 6.00/6.00 s |
| | sluggish | 0.1°, -13.0..11.5°, 6.00/6.00 s | 6.5°, 0.8..7.3°, 6.00/2.74 s | 3.8°, 2.8..4.0°, 6.00/6.00 s |
| g2_vtail (1, ×1.0) | nominal | 0.2°, -4.1..12.0°, 6.00/6.00 s | 6.7°, 1.3..7.5°, 6.00/3.15 s | 3.7°, 3.4..4.2°, 6.00/6.00 s |
| | hot | 0.2°, -2.1..11.3°, 6.00/5.55 s | 7.0°, 1.1..7.6°, 6.00/1.83 s | 3.3°, 3.3..4.1°, 6.00/6.00 s |
| | sluggish | 0.2°, -8.4..13.0°, 6.00/6.00 s | 6.3°, 1.7..7.2°, 6.00/3.03 s | 4.0°, 3.4..4.4°, 6.00/6.00 s |

Conditional STOP (plan Step 4): not triggered. No design failed the gust cases; under the user's safety-only ruling
(2026-12-19) recovery time is reported, never gated, so a recovery-only failure cannot occur. Most recoveries exceed the
3.0 s reference (table above).

The g1_hand stall (ledger, Task 7 fix round 1): the agent loop does not handle it. After the capacity walk to AR 9.07 the
as-built gate fails on the stall cap (8.61 m/s) and the critic has no lever for it, so the run stops not converged. The
rated EPP design ends the same way (8.62 m/s).

The Docker-only `tests/test_aero_cad.py::test_e2e_vspaero_derivatives_are_physical[g1]` (carried from Task 17): the
assertion that fails is the L/D band, not a derivative sign (deviations -0.1655 cruise, -0.1520 loiter, band ±0.15).
It passes at the branch base 75a2c87 (3 passed, `task18-logs/derivatives_base.log`). Sizing is identical at both (MTOW
4.2779 kg, CD0 0.018901); VSPAERO's CD0 moves 0.024253 → 0.026198 (`ld_probe_*.log`), all from the fuselage: wetted area
0.3854 → 0.4847 m² at the same length, pod 163.8 → 203.7 mm (`cd0_probe_*.log`). Mechanism (`trail_probe_head.log`):
under the V_C gust g1 at default knobs has a 12/14 mm root with bonded inserts whose socket refuses at every pod from
139.8 mm (56 N·m); `kit_pod._kit_gate_diameter_m` then keeps "the smallest pod refused only by the check that still
refuses at the last step", comparing refusals as text (`refusal_kind`). The last step (203.7 mm) carries the
multi-root wrapper "(the 12x10 mm root; the other roots tried were refused too: …)" the earlier steps do not, so the
same socket check counts as a different refusal and the near-cap pod is kept. That rule and wrapper are on master
(6dda1db); this branch's gust loads are what make g1-default reach it. At the lever end (root ×1.06) the kit builds on
165.5 mm and the deviation is -0.1409 / -0.1315 (inside the band). The same wide pod is what g1's full run measured at
iteration 0 (VSPAERO CD0 0.0262) and booked as a CD0 correction of +0.0067 that stayed after the kit returned.
Not fixed here (product pod rule, a choice for the user); the test stays failing with this cause recorded.

### 2026-12-20, Task 18 pod rule (coordinator ruling, option c)

Fix: `kit_pod.refusal_kind` compares the refusing check, not the message: a refusal of every root
(`tubes.all_refused`) is its lead check alone, cut at `tubes.OTHER_ROOTS_REFUSED` (the wording is defined once, in
tubes.py). RED (`task18-logs/pod-rule-red.log`): the wrapper split one socket kind in two and the stubbed search kept
the near-cap pod 0.1457 m instead of a pod within one step of 0.11 m; GREEN 12 passed (`pod-rule-green.log`).

| Row | Old | New | Cause |
|---|---|---|---|
| `test_layout_golden.py::test_reference_outputs_unchanged[g1-kit]`, `test_fabrication_kit_vtail.py::test_tractor_kit_unchanged_after_generalisation[g1]` (golden `g1/kit.json` `no_kit`) | "…the 12 mm spar tube … (the 12x10 mm root; the other roots tried were refused too: 14x12 mm: …)" read on the 203.7 mm pod | "no stock tube can sleeve the 14 mm spar tube as a fuselage socket and carry the 56 N·m centreline moment (the 14 mm root carries bonded inserts)" read on the 139.8 mm pod | pod rule; regenerated with `scripts/regenerate_layout_golden.py` on the host and in Docker: only this line moved, `vsp_geometry` unchanged (`golden-regen-*.log`) |
| `test_fabrication_kit_vtail.py::test_g2_vtail_kit_refuses_at_its_socket`, `test_aero_cad_pusher.py::test_g2_vtail_pusher_packs_no_kit_and_says_why` (`cad_helpers.G2_VTAIL_SOCKET_REFUSAL`) | the 24x20 lead (445 N·m) with the 28x24 wrapper | "no stock tube can sleeve the 28 mm spar tube as a fuselage socket and carry the 445 N·m centreline moment (the 28 mm root carries bonded inserts)" | pod rule: the pod settles where the socket check starts, where only the 28x24 root is tried |
| `test_fpv_isolation.py::test_fixed_wing_golden_files_unchanged` (`FIXED_WING_GOLDEN_DIGEST`) | 421e94ae…d805 | 8be11e89…74fb | the golden `g1/kit.json` line above (`task18-logs/digest.log`) |

Test re-premises (coordinator ruling; each is still an exact assertion):

| Row | Was | Now | Cause |
|---|---|---|---|
| `test_aero_cad.py` `built` fixture (the three g1 e2e rows, incl. `test_e2e_vspaero_derivatives_are_physical[g1]`) | g1 at default knobs (no kit; L/D -0.1655 / -0.1520) | g1 at `LEVER_END_KNOBS` (root x1.06, kit builds) | Task 18 root cause above; Docker 56 passed (`docker2/test_aero_cad.log`) |
| `test_cost_references.py::test_g1_kits_price_their_airframe[g1]` | default knobs: "no kit: airframe not priced" | lever-end knobs through a test seam on `pipeline.size_as_built` / `cad_resize` (`run_design` passes no knobs) | g1 has no kit at default knobs under the V_C gust |
| `test_cost_references.py::test_g1_kits_price_their_airframe[g1_epp_hand]` | full gust: `NeitherPowertrainError` at 3.2 kg | `DESIGN_KNOBS` rating 9.0 m/s, same seam | the EPP sizes only at its rating; Docker 23 passed (`docker2/test_cost_references.log`) |
| `test_cad_rerun_docker.py::test_a_forced_resize_past_the_group_2_line_...` | default knobs: `structure_source` 'model estimate' | lever-end g1 (`CASE_KNOBS`) | g1 has no kit at default knobs |
| `test_cad_rerun_docker.py::test_a_rerun_that_loses_the_kit_keeps_the_first_cad` | full gust: does not size | rating 9.0; first closure relabelled a plain kit (`_as_plain_kit`) | it closes cycle-resolved at its rating, and K-60 skips a cycle-resolved re-run |
| `test_cad_rerun_docker.py::test_a_forced_rerun_is_kept_with_the_resized_design` (g1_vtail, misfiled as g1 in the first Task 18 report) | `cad_reruns` 0 ≠ 1; re-sized `structure_source == "kit"` | host relabelled a plain kit; re-sized label pinned to "kit (cycle-resolved; model breakdown)" | g1_vtail closes cycle-resolved under the V_C gust (`vtail-source-probe.log`: 5.1286 kg, 5 passes); Docker 4 passed (`docker2/test_cad_rerun_docker.log`) |

g1's full agent run after the fix (`runs/g1_podfix`, 20261220T165015Z-g1-electric-fixed-wing): converged after 4
iterations, 4.632 kg sized / 4.645 kg as built, SITL 9/9, L/D +6 % / +5 %. Iteration 0 (default root) now packs on the
139.8 mm pod and passes L/D; the kit is still refused (socket), so the critic steps the root. At root x1.03 the kit is
still refused and the search settles at 197.8 mm ("from 0.198 m it is refused only by" the socket: narrower pods are
refused by another check, which the wider pod cures, as the rule intends). The CD0 correction is measured there:
`cd0_correction_area_m2` 0.00239 (+0.0064 CD0; VSPAERO 0.0259 vs sizing 0.0189), was 0.0025 (+0.0067) on the 203.7 mm
pod. Root x1.09 was tried and undone; the kit builds at root x1.06 on 176.0 mm and the correction stays.

### 2026-12-20, Task 18: what a not-converged hand-launch run says (user ruling: report, no new lever)

Before, the gate detail (and the critic sentence, `gate_text`, the API's gate rows and NON-CONVERGENCE, all of which
quote it) said only "the wing stalls at 8.61 m/s at the as-built 6.384 kg (sized 8.33 m/s at 5.983 kg), above the 8.33
m/s hand-launch stall cap": no cause and no way on. The EPP run stopped at the default 8 iterations said nothing about
its gust rating. Text-only changes, tests first (`task18-logs/wording-red.log`, `wording-green.log`):
- `as_built.limits._stall` (hand-launch cap only): "the as-built structure (sized for the gust cases) makes it heavier
  than sized: it stalls at X m/s at the as-built M kg (sized …), above the Y m/s hand-launch stall cap; to throw it, give
  it a bigger wing or a lighter payload (re-run with the change)". The figures are the run's own. Final-review fix: "a
  lower gust rating" was dropped (the rating is rule-only, `knobs.py`: no user path sets it) and the cause claim softened
  (the excess can come from other ledger items too). Test: the
  real g1_hand lever-end closure (`test_tail_gust_cases.py::test_g1_hand_stall_failure_says_why_and_what_to_change`).
- `nodes.non_convergence_note`: when the iteration cap ends a run while the wing-capacity levers are still moving (no
  gust-rating search yet), it adds "The run hit its iteration limit (N) while the wing-capacity levers were still
  moving, so it never reached the search for a gust rating at which the kit builds; re-run from the command line
  with more iterations (--max-iterations) to let the levers finish and that search run (the app always uses 8, the
  `MAX_ITERATIONS` default)". Test: the EPP default-limit run's critic trace
  (`tests/test_iteration_limit_note.py`). The default limit (8) is unchanged.

### 2026-12-21, Task 18: a non-watertight OML is an infeasible station (coordinator ruling, option a)

The pod rule narrowed the Docker test's hand-launched g1 pod 221.9 → 182.1 mm (`task18-logs/hand-g1-pod-probe.log`).
At 182.1 mm OpenVSP's trimmed STEP has no solid at wing station 0.250 only ("STEP cutout lies in no face of surface 7";
every other station, and every station at 221.9 mm, is watertight: `oml-station-probe.log`). The balance search booked
only packing, avionics and wiring refusals as infeasible stations, so this `CADPackingError` aborted the whole build
(`test_sitl_validation.py::test_hand_launched_g1_passes_sitl` failed). Fix: `cad_packer.OmlNotWatertightError`
(a `CADPackingError`) is raised where the trimmed STEP has no solid; `build._Search.evaluate` books it as an infeasible
station and `_infeasibility` names it ("the OpenVSP OML is not watertight") when every station fails. No geometry
change. RED (`oml-red.log`): the stubbed leaky station aborted the search; GREEN 9 passed (`oml-green.log`). Docker
(`hand-g1-green.log`): station 0.300 refused (GPS mast), 0.250 booked not watertight, first balanced 0.350 (SM 0.110),
kept as the kit-less design's station; 1 passed.

The drag correction's reason now names the pod it was measured on (coordinator ruling: accepted as conservative, the
loop measures the design it built): "VSPAERO CD0 x vs sizing y on the N mm pod as packed" (`critic_node.packed_pod_m`,
the CAD's `fuselage_diameter_m`), shown in the critic iterations table. RED `pod-reason-red.log`, GREEN 37 passed
(`pod-reason-green.log`). For g1's run (`runs/g1_podfix`) that pod is 197.8 mm.


## Master merge (2026-12-21): origin/master (payload placement, PR #2) into the branch

`git merge origin/master` at 22b3b05 (master 677add9: payload placement Phase A and Task 11c, web UI Phase 2). 36
files conflicted; each was resolved keeping both sides (`merge-report.md` in the sdd folder lists them). Logs and probes:
`.superpowers/sdd/2026-12-16-gust-flutter/merge-logs/`. The Dockerfile and the Python dependencies did not change
(master only added web paths to `.dockerignore`), so the image was not rebuilt.

What moved, and why, in three mechanisms:
- **The Raptor references (Task 11c).** Master's G1 references carry the 0.64 kg NextVision Raptor, and saved g1 and
  saved g1_hand are Raptor records (the old ones kept as g1_custom / g1_hand_custom). Under the branch's V_C gust the
  Raptor g1 builds no kit at the default knobs (its wing spar is refused, "no stock tube fits the wing at y = 0.150 m";
  model estimate 3.20832 kg on a flown 125.5 mm pod) and resolves a kit/no-kit cycle at its x1.06 lever end
  (3.18116 kg); g1_vtail settles on its kit at the defaults (3.7713 kg); g1_hand at its AR 9.073724 lever end resolves
  its cycle at 4.4168 kg. Saved g1 (3.06 kg) is refused at x1.00 and x1.03 and builds at x1.06, so the kit fixtures run
  it there (`reference_designs.saved_g1_at_its_lever_end`); test families calibrated on the old records run on
  g1_custom / g1_hand_custom, as master did for its own calibrated tests.
- **Payload placement's pods.** Internal payloads sit in the pod (longer pods) and the kit-pod search starts from a pod
  that houses them; a no-kit design flies the pod it needs (`closure._fly_needed_pod`).
- **Both texts at once.** Master's WR-01 fallback wording with the branch's gust e/d; the payload-pod and overwrap-pod
  sentences now split one chain of pods (checklist 3 below).

No figure below is hand-set: each is the real code's on the merged tree (or a hand check of it, marked).

| test id / pin | kind | old | new | cause |
|---|---|---|---|---|
| `test_belly_window::test_no_window_for_rf_or_external_payloads[Mini SAR]`, `[SIYI ZT30]` | (b) | saved g1 (Raptor record) with the payload | saved g1_hand (as the windowed tests): saved g1's wing is refused under the V_C gust with these payloads, "no stock tube fits the wing at y = 0.510 m" (`full1/shard_ae.log`) | master merge: master's saved g1 record (Task 11c) meets the branch's gust loads |
| conftest `kit_designs["g1"]` (every saved-g1 kit row: `g1_kit`, `g1_kit_inputs`, `kit_designs["g1"]`) | (b) family re-premise | saved g1 at its record's root (x1.00) | saved g1 at root x1.06 (`saved_g1_at_its_lever_end`, `LEVER_END_KNOBS`): master's saved g1 is the 3.06 kg Raptor record, whose wing the V_C gust refuses at x1.00 and x1.03 ("no stock tube fits the wing at y = 0.510 m"); x1.06 builds (12x10 root; `saved-kits-probe.log`) | master merge: Task 11c's saved g1 under the branch's gust loads |
| D-box stand-ins (`dbox_stand_in_kit_inputs`, `dbox_3mm_stand_in_kit_inputs`, their tests in test_dbox_ladder, test_fabrication_kit, test_fabrication_export, test_fabrication_parts) | (b) | saved g1_hand | saved g1_hand_custom (`dbox_stand_in_designs`): the shear factors 0.6 / 0.58 were calibrated on that record when it was saved g1_hand; on the Raptor g1_hand they leave no root ("aileron reversal at 28.8 m/s ... even with the 3 mm D-box"); 32 passed (`dbox-family.log`) | master merge: Task 11c moved saved g1_hand to the Raptor and kept the old record as g1_hand_custom |
| `docs/research/2026-12-02-g1-cost-worked-example.md` (`test_g1_worked_example_matches_the_estimate`) | hand check | Raptor g1 at the default knobs, kit-closed 3.2408 kg, 3S5P 21700: $7,412.10 - $20,053.03, 5 not priced | Raptor g1 at root x1.06, kit (cycle-resolved) 3.1812 kg, 3S8P 18650 2.5Ah: cells 24 x 3.49 x 0.75 = 62.82 / 24 x 5.99 x 1.25 = 179.70 (two comparables, widened); wires 0.529 / 1.041 / 13.34 m (same units bought); $7,370.07 - $20,112.88, 5 not priced (`cost-probe.log`) | master merge: Task 11c's Raptor G1 under the branch's gust (no kit at the defaults) |
| `test_as_built_closure::test_g1_settles_on_its_kit` (g1 at root x1.06) | (a) | kit, 4 passes, 4.0919 kg, pod 164.7 mm, no cycle note (branch); master: kit at x1.00, 3.24084 kg, pod 154.5 mm | kit (cycle-resolved; model breakdown), 4 passes, 3.18116 kg, pod 162.4 mm, a "cycle resolved" note (`probe-refs.log`) | master merge: the Raptor G1 (Task 11c) at the branch's lever end |
| `test_as_built_closure::test_kit_refusal_is_no_kit_not_an_exception` | (a) | "...no stock tube fits the wing at y = 0.166 m" (branch) | "...no stock tube fits the wing at y = " (master's prefix; the station moves with the design) | master merge: G1_KIT_REFUSED on the Raptor |
| `test_ui_requirements` `G1_VTAIL_REFERENCE_MTOW_KG` | (a) | 5.1286 (branch); master 3.6769 | 3.7713 (`probe-refs.log`: kit, 5 passes, 3.77133 kg) | master merge: the Raptor V-tail example (Task 11c) under the V_C gust |
| src/ui/presenters.py (UI line limit, `test_final_fix_wave::test_every_ui_module_is_under_the_ui_line_limit`) | fix | 416 lines after the merge (>= 400) | 399: master's payload sheet rules (`SENSOR_DROPPED_NOTE`, `dropped_sensor_note`, the custom-sheet test, `PAYLOAD_CAPTION`) moved unchanged to `src/ui/payload_form.py`, re-exported | master merge: both sides grew presenters |
| `test_lightest_stock::test_the_references_keep_their_wing_root[g1]`, `[g1_vtail]`, `[g1_hand]` | (a) | branch: g1 14x12 / 16x14, g1_vtail 16x14 / 18x16, g1_hand 28x24 / 32x28; master: 12x10 / 14x12, 12x10 / 14x12, 18x16 / 20x18 | 12x10 / 14x12 (saved g1 at x1.06), 14x12 / 16x14, 24x20 / 28x24 (`rerun1`) | master merge: the Raptor references (Task 11c) under the V_C gust |
| G2 refusal strings (`cad_helpers.G2_BALANCED_REFUSAL`, `test_fabrication_kit.G2_PIN_REFUSAL`, `test_fabrication_structure`) | (a) | branch: "(M3 to M5 at ...)" e/d 1.49, 9.7 mm; master: "(M3 to M5, then M2.5 at ...)" e/d 1.50, 9.8 mm, "; the 2 mm fallback pin rod was tried too" | master's wording with the branch's e/d 1.49, 9.7 mm (`rerun1`) | master merge: Task 11c's WR-01 fallbacks and the gust's R31 pin load together |
| `test_foam_parts` `G1_EPP_NOSE_M3`, `G1_EPP_PAD_M3` (`test_external_gimbal_blocks_are_unchanged`) | (a) | 0.0008222348270955964, 0.00039758034241940243 (master, at 058a746) | 0.0007119026360631321, 0.0003761718851242944: the test's own recipe on the merged tree (`epp-blocks-probe.log`); 058a746 has no gust code | master merge: the gust cases move G1_EPP_HAND's sizing (Task 6) |
| `test_fabrication_kit::test_joins_describe_every_split` | (a) | branch "... C-1-D1 at x = 0.409 m"; master `g1_kit.joins` non-empty | "C-1a + C-1b: dovetail + doubler C-1-D1 at x = 0.398 m" (`g1-kits-probe.log`) | master merge: saved g1 = Raptor record at root x1.06 |
| `test_fabrication_kit::test_pins_run_from_the_plate_to_past_the_root_doubler`, `test_fabrication_parts::test_root_rib_is_a_3mm_doubler_with_pin_hole` | (a) | branch 3 mm at 45 %; master 2 mm at 50 % | 2 mm fallback rod at 60 %, behind an M2.5 at 45 % (`g1-kits-probe.log`) | same |
| `test_fabrication_structure::test_kit_has_an_overwrap_and_its_mass_counts`, `::test_g1_g2_still_build_kits_with_positive_margin[g1]` | (a) | 6 layers; pod 0.1809 m | 5 layers; pod 0.1650 m | same |
| `test_fabrication_structure::test_kit_spar_plan_sizes_the_pin_for_the_root_torque` | (a) formula | torque = max(hover, flight) (master moved the test to saved g1_hand) | + the gust torques at the joint (`torsion.gusts`): under the branch's R31 the pin takes them, and they govern on g1_hand (46.58 N vs 25.16 N without) | master merge: master's re-premise onto g1_hand meets the branch's gust pin load |
| `test_kit_quantities::test_g1_kit_lines_with_the_default_price_list` (4 mm rod) | (a) | branch 1.6920549801610285; master 0.32880481060116334 x 4.31 | 2.170261876709538 (0.503541 m x 4.31) | master merge: saved g1 = Raptor at x1.06 with the gust/flutter tails |
| `test_fabrication_kit_vtail.SAVED_G1_INSERT_NOTES` (2 rows) | (a) | root 12x10 to 148 mm + step 10x8 to 96 mm | one pair: 8x6 to 72 mm at the step at y = 176 mm | master merge: saved g1 = Raptor at x1.06 |
| `test_aero_cad_pusher.G1_VTAIL_INSERT_NOTES` | (a) | root 14x12 to 156 mm + step 12x10 to 99 mm | one pair: 10x8 to 141 mm at the step at y = 96 mm | master merge: g1_vtail on the Raptor under the gust |
| `test_pin_holes` `G1_BOLT`, `G1_PIN` (lever-end live g1) | (a) | branch M3 @ 47.5 %, 3 mm @ 40 %, 67.454 N; master (default knobs) M2.5 @ 42.5 %, 2 mm @ 55 %, 29.946 N | M2.5 @ 47.5 %, 3 mm @ 40 %, 49.6111543374734 N (`g1-kits-probe.log`) | master merge: the Raptor g1 at its lever end |
| `tests/data/golden/propulsion_matching/` (`scripts/regenerate_layout_golden.py` on the host, then in Docker for `vsp_geometry`) | golden | branch: g1 model estimate 4.27790 kg, 2S (no kit, Custom payload); g1_kit a tractor kit; master: g1 kit-closed 3.24084 kg on the Raptor, 3S, built pod 154.5 mm; g1_kit its refusal | g1 the Raptor model estimate 3.20832 kg, 3S, flown pod 125.5 mm (master's `_fly_needed_pod`), kit.json the refusal "no stock tube fits the wing at y = 0.150 m (the bonded insert in the 10 mm tube needs 33.0 mm of bond; 30.0 mm is available)"; g1 params/jsbsim equal master's; g1_kit a tractor kit at root x1.09 (`reference_designs.KIT_VARIANT_KNOBS`: refused at x1.00-x1.06, `g1-kit-variant-probe.log`); g2/g3 sizing equal master's plus the branch's `root_thickness_scale` / `service_ceiling_m` keys; g2/g3 layout, g2 vsp equal master's (`golden-regen-host.log`, `golden-regen-docker.log`) | master merge: Task 11c's Raptor G1 and the needed-pod flight under the V_C gust |
| `test_fabrication_tail::test_weak_stock_makes_the_tail_spar_unavailable_naming_surface_and_station` | (a) | refused first at the horizontal tail ("... at y = ...") | refused at the fin: "tail spar: no stock tube or rod carries the fin load (12.6 N·m) within its 34.4 mm root depth at height = 0.136 m"; the 6x4 tube carries the htail at 5.01 N·m (was 6.05 N·m on the branch, refused; fin 14.59 -> 12.60 N·m, its root at height 0.111 -> 0.136 m): saved g2's pod is longer on the merged tree (1.490 -> 1.615 m, same 322 mm diameter), so the tail roots sit further aft and start further out (`tail-weak-probe.log`, `tail-weak-probe-sides.log`) | master merge: payload placement houses saved g2's payload inside the pod |
| `test_flutter_choice` `g1` fixture (6 rows) | (b) | saved g1 | saved g1_custom (the old saved g1 record the family was calibrated on): the Raptor record at root x1.06 already takes a 1.5 mm D-box, so the "takes the D-box first" row has no bare wing; 21 passed | master merge: Task 11c moved saved g1 to the Raptor |
| `tests/test_fpv_isolation.py` `FIXED_WING_GOLDEN_DIGEST` | digest | branch 8be11e89…74fb; master 98d3e875…5ce9 | cf3e5c5b…bb12 (`digest.log`) | master merge: the regenerated goldens and master's saved kit records |
| `tests/data/g1_run_powertrain.json` (`test_fixed_wing_run_outputs_match_the_goldens`) | (a) | branch 2S16P, 2212-1713KV, ESC 60A 2S; master Li-ion 21700 power 4.2Ah 3S5P (226.5 Wh, 1.133 kg) | Li-ion 18650 high-drain 2.5Ah 3S8P (216.0 Wh, 1.081 kg), Outrunner 2212-1288KV, ESC 30A 3S: the run at the default knobs is the Raptor g1's model estimate (`g1_run_powertrain_regen.py`, `g1-run-powertrain.log`) | master merge: the Raptor G1 with no kit under the gust |
| `test_parse_note_fields::test_every_note_parsing_can_write_maps_to_its_fields` ("no catalog match" case) | fix (pre-existing on master: fails at origin/master with a KeyError, `sensor-red-on-master.log`) | an unknown stated sensor ("no_such_sensor") | a 46 kg payload, above the heaviest class (45 kg): since payload placement a stated sensor is validated, so an unknown one is a clarification; `matcher._class_tiers` now raises ComponentNotFoundError for a sensor type the catalogue does not know (was KeyError in `custom_mount`); new `test_an_unknown_sensor_type_is_a_clarification_not_a_crash` (RED `sensor-red.log`, GREEN `sensor-green.log`) | master's web UI Phase 2 test x payload placement (both on master) |
| `test_payload_pod_closure::test_a_kit_design_is_untouched` | (b) | G1_ELECTRIC_FW at the defaults (kit) | G1_VTAIL_PUSHER_FW at the defaults (kit, 3.7713 kg): the Raptor g1 builds no kit there under the gust | master merge |
| `test_kit_spar_inserts` `g1_plain` (a kit without inserts) | (b) | live g1 at root x1.06 (plain 16x14) | saved g1 (Raptor record) at root x1.09 (`PLAIN_ROOT_SCALE`; 12x10, no insert): the Raptor g1 at x1.06 takes inserts, live and saved (`saved-kits-probe.log`) | master merge |
| `test_kit_spar_inserts`, `test_spar_insert_plan`, `test_root_blend_geometry`, `test_overwrap_pod_growth` saved-g1 rows | (b) | saved g1 | saved g1_custom (the old saved g1 record these were calibrated on; the Raptor record's wing is refused at its own root) | master merge |
| `test_reference_agreement::test_a_settled_reference_is_sized_on_its_own_kit[g1]` | (b) | g1 at root x1.06 settles on its kit | dropped from SETTLED_KIT_CASES (as Task 17 dropped g1_hand and g1_epp_hand): the Raptor g1 at x1.06 closes cycle-resolved; g1_vtail stays | master merge |
| `web/src/test/fixtures/schema.json` (`test_web_fixtures::test_web_fixtures_match_the_api`) | fixture | master's schema (epoxy_lap_shear_pa 15000000.0) | 6894757.0 and the branch's description ("sizes the overwrap lap (the insert and sleeve bonds keep the default)"), `python -m scripts.dump_web_fixtures` (the ledger's carry: regenerate the API fixtures after the gust merge); no web test reads the value | master merge: gust-flutter Task 6c2 (DP460 lap row) meets master's web fixtures |
| `test_overwrap_pod_growth` (g1_hand rows on g1_hand_custom; n 6.3 rows on g1_custom; the undriven row) | (a)+(b) | g1_hand 234.0 / 174.3 mm, growth 162 g (59.7 mm x 747.8 mm); g1 n 6.3 165.9 -> 182.7 mm, 45 g (x 731.4 mm); undriven g1_vtail at x1.06 172.1 mm | g1_hand_custom 234.0 / 203.0 mm, 119 g (31.0 mm x 1056.9 mm); g1_custom n 6.3 165.9 -> 182.3 mm, 62 g (x 1040.5 mm); undriven: g1 at root x1.09, 153.8 mm both ways (on the Raptor the overwrap drives g1_vtail's pod, 159.2 -> 163.2 mm) (`undriven-probe.log`, `growth-lengths.log`) | master merge: checklist 2 in action: the pod without the overwrap's fit starts from payload placement's payload-inclusive start and the old records' pods house their payload |
| `test_wing_gust_cases` `EXPECTED_KITS`; `g1` fixture | (a); (b) | g1 at x1.06 plain 16x14 ... (18,16); g1_vtail 16x14+14x12 insert, 14x12+12x10, (20,16); fixture saved g1 | g1 at x1.06 (cycle-resolved): 12x10+10x8 insert, 10x8+8x6 insert, 8x6, 6x4, 4x0, socket 14x12; g1_vtail: 14x12, 12x10+10x8 insert, 10x8, 8x6, 6x4, 4x0, socket 16x14 (`expected-kits-probe.log`); fixture saved g1_custom | master merge: the Raptor references under the gust |
| `test_root_choice` fixtures (`g1_kit`, `lever_end_g1`, `two_root_g1_hand`) | (b) | g1_kit variant at x1.00; live g1 (Custom) at x1.06; saved g1_hand at 238 mm | g1_kit at `KIT_VARIANT_KNOBS` (x1.09); `G1_CUSTOM_PAYLOAD` at x1.06 (the live g1 the stand-ins were set on flew that payload); saved g1_hand_custom at 238 mm; all 12 rows pass unchanged (`root-choice.log`) | master merge |
| `test_wing_capacity_gate::test_the_kit_pod_search_forecasts_g1_hands_growth_unchanged_by_a_root_step` | (a)+(b) | saved g1_hand, 59.7 mm now and at x1.03 | saved g1_hand_custom (the old record), 31.0 mm now and at x1.03: the forecast starts from the payload-inclusive search start | master merge (checklist 2) |
| `test_tail_gust_cases` `G1_HAND_RESOLVED_MTOW_KG`, `G1_HAND_AS_BUILT_KG`, pass-2 note, stall (2 rows) | (a) | 5.9832 / 6.3894 kg; pass 2 6.606 kg; stall 8.61 m/s | 4.4168 / 4.6958 kg; pass 2 4.829 kg (refused at its wing spar); stall 8.59 m/s at 4.696 kg; still cycle-resolved and still above the 8.33 m/s cap (`g1-hand-closed-probe.log`) | master merge: g1_hand on the Raptor at AR 9.073724 |
| conftest `g1_layout` | (b) | layout of `kit_designs["g1"]` | layout of the saved g1 record as saved (x1.00): `kit_designs["g1"]` is now at root x1.06, whose blended root rib broke `test_aero_cad::test_ribs_are_airfoil_profiles_pierced_by_spar` (6.5567e-06 vs the plain profile 6.1854e-06 m3) | master merge (follows the kit_designs re-premise) |
| `test_aero_cad::test_pod_is_widened_to_house_the_cots_parts` | (b) | `designs["g1"]` (default knobs) | `lever_end_designs["g1"]`: at the default knobs the Raptor g1's kit search is refused from its start, so the kit pod equals the COTS pod | master merge |
| `test_structure_checks` `g1` fixture | (b) | saved g1 (branch: at its record root) | saved g1_custom: the Raptor record at x1.06 has a tail too small for the 8x6 tube even at its root rib (`test_a_tail_spar_too_thick...`) | master merge |
| `test_small_root_bolt::test_the_raptor_g1_references_close_on_their_kit[g1]`, `::test_a_refusal_after_the_fallback_pin_rod_says_it_was_tried` | (b) | g1 at the defaults (kit); saved g1 at the fitted pod (WR-01 refusal) | g1 at its lever end (x1.06; kit, cycle-resolved, M2.5 fallback bolt; the assertion reads KIT_BUILT_SOURCES); saved g2 (its WR-01 refusal names the 2 mm fallback rod): the gust refuses saved g1's wing there before WR-01 | master merge |
| `test_overwrap_gap` (2 rows) | (b) | saved g1 | saved g1_custom (the record the 165.9 mm / 106 vs 92 mm figures were set on) | master merge |
| `test_explorer_kit_basis` `as_built_only` | (a) formula | branch: G1_HAND_LAUNCH with a fixed 6.96 kg ceiling; master: Custom mission, ceiling midway model/kit (CEILING_FRACTION) | master's mission and fraction, the kit-closed MTOW read as the stand-in books it (real kit closure + STAND_IN_KIT_EXTRA_KG) | master merge |
| `test_structure_checks::test_a_tail_spar_too_thick_for_the_outboard_ribs_gets_no_flutter_credit` | (a) | 8x6 mm constructed tube | 7x5 mm: on g1_custom (payload housed, longer pod, htail root further out) 8x6 fits no rib; 7x5 runs 83.4-115.4 mm, inboard of the 156.2 mm mid-station, and still raises SparEndsInboard | master merge |
| `test_structure_checks::test_a_tail_spar_too_thick_for_the_outboard_ribs_gets_no_flutter_credit` | (a) | 8x6 mm constructed tube | 7x5 mm: on g1_custom (payload housed, longer pod, htail root further out) 8x6 fits no rib; 7x5 runs 83.4-115.4 mm, inboard of the 156.2 mm mid-station, and still raises SparEndsInboard | master merge |
| `test_api_runs_docker::test_a_full_run_streams_the_aero_and_flight_stages` (Docker) | (b) | the G1 example | the G2 V-tail example: the Raptor G1 does not converge under the gust (as-built agreement), so no sitl_report.json is streamed; G2 V-tail converges and flies (acceptance) | master merge |
| `test_cad_rerun_docker::test_a_forced_rerun_is_kept_with_the_resized_design` (Docker) | (a) | re-sized g1_vtail "kit (cycle-resolved; model breakdown)" (Task 18) | "kit": the Raptor g1_vtail settles on its own kit, host and re-size (`docker2/test_cad_rerun_docker.log`) | master merge |
| `test_sitl_gust_docker::test_gust_cases_fly_on_every_plant[g1]` (Docker; telemetry check) | (a) window | the reported airspeed must rise within the pulse (0.203 s) | within the pulse plus one telemetry update (0.081 s, the interval Task 18 measured): on the Raptor g1 (`tests/data/flight_control/g1`, master) the reported step (+1.6 m/s) lands at 0.24 s in two of six flights (`pitot-probe-g1.log`); g1 passes every gust case (gust_passed True) | master merge: master's Raptor flight-control fixture |

### Master merge: the semantic checklist

1. **`closure._fly_needed_pod` under the gust.** The Raptor g1 at the default knobs (no kit: its wing spar is refused)
   now flies the pod its other parts need, 125.5 mm (sized 115.9 mm), in pod-flight passes the budget note states. The
   pod rule holds: its kit search is refused by the one check from its start (126 mm; "from 0.126 m it is refused only
   by" the wing spar), and the CD0 correction still names the packed pod (`critic_node.packed_pod_m`; its tests pass).
   The rating search, with and without the pod flight (`merge-logs/probe_rating_runtime.py`, `rating-runtime.log`,
   default knobs, fresh process each): g1 8 closures, 763.1 -> 771.6 s (+1.1 %; 4 refused ratings each flew a pod, 2
   extra sizings each); g1_hand 9 closures, 2303.6 -> 2313.3 s (+0.4 %); g1_epp_hand 8 closures, no change (its first
   pass is on the kit-structure model, which skips the pod flight). The ratings did not move (13.5, 10.7, 9.0 m/s).
2. **The payload-inclusive kit-pod start.** `kit_pod.pod_search_start_m` houses an internal payload, so
   `overwrap_free_pod_m`, `pod_growth.overwrap_pod_growth` and `forecast_overwrap_growth` all measure the overwrap's
   growth beyond the payload's pod; `pod_growth` now reads the start from `pod_search_start_m` itself
   (`_search_anchor_m`, no second copy of the rule). The EPP pod-width lever's cap (MAX_POD_GROWTH over the first
   packed pod) is over a pod that already houses the payload, as the search's (comment in wing_levers). Effect, on the
   old g1_hand record: the overwrap's own growth is 31.0 mm (234.0 - 203.0 mm), not 59.7 mm.
3. **Two pod-growth sentences.** A kit pod widened both for an internal payload and for the centreline overwrap now
   states two shares of one chain: `payload_fit.payload_pod_growth` ends the payload's share at the overwrap's
   `pod_without_m` ("needs D x L ...; the centreline overwrap then widens the pod on to N mm (its own line)", in the
   report, the warnings and the results row), and the overwrap's line runs from there to the built pod. Before, the
   payload line claimed the built pod, overwrap included. Test: `tests/test_pod_growth_shares.py` (RED
   `pod-shares-red.log` on master's payload_fit, GREEN `pod-shares-green.log`).
4. **`report._built_pod_line`.** On a kit-refused lever iteration (the Raptor g1 at the default knobs) it says
   "built pod: none (no kit); flown pod (D x L): ... (the pod the other parts need)", never a built kit pod, and the
   structure note keeps the kit's refusal (`test_payload_pod_closure::test_a_kit_refused_lever_iteration_...`).
5. **results_summary imports.** Both kept (the branch's `critic_text` gate rows, master's payload placement rows).
6. **The gust rating caveat.** Master adds no new place that shows the rating (web UI Phase 2 is the setup screen; the
   results payload row shows no rating); the caveat tests (`test_gust_rating`, `test_rated_gust_flight`) pass.

### Master merge 2 (439c1b6, web UI Phase 3, PR #4)

master moved while the first merge was in progress; the coordinator had it merged second (fc52bb7), before the final
suites and acceptance. One conflict, `src/ui/run_folder.py`: Phase 3's public `load_stage`, the branch's fcs and
fabrication loads renamed to it. Phase 3's stage cards (`src/api/stage_cards.py`) are built from the presenters; the
gust flight's cases sit inside each SITL attempt, so a gust-only failure read "missed the limits": the flight card now
names each failed gust case and why (bank or pitch outside the flown limits, a stall at the end of its window, or not
flown). The structure, flutter and gust-rating results reach the design-check card through their gates (the rating's
caveat with them); fcs.json has no card and falls back to none (`tests/test_stage_cards_gust.py`, RED
`stage-cards-red.log`, GREEN `stage-cards-green.log`). presenters stays under the UI line limit (the payload caption is
read from payload_form). `python -m scripts.dump_web_fixtures` changed nothing further; web: `npm ci && npx vitest run
&& npm run typecheck`: 50 files, 619 tests passed, typecheck clean (`web-tests.log`).

### Master merge: final suites (fc52bb7 plus the follow-up fix commit)

Host, sharded as Task 17 (`merge-logs/full3/`): 5322 passed, 1 failed, 46 skipped. The failure is
`test_epp_performance::test_epp_sizing_is_within_a_small_multiple_of_built_up_sizing`, left failing for a ruling, not
loosened: payload placement made its built-up yardstick (the hand-launched G1) faster (CPU 2.07 -> 1.34 s on the
Raptor; 2.06 -> 1.45 s even on the Custom mission) while the EPP sizing is unchanged (6.6 -> 6.4 s), so 6.4 s now
exceeds 3 x 1.34 + 1 s (`epp-timing-sides.log`). Docker per file, the Task 18 set plus master's
`test_payload_containment_docker.py` (`merge-logs/docker2/`, the three re-premised files re-run in `docker3/`):
19 files, 326 passed, 1 skipped, 0 failed after the re-runs (the first pass failed 3 rows, each re-premised or re-windowed and recorded above: test_api_runs_docker, test_cad_rerun_docker, test_sitl_gust_docker).

### The diagnosis fixes and master merge 3 (2026-12-21, 439c1b6 -> 3b86e52, web UI Phase 4, PR #5)

The diagnosis (`.superpowers/sdd/2026-12-16-gust-flutter/diagnosis-report.md`) fixed two root causes on c9a9417:
a5ed8f5 (a CAD re-run books its routed wiring only for the propulsion set it was routed for) and 5afc85b (the flutter
estimate's ISA lookups memoised; the EPP timing guard passes, unchanged). User rulings 2026-12-21: g1_vtail and g1
end not converged and are reported honestly (no second CAD re-run, no tie-break, no new logic); D3 the EPP guard
stays; D4 `HELD_SET_WIRING_STEP_KG` accepted. Then 058473e (the wording, below) and a7d7283 (master merge 3).

| test id / pin | kind | old | new | cause |
|---|---|---|---|---|
| `test_cad_rerun::test_size_from_cad_sizes_on_the_cad_ledger_with_routed_wiring` (D4) | (b) input | +0.1 kg routed wiring on g1_vtail at x1.06, asserting the 4S wiring booked | `HELD_SET_WIRING_STEP_KG` = +0.02 kg, asserting the set holds (+0.05 kg already switches to 2S; `diag-logs/set-hold-probe.log`) | a5ed8f5: the old input passed only through the wiring-booking bug |
| g1_vtail acceptance (Docker) | run | 3.869 / 3.996 kg, +3.7 %, 2S15P booked with 4S wiring (0.237 vs 0.342 kg routed) | 3.963 / 4.074 kg, +3.1 % (3.660 vs 3.775 kg without the gear): wiring now booked for the 2S set (0.320 vs 0.345 kg routed); the gap left is the re-run CAD's 180.9 mm pod against the 165.1 mm it was sized on (D1, user ruling: report) | a5ed8f5 |
| EPP timing guard (`test_epp_performance`) | fix | failing: EPP 6.4 s CPU vs 3 x 1.37 + 1 s | passing: EPP 2.8 s (results identical at 1e-9) | 5afc85b; guard unchanged (D3) |
| as-built agreement detail, not-converged text (058473e; `tests/test_not_converged_wording.py`, RED `merge-logs/m3/wording-red.log`, GREEN `wording-green.log`) | text | g1_vtail: "+3.1 % (tolerance ±3 %)"; g1: "... so the closest one is reported; ...; the wing stalls at 13.19 m/s ... above the 13.00 m/s stall-speed limit" | g1_vtail adds "the CAD built a 180.9 mm pod, wider than the 165.1 mm pod sizing flew (the kit pod search widens with the design's mass); the one CAD re-run allowed has been used, so nothing re-sizes on that pod"; g1 adds "sized on the model's structure breakdown, not on its own kit" and "the as-built aircraft is heavier than sized: the wing stalls ... ; to meet it, give it a bigger wing or a lighter payload, or allow a higher stall speed (re-run with the change)" | user rulings 2026-12-21: report the real reasons |
| `web/src/test/fixtures/run_detail.json` (`test_api_run_detail::test_the_web_fixture_has_the_servers_keys`) | fixture | Phase 4's hand-kept fixture without the gust keys | `tables.structure` / `gust_flight` (first three rows, as the server sends them, of the final-tree acceptance runs `20261221T124321Z-g1-hand-launched-fixed-wing` (structure) and `20261221T123113Z-g2-v-tail-pusher-quadplane` (gust flight), filled by `merge-logs/fill_fixture_gust_rows.py`; see the review-minors section) and `texts.structure_estimates` / `gust_characterisation`; two web tests now strip them where they test their absence, one new web test shows the gust heading | merge 3 |
| `web/src/test/fixtures/report.md` (`scripts/report_fixture`) | fixture | "Kit load cases: not checked: cruise-speed torsion, tail gust and landing loads ..." | "... cruise-speed torsion and landing loads ..." | the branch checks the tail gust (Task 7) |
| API critic rows (`results_rows.critic_iteration_rows`), the design-check stage card | text | iteration number only | the pass SITL sent back reads "<n> (after the simulated flight)" in the run detail's critic table and its card ("Design check <n> (after the simulated flight)"), as `presenters.critic_rows` (Phase 4 carry M2; `tests/test_stage_cards_gust.py`) | merge 3 |

Merge 3 had three conflicts: `src/ui/results_panel.py` (the branch's `critic_rows(log, with_summary=True)` with
Phase 4's `critic_note` caption), `tests/conftest.py` (both fixture sets) and `tests/test_api_run_detail.py` (both
test sets). The run detail keeps the gust keys `structure`, `gust_flight`, `structure_estimates` and
`gust_characterisation` beside Phase 4's; `gate_sentence` gives `flutter` and `flight_gust` their written sentences
(tested). UI line limit (`test_final_fix_wave`): the run notes moved to `src/ui/results_notes.py` exactly as Phase 5a
moves them, and the gust flight note to `gust_presenters.flight_gust_suffix` (pure moves); results_summary 394 lines,
presenters 399. Fixtures re-dumped; web: `npm ci && npx vitest run && npm run typecheck && npm run build`: 76 files,
944 passed, typecheck clean, build ok (`merge-logs/m3/web-tests.log`).

Master merge 4 (03eaf96, 091936c: PR #6, the UI line-limit split; the coordinator's heads-up 2026-12-21): master's
layout replaces this branch's own split. `fcs_rows`, `_plant_row`, `format_measure` and `WORST_PLANT_LABEL` live in
`src/ui/fcs_rows.py`, with this branch's gust summary row carried into `fcs_rows` (Task 16); the run notes live in
`src/ui/results_notes.py` (master's copy is byte-identical to the one this branch had made); both re-exported from
`presenters` and `results_summary`. The branch's gust flight note stays in `gust_presenters.flight_gust_suffix`;
`STREAMLIT_FREE` keeps master's two modules plus the branch's `payload_form`. Conflicts: presenters.py (imports;
the branch's in-file `fcs_rows`, dropped for master's module), results_summary.py (import), test_streamlit_free.py.
Line counts: presenters 351, results_summary 394, every src/ui module under 400. Pure moves: no non-UI src change
(a7d7283..03eaf96), `dump_web_fixtures` and `report_fixture` re-run with no diff, the focused UI tests 157 passed
(`merge-logs/m3/pr6-focused.log`), web 944 passed with typecheck and build (`merge-logs/m3/web-final.log`).
Final host suite on 03eaf96, sharded: 5498 passed, 0 failed, 46 skipped (`merge-logs/full5/`; the diagnosis
reported 5325/0/46 on 5afc85b, the difference being the merged Phase 4 / PR #6 tests and this phase's new tests).
Docker per file on 03eaf96 (the Task 18 set plus test_payload_containment_docker, 19 files): 326 passed, 1 skipped,
0 failed (`merge-logs/docker5/summary.txt`).

### Master merge: acceptance on the final merged tree (2026-12-21, fc52bb7: PR #2 and PR #4)

**Superseded** by "Acceptance on the final tree after the diagnosis fixes and master merges 3-4" below (the
rows here are kept as the record of fc52bb7; their logs moved to `merge-logs/runs-merge2/`).

Full agent runs in the Docker image as in Task 18 (`python -m src.main --spec`, SITL and gust cases on, no LLM; specs
dumped from the merged `tests.reference_designs.CASES`, so the G1 missions carry the NextVision Raptor; the image was
not rebuilt). Logs and records: `merge-logs/runs/<key>/` (`run.log`, `record.md`; `merge-logs/run_acceptance.sh`,
`summarise_run.py`). The Task 18 rows above are superseded by these (marked there). The same seven runs on the
first merge's tree (c285882, before PR #4: `merge-logs/runs-merge1/`) gave identical figures.

| Design | Run id | Status | Iter. | Sized / as-built MTOW | Gates that failed | Critic's moves |
|---|---|---|---|---|---|---|
| g1 | 20261221T000442Z-g1-electric-fixed-wing | not converged | 1 | 3.181 / 3.274 kg (kit, cycle-resolved) | iter. 0: wing_capacity; iter. 1: as_built_agreement +3.1 % (±3 %; cycle-resolved, model breakdown vs kit) | root ×1 → ×1.03; then no automatic fix; SITL not flown; L/D −14 % / −13 % (pass) |
| g1_vtail | 20261221T000442Z-g1-v-tail-pusher-fixed-wing | not converged | 0 | 3.869 / 3.996 kg (kit) | as_built_agreement +3.7 % (±3 %): routed wiring 0.342 kg vs 0.237 kg booked (the CAD re-run's 2S15P pack draws 41 A, an 8 AWG motor feed) | none; SITL not flown. Master's own g1_vtail (no gust, 4S6P, 19 A, 12 AWG) converges at +0.2 % (`master_g1_vtail/run.log`) |
| g2_vtail | 20261221T000442Z-g2-v-tail-pusher-quadplane | converged | 0 | 28.001 / 28.064 kg | none | none (no kit: Group 3; flies the 280 mm pod its pack needs); SITL 9/9 |
| g3 | 20261221T001554Z-g3-hybrid-quadplane | not converged | 1 | 364.356 / 364.717 kg | lift_to_drag +27 % / +26 % (band ±15 %) | reserve 0.10 → 0.15; then no fix (the known G3 high side); SITL not flown |
| g1_hand | 20261221T001554Z-g1-hand-launched-fixed-wing | not converged | 7 | 4.417 / 4.753 kg (kit, cycle-resolved) | iter. 0-6: wing_capacity; iter. 7: as_built_agreement +7.6 %: the as-built stall above the 8.33 m/s hand-launch cap (the user-ruled wording) | AR 12 → 10.4, root ×1.03 … ×1.15, AR → 9.07; then no automatic fix; SITL not flown |
| g1_epp_hand (default cap 8) | 20261221T001554Z-g1-hand-launched-epp-fixed-win | not converged | 8 | did not size | pipeline (EPP wing does not close at 8.6 kg) | root ×1.03 … ×1.15, pod 0.148 m, AR 10.43; the cap came before the levers ended (the iteration-limit note says so) |
| g1_epp_hand (`--max-iterations 20`) | 20261221T011422Z-g1-hand-launched-epp-fixed-win | not converged | 10 | 3.796 / 4.065 kg (rated 9.0 m/s) | as_built_agreement +7.1 %: as-built stall above the hand-launch cap | levers as above, then rated to 9.0 m/s (the gate row carries the caveat); SM 0.090; SITL not flown |

SITL gust cases (only g2_vtail reached SITL; 2 attempts, gains x1.333): 9 of 9 passed, within the ±45° bank and ±20°
pitch limits, none stalled at the window end; recovery times reported, not gated ("6.00 s" = not settled in the window).

| g2_vtail plant | vertical_gust: bank, pitch, track/alt recovery | lateral_gust | crosswind |
|---|---|---|---|
| nominal | 0.2°, -2.3..10.5°, 6.00/5.79 s | 6.4°, 1.5..7.8°, 6.00/1.59 s | 3.5°, 3.6..4.4°, 6.00/5.04 s |
| hot | 0.2°, -0.7..10.4°, 6.00/6.00 s | 6.5°, 1.8..7.7°, 6.00/0.00 s | 3.1°, 3.6..4.3°, 6.00/6.00 s |
| sluggish | 0.2°, -8.5..11.9°, 6.00/6.00 s | 6.3°, 1.9..7.5°, 6.00/2.51 s | 3.8°, 3.7..4.5°, 6.00/6.00 s |

No G1 design reached SITL in the agent runs (each stops on the as-built gate first); g1's SITL gust cases are flown in
Docker by `tests/test_sitl_gust_docker.py` (`merge-logs/docker2`).

### Acceptance on the final tree after the diagnosis fixes and master merges 3-4 (2026-12-21)

Same seven Docker runs as above (`merge-logs/run_acceptance.sh`, same specs and image), logs in `merge-logs/runs/<key>/`.
g1, g1_vtail, g2_vtail, g3 and g1_epp_hand (default cap) ran on a7d7283 (merge 3); g1_hand and the cap-20 EPP run
finished on 03eaf96 (merge 4, PR #6). PR #6 changes only src/ui by pure moves (no other src change; the web and
report fixtures re-dump with no diff), so every row stands for the final tree. Against the superseded rows: every
figure is unchanged except g1_vtail (a5ed8f5), and the as-built text now carries the not-converged reasons (058473e).

| Design | Run id | Status | Iter. | Sized / as-built MTOW | Gates that failed | Critic's moves |
|---|---|---|---|---|---|---|
| g1 | 20261221T123113Z-g1-electric-fixed-wing | not converged | 1 | 3.181 / 3.274 kg (kit, cycle-resolved) | iter. 1: as_built_agreement +3.1 % (±3 %): "sized on the model's structure breakdown, not on its own kit"; stall 13.19 m/s at 3.274 kg above the 13.00 m/s limit, "give it a bigger wing or a lighter payload, or allow a higher stall speed" (user ruling: report) | root ×1 → ×1.03; then no automatic fix; SITL not flown |
| g1_vtail | 20261221T123113Z-g1-v-tail-pusher-fixed-wing | not converged | 0 | 3.963 / 4.074 kg (kit) (was 3.869 / 3.996) | as_built_agreement +3.1 % (was +3.7 %): "the CAD built a 180.9 mm pod, wider than the 165.1 mm pod sizing flew ...; the one CAD re-run allowed has been used" (user ruling: report; no second re-run) | none; SITL not flown |
| g2_vtail | 20261221T123113Z-g2-v-tail-pusher-quadplane | converged | 0 | 28.001 / 28.064 kg | none | none; SITL gust 9/9 (gains x1.333), figures within 0.1° / 0.04 s of the superseded table (SITL timing jitter) |
| g3 | 20261221T124321Z-g3-hybrid-quadplane | not converged | 1 | 364.356 / 364.717 kg | lift_to_drag +27 % / +26 % (band ±15 %) | reserve 0.10 → 0.15; then no fix (known G3 high side) |
| g1_hand | 20261221T124321Z-g1-hand-launched-fixed-wing | not converged | 7 | 4.417 / 4.753 kg (kit, cycle-resolved) | iter. 7: as_built_agreement +7.6 % (hand-launch stall cap; now also "sized on the model's structure breakdown") | AR 12 → 9.07, root ×1.15; then no automatic fix |
| g1_epp_hand (default cap 8) | 20261221T124321Z-g1-hand-launched-epp-fixed-win | not converged | 8 | did not size | pipeline (EPP wing does not close at 8.6 kg) | root ×1.15, pod 0.148 m, AR 10.43; the cap came first |
| g1_epp_hand (`--max-iterations 20`) | 20261221T134212Z-g1-hand-launched-epp-fixed-win | not converged | 10 | 3.796 / 4.065 kg (rated 9.0 m/s) | as_built_agreement +7.1 % (hand-launch stall cap) | as above, then rated to 9.0 m/s; SM 0.090 |

### Final-stretch review minors (2026-12-21; 0 Critical / High / Medium, 5 Low, all fixed test-first)

RED `merge-logs/m4/minors-red.log` (5 failed), GREEN `minors-green.log` (19 passed); fixture RED/GREEN
`m4/fixture-red.log` / `fixture-green.log`.

| # | Finding | Fix | Test |
|---|---|---|---|
| 1 | The live design-check card numbered an after-flight pass `iteration + 1`, the history by position: one entry could read "Design check 1" live and "Design check 2" in history | the live card uses the history's rule (its position in the log) | `test_stage_cards_gust::test_the_after_flight_check_card_says_so`, first pass now at iteration 0 |
| 2 | "the one CAD re-run allowed" was literal | built from `MAX_CAD_RERUNS` ("all N CAD re-runs allowed have been used" past one) | `test_not_converged_wording::test_the_rerun_clause_counts_from_max_cad_reruns` |
| 3 | `agreement.py` redefined `MM_PER_M` | imported from `src.units` | `test_not_converged_wording::test_the_agreement_takes_mm_per_m_from_the_units_module` |
| 4 | The CAD re-run's reported `BuiltMass` dropped `wiring_set` | it carries the set its booked wiring stands for: sizing's matched set (the routed set when that held, the re-sized set's own estimate otherwise) | `test_cad_rerun`: both re-size tests assert `rerun.built.wiring_set == match.set_key` |
| 5 | `run_detail.json` gust rows came from the superseded runs | refilled from the final-tree runs by `merge-logs/fill_fixture_gust_rows.py <g1_hand run> <g2_vtail run>` (`--check` was RED: `tables.gust_flight` stale, the SITL-jitter figures; `structure` already matched) | `--check` GREEN; `test_web_fixtures`, `test_api_run_detail`, web vitest |

Checks: the affected host files (19, incl. test_cad_rerun, test_stage_cards*, test_api_run_detail, test_web_fixtures,
test_final_fix_wave) 469 passed (`m4/affected.log`); Docker `test_cad_rerun_docker` 4 passed (`merge-logs/docker6`);
web vitest 944 passed, typecheck clean (`m4/web.log`).


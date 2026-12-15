# VSPAERO drag correction: integration results

Branch `research/rumoca-cfd`, Task 5 (base `22ed8f7`). Runs in Docker (`isr-forge:latest`) with SITL on, through
`python -m src.main --spec FILE`; the spec files are the `src/ui/examples.py` missions dumped to JSON (`g1`,
`g1_vtail`, `g2_vtail`) and the G1 mission with `endurance_hours = 4.0` (propulsion `auto`, the default). Run folders
sit under `outputs/task5/` (`runs_<name>/<run id>/`), not committed.

## `--spec` runs

| Spec | Run id | Status | Iterations | MTOW kg | Wing m² | CD0 | Correction | SITL |
|---|---|---|---|---|---|---|---|---|
| g1 | 20261215T050418Z-g1-electric-fixed-wing | converged | 0 | 4.061 | 0.3258 | 0.0220 | none | pass |
| g1_vtail | 20261215T050743Z-g1-v-tail-pusher-fixed-wing | converged | 0 | 4.857 | 0.3896 | 0.0205 | none | pass |
| g2_vtail | 20261215T051100Z-g2-v-tail-pusher-quadplane | converged | 0 | 27.619 | 1.551 | 0.0215 | none | pass |
| G1 4 h auto hybrid | 20261215T044755Z-g1-4-h-auto-hybrid | converged | 2 | 8.332 | 0.6662 | 0.0265 | +0.00666 m² (+0.0100 CD0) | pass |

The three reference runs have empty `final_overrides` and no correction line in their reports: unchanged in kind.
For g1 the figure is also unchanged in value: the same spec run on the base commit `12d91cb` (Docker, same command;
folder `outputs/task5/base_12d91cb/outputs/20261215T051426Z-g1-electric-fixed-wing`) sizes 4.061 kg and CD0
0.022033, identical to the branch's. g1_vtail (4.857 kg) and g2_vtail (27.619 kg) match the README reference table's
sized MTOW.

## The G1 4 h auto hybrid, run 20261215T044755Z-g1-4-h-auto-hybrid

Powertrain: series hybrid (`propulsion_pinned`, set when the correction was booked). Exit 0, 984 s.

| Critic iteration | Failed gates | Moves |
|---|---|---|
| 0 | pipeline: the OML STEP has no solid (not watertight) | `fuselage_length_factor` 1 -> 1.15 (rule) |
| 1 | `lift_to_drag`: VSPAERO L/D 15.6 against sizing's 20.1 (-22 %), cruise CL 0.65, parasite-driven (CD0 VSPAERO 0.0266 vs sizing 0.0165); `reserve`: 10 % against 15 % | `cd0_correction_area_m2` 0 -> 0.00666 (measured); `reserve_fraction` 0.10 -> 0.15 (rule) |
| 2 | none | none |

- Correction: drag area 0.00666 m² (0.007 m² as printed), +0.0100 CD0 on the 0.666 m² wing, so CD0 is
  0.0165 build-up + 0.0100 correction = 0.0265 (report, section on drag).
- Final gates (iteration 2): static margin 0.110 (band 0.08 to 0.14); L/D cruise 15.4 vs sizing 15.3 (+0 %), loiter
  16.1 vs 15.9 (+1 %), detail states the correction; as-built mass 8.36 kg against the Group 1 limit 9.07 kg, 0
  collisions; reserve 15 % (min 15 %); as-built agreement not gated (no kit).
- Final MTOW 8.33 kg (Group 1). Final overrides: `fuselage_length_factor` 1.15, `cd0_correction_area_m2`
  0.006657811909927573, `reserve_fraction` 0.15.
- SITL: passed (rate-gain scale 1.333, 2 attempts; worst plant "sluggish": roll 12 % / 2.8 s, pitch 8 % / 2.6 s;
  limits 20 % and 3.0 s). The report carries the warning "Re-sized on VSPAERO's parasite drag".
- Acceptance: it passes the L/D gate with a reported correction. The run does not end on "parasite gap, no fix".

## Suites

Both suites were run sharded by file (host: `.venv` Python; Docker: `isr-forge:latest`), 7 files at a time each,
so the machine was loaded (two other jobs besides). Logs: `outputs/task5/shards/{host,docker}/`.

| Suite | Passed | Failed | Skipped |
|---|---|---|---|
| Host | 3964 | 0 | 35 |
| Docker | 4000 | 2 on the first pass, both explained below | 1 |

Two Docker failures on the first pass:

1. `tests/test_drag_correction_agent.py::test_a_refused_correction_puts_the_refusal_in_the_failing_gate_detail`
   failed in Docker (twice, reproducible) and passed on the host. The test fed a VSPAERO CD0 of exactly
   `REFUSAL_FACTOR + 1.0` = 3 times sizing's, which puts the correction on the refusal limit (`target / S > 2 x
   build-up`, strict); the last float bit decides it: Docker computes 0.03780165083939953 against a limit of
   0.037801650839399535 (not refused), the host 0.03780165083939972 against 0.037801650839399716 (refused) (`outputs/task5/boundary_docker.log`, `boundary_host.log`). The
   rule matches the spec; the test input was on the knife edge. Fixed in the test (`REFUSAL_FACTOR + 1.5`, commit
   `35dc4b8`); at HEAD it passes on both: host `1 passed in 78.53s` (`outputs/task5/refusal_after_fix_host.log`), Docker `1 passed in 107.64s` (`outputs/task5/refusal_after_fix_docker.log`). The other nine tests of the file passed in both.
2. `tests/test_ui.py::test_app_runs_a_sizing_only_design_headlessly` failed in Docker with "AppTest script run
   timed out after 120(s)" while the machine ran the sharded suites in parallel. Re-run alone (`outputs/task5/ui_rerun.log`): `1 passed in 103.89s`. The test
   has a 120 s timeout and takes 104 s unloaded in Docker, so it is close to its limit.

`tests/test_cad_rerun_docker.py` and `tests/test_epp_vspaero_docker.py` run only in Docker: on the host they select
nothing or skip (pytest exit 5), in Docker they passed (4 and 2 tests). No golden, digest or pin changed.

## Final review: refusal threshold aligned to the spec

The plan's formula (`target / S > 2 x build-up`, with `target / S` = VSPAERO CD0 − build-up) refused only when
VSPAERO's CD0 exceeded 3 × sizing's build-up. The final review aligned the rule to the approved spec's prose: the
correction is refused when **VSPAERO's CD0 > 2 × sizing's build-up** (`REFUSAL_FACTOR` = 2.0, compared with VSPAERO's
CD0 directly); the message still states N = VSPAERO CD0 / build-up. The figures above predate the change: the
boundary discussion under "Suites" (a CD0 of exactly 3 × on the old limit) describes the old rule, and the refusal test
now feeds `REFUSAL_FACTOR + 0.5` = 2.5 × (clearly off the new limit, inside the band the old one let through). The
G1 4 h hybrid's measured gap (VSPAERO 0.0266 against a 0.0165 build-up, 1.6 ×) is under either limit, so its run is
unaffected.

## Re-run after the final fixes (a166e4c) — 2026-12-15

The G1 4 h auto hybrid spec (`outputs/task5/specs/g1_4h_auto.json`) re-run at `a166e4c` in Docker
(`isr-forge:latest`, SITL on, same command as above, outputs under `outputs/task5-rerun/`), run
`20261215T133316Z-g1-4-h-auto-hybrid`. Exit 0, 953 s.

| Critic iteration | Failed gates | Moves |
|---|---|---|
| 0 | pipeline | `fuselage_length_factor` 1 -> 1.15 (rule) |
| 1 | `lift_to_drag`, `reserve` | `cd0_correction_area_m2` 0 -> 0.00666 (measured: VSPAERO CD0 0.0266 vs sizing 0.0165); `reserve_fraction` 0.1 -> 0.15 (rule) |
| 2 | none | none |

- Status converged after 2 critic iterations; `propulsion_pinned` series_hybrid.
- Correction: 0.006657811909927573 m² drag area (+0.0100 CD0); sizing CD0 0.0265 (build-up 0.0165 + 0.0100) on a
  0.666 m² wing; VSPAERO CD0 0.0271.
- MTOW 8.33 kg (series hybrid). Final overrides: `fuselage_length_factor` 1.15, `cd0_correction_area_m2`
  0.006657811909927573, `reserve_fraction` 0.15.
- Final gates: static margin 0.110 (band 0.08-0.14); L/D cruise 15.4 vs 15.3 (+0 %), loiter 16.1 vs 15.9 (+1 %),
  detail states the correction; 0 collisions, as-built 8.36 kg vs Group 1 limit 9.07 kg; reserve 15 % (min 15 %);
  as-built agreement not gated (no kit).
- SITL: passed (gain scale 1.333, 2 attempts; governing case "sluggish": roll overshoot 12 % / 2.8 s, pitch 8 % /
  2.56 s).
- The pinned sizing keeps why "auto" chose the hybrid: `sizing.json` carries the propulsion choice
  (`outside_electric_envelope`, limit `endurance`, electric closes at 8.46 kg), and the results summary's propulsion
  row reads "series hybrid (petrol generator) · chosen: battery-electric closes at 8.5 kg but is outside the electric
  envelope (over 3 h)" (`outputs/task5-rerun/propulsion_row.txt`).
- Same figures as the first run (`20261215T044755Z`); it does not end on "parasite gap, no fix".

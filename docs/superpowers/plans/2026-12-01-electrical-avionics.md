# Electrical System and Avionics (Phase 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the lumped avionics allowance with named, researched avionics parts (GPS + compass, airspeed sensor,
power module, RC receiver, telemetry/datalink chosen by range), place them on the aircraft, size the wiring, write a
connection table, and set the matching ArduPilot parameters.

**Architecture:** New catalogue tables of named products (researched, dated, sourced reference prices) feed one shared
`select_avionics` function in a new `src/tools/electrical/` package. Sizing calls it inside each pass (the propulsion
outer loop already re-sizes, so the power module and wiring estimate follow the matched currents), the packer places
the parts individually instead of one tray box, and a wiring module routes runs from the packed positions to produce
gauges, wiring mass and `electrical/connections.csv`.

**Tech Stack:** Python 3.11, pydantic v2, build123d (placement), pytest; ArduPilot SITL + JSBSim in Docker.

**Spec:** `docs/superpowers/specs/2026-11-24-propulsion-electrical-avionics-design.md` — phase 2 = section 7 (and
6.8 for controller's-call tuning).

## Global Constraints

- Branch `feat/electrical-avionics` (from master a4cbc86). Host: `.venv/bin/python -m pytest -q -p no:cacheprovider`
  (warm tables first: `.venv/bin/python -m src.tools.propulsion.prop_tables --warm`). Docker:
  `docker run --rm -v "$PWD":/app -w /app isr-forge:latest python -m pytest -q -p no:cacheprovider`.
- Prices: display-only reference text; web research allowed; each dated with its source; no source → "price not
  found", never an invented figure (QUOTE_ONLY / NOT_PUBLIC markers like payload_catalog.py). Ranges and totals are the
  later cost-estimate feature — not here.
- `LINK_RANGE_MARGIN = 1.25` × combat radius; radio horizon `d_km = 4.12 × (sqrt(h_ground_m) + sqrt(h_aircraft_m))`
  with `ground_antenna_height_m` default 2.0 (new requirement field) and h_aircraft = service ceiling − take-off
  altitude; radius beyond the horizon → readable refusal.
- RC (user decision): receiver covers `RC_LOCAL_RANGE_KM = 2.0`; parameter file sets RC loss to continue the mission
  in AUTO; loss of the datalink as well still triggers the existing return failsafe.
- Power module rated for the charged pack voltage and the peak bus current; other parts the lightest meeting the
  requirement (range, protocol supported by the chosen flight controller).
- Named parts replace `avionics_base_mass_kg` (0.227 kg), its per-kg MTOW growth and the 10 W base avionics power;
  `SYSTEMS_FRACTION` drops to what remains (servos and miscellaneous) — state the new value and its basis.
- ArduPilot names checked against tests/data/arduplane_4.7.2_param_names.txt (e.g. `GPS1_TYPE`, not `GPS_TYPE`).
- Saved records must still load: every new field Optional with a default; legacy BOM/sizing/CAD JSON load.
- Spec 6.8 (user): controller's-call constants may be tuned with a ledger ruling; reference missions never change.
- Files ≤ 800 lines (`fuselage_parts.py` at 797 must not grow), functions < 50, frozen models, named constants; new
  code in `src/tools/electrical/`, new tests in new files. Commits end with
  `Co-Authored-By: WOZCODE <contact@withwoz.com>` and
  `Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G`.
- User decisions (2026-12-01): no separate compass or barometer — both are inside the Cube Orange+ and the ARK PAB
  (the GPS unit's own compass may be used as a second compass but is not required); GPS from CubePilot **Here3 /
  Here4** (or comparable); airspeed sensor **optional** — new requirement field `airspeed_sensor_fitted: bool = True`
  (default fitted by the user's decision: keeps today's flight-control/SITL behaviour); not fitted → no sensor part and
  `ARSPD_USE 0`; datalinks from **Doodle Labs SDRs** and the **DTC Codan BluSDR family**
  (https://www.dtccodan.com/products/the-blusdr-family/), or comparable, still chosen by range.
- Plan rulings: (A1) avionics are selected inside sizing (they feed MTOW and hotel power) via `catalog_rows` (no DB);
  the power module and wire gauges use the matched currents from the propulsion outer loop (pass 0 uses an estimate);
  (A2) sizing books a geometric wiring estimate (runs from fuselage length, semi-span, boom length); the packer books
  the routed wiring; both are reported and a test bounds their difference (named tolerance); (A3)
  `electrical/connections.csv` is written for every design (in export_artifacts / the pipeline), the build-sheet
  "Electrical" section only when a kit exists; (A4) the lumped avionics tray is replaced by individually placed parts —
  pod sizes change for every design (this phase's deliberate re-baseline).

## Review Focus

1. Mission radius beyond every catalogue link, or beyond the radio horizon → readable refusal naming range and horizon,
   never an empty `min()`. Pinned in Task 2.
2. A pack voltage or bus current above every catalogue power module → readable refusal. Pinned in Task 3.
3. A pod too small for the named parts (GPS mast, pitot, boxes) → the pod grows or a readable no-fit, never a silent
   overlap. Pinned in Task 4.
4. A wire run whose current exceeds every gauge in the ampacity table → readable error. Pinned in Task 5.
5. Legacy records (BOM without avionics rows, SizingOutput/CAD without new fields) load and re-run. Pinned in Task 3.

---

### Task 1: Avionics catalogue (researched)

**Files:** Create `src/schemas/avionics_catalog.py` (rows, like payload_catalog.py), `docs/research/2026-12-01-avionics-parts.md`
(sources, dates); Modify `src/schemas/components.py` (`GpsUnit`, `AirspeedSensor`, `PowerModule`, `RcReceiver`,
`TelemetryLink`), `src/tools/database/seed_data.py` (CATALOG_TABLES, build_catalog, CATALOG_VERSION bump).
Test: `tests/test_avionics_catalog.py`.

**Interfaces — Produces:** schemas with `name`, `mass_kg`, `power_w`, dims (m), `reference_price_usd` (text) plus:
GpsUnit (`ardupilot_gps_type: int`, `has_compass: bool`, `can_protocol: str`); AirspeedSensor (`ardupilot_arspd_type: int`,
`bus`); PowerModule (`max_voltage_v`, `max_current_a`, `batt_monitor: int`, `volt_mult`, `amp_per_volt`);
RcReceiver (`protocol`, `rc_protocols_bit: int`, `rated_range_km`); TelemetryLink (`band`, `rated_range_km`,
`ground_unit_name`, `ground_mass_kg`, `serial_protocol: int`). Tables `gps_units`, `airspeed_sensors`,
`power_modules`, `rc_receivers`, `telemetry_links`.

- [ ] **Step 1:** Research real products per table spanning Group 1-3 needs: GPS = CubePilot Here3 and Here4 (plus a
  comparable if a gap exists); airspeed (optional part) = e.g. MS4525DO / DLVR digital sensors; power modules suited
  to the Cube Orange+ / ARK PAB and up to HV packs; RC receivers (e.g. ELRS / Crossfire class); datalinks = Doodle Labs
  SDRs (Mini/Helix/Nano-class) and the DTC Codan BluSDR family, or comparable, covering the reference radii (10-150 km).
  No compass or barometer tables (inside the flight controllers). Record source URL and date for every mass, power, range and price; ArduPilot type values
  from ArduPilot docs. Write the research note.
- [ ] **Step 2: Failing tests** — `test_every_table_has_a_part_for_each_group()`, `test_prices_are_dated_or_marked()`,
  `test_ardupilot_values_are_known_params()` (types map to real enum values; names in the 4.7.2 list),
  `test_catalog_version_bumped()`, `test_legacy_catalog_rows_load()`.
- [ ] **Steps 3-5:** implement, PASS, commit `feat: researched avionics catalogue`.

### Task 2: Radio links by range and horizon

**Files:** Create `src/tools/electrical/links.py`; Modify `src/schemas/requirements.py` (`ground_antenna_height_m:
float = 2.0`, bounds 0.5-30 m), `src/schemas/changes.py`, `src/ui/presenters.py` + form. Test: `tests/test_links.py`.

**Interfaces — Produces:** `radio_horizon_km(ground_m: float, aircraft_m: float) -> float`;
`select_telemetry(req, links) -> TelemetryLink`; `select_receiver(receivers, flight_controller) -> RcReceiver`;
`LinkError(SizingDivergenceError)`.

- [ ] **Step 1: Failing tests** — `test_horizon_formula()` (2 m + 500 m → 4.12·(√2+√500) ≈ 97.97 km);
  `test_link_covers_radius_with_margin()`; `test_lightest_adequate_link_chosen()`;
  `test_radius_beyond_every_link_is_readable()`; `test_radius_beyond_horizon_is_readable()` (REQ_FAILED-style 100 km at
  500 m ceiling refuses naming the horizon); `test_receiver_covers_local_zone()`; `test_ground_antenna_field_in_form()`.
- [ ] **Steps 2-5:** FAIL → implement → PASS → commit `feat: radio links chosen by range and horizon`.

### Task 3: Avionics selection in sizing; mass and power budget

**Files:** Create `src/tools/electrical/avionics_set.py`, `src/tools/electrical/wiring_estimate.py`; Modify
`src/tools/sizing/mission_solver.py` / `propulsion_loop.py` (avionics set per pass), `src/schemas/assumptions.py`
(retire the allowance fields — legacy keys accepted and dropped like the efficiency keys), `src/tools/sizing/mass_model.py`
(`SYSTEMS_FRACTION` new value), `src/schemas/components.py` (`SelectedBOM` avionics fields), `src/tools/database/matcher.py`
(`select_bom` fills them by name), `src/schemas/state.py` (`SizingOutput.avionics_set: Optional[...]`).
Test: `tests/test_avionics_set.py`.

**Interfaces — Produces:** `AvionicsSet` (frozen: flight controller, companion, gps, airspeed, power module, receiver,
telemetry; airspeed Optional (None when `airspeed_sensor_fitted` is False); `mass_kg`, `power_w`);
`select_avionics(req, assumptions, bus_voltage_v, peak_current_a) -> AvionicsSet`;
`estimated_wiring_kg(geometry, match) -> float`.

- [ ] **Step 1: Failing tests** — `test_named_parts_replace_the_allowance()` (no avionics_base_mass_kg in sizing);
  `test_hotel_power_is_the_sum_of_named_parts_plus_payload()`; `test_power_module_follows_matched_current_and_voltage()`;
  `test_pack_beyond_every_power_module_is_readable()`; `test_bom_lists_every_named_part()`;
  `test_legacy_assumptions_and_records_load()`; `test_systems_fraction_value_and_basis()`.
- [ ] **Steps 2-5:** FAIL → implement → PASS (baseline-value tests that move are listed, not edited — Task 7) →
  commit `feat: named avionics replace the allowance in sizing`.

### Task 4: Placement in the packer

**Files:** Create `src/tools/electrical/placement.py`; Modify `src/tools/aero_cad/components.py` (avionics tray →
named boxes; required_fuselage_* from them), `src/tools/aero_cad/cad_packer.py`. Test: `tests/test_avionics_placement.py`.

**Interfaces — Produces:** `avionics_components(sizing, bom, layout) -> list[PlacedComponent]` — GPS on a mast on the
pod top (clear of propeller disc and payload; named mast height), pitot at the nose for pushers / on a wing for
tractors (out of the propeller wash), receiver, telemetry and power module in the avionics bay.

- [ ] **Step 1: Failing tests** — `test_gps_mast_on_pod_top_clear_of_prop_and_payload()`;
  `test_pitot_nose_for_pusher_wing_for_tractor()`; `test_no_pitot_when_sensor_not_fitted()`; `test_boxes_inside_pod_no_collisions()`;
  `test_pod_grows_or_refuses_readably_when_parts_do_not_fit()`; `test_balance_includes_named_parts()`.
- [ ] **Steps 2-5:** FAIL → implement → PASS → commit `feat: place named avionics in the packer`.

### Task 5: Wiring and connection table

**Files:** Create `src/tools/electrical/wiring.py`, `src/tools/electrical/ampacity.py` (gauge table, mass per metre,
connector classes XT30/XT60/XT90/AS150 — cite the source); Modify the export path (export_artifacts / pipeline) for
`electrical/connections.csv`, `src/schemas/state.py` (`CADArtifacts.connections_path: Optional[str]`), downloads
(`DOWNLOAD_SUFFIXES` + nested path), `design_archive.py`, `src/tools/fabrication/kit_export.py` (build-sheet
"Electrical" section when a kit exists). Test: `tests/test_wiring.py`.

**Interfaces — Produces:** `WireRun` (from, to, voltage_v, current_a, gauge_awg, length_m, connector, mass_kg);
`route_wiring(components, layout, match, avionics) -> tuple[WireRun, ...]` (along the fuselage, then wing or boom);
`write_connections_csv(runs, path) -> Path`.

- [ ] **Step 1: Failing tests** — `test_gauge_from_current_and_ampacity()`; `test_run_lengths_follow_routes()`;
  `test_current_beyond_every_gauge_is_readable()`; `test_connections_csv_columns()` (from, to, voltage, current, gauge,
  length, connector); `test_csv_written_without_a_kit()`; `test_build_sheet_electrical_section_with_kit()`;
  `test_routed_vs_sizing_wiring_within_tolerance()` (ruling A2).
- [ ] **Steps 2-5:** FAIL → implement → PASS → commit `feat: wiring, gauges and connection table`.

### Task 6: ArduPilot parameters

**Files:** Modify `src/tools/flight_control/param_generator.py` (new helper module if it grows past ~450 lines).
Test: `tests/test_avionics_params.py`.

- [ ] **Step 1: Failing tests** — `test_arspd_type_from_sensor()`; `test_no_airspeed_sensor_sets_arspd_use_0()`; `test_gps1_type_from_gps()`;
  `test_serial_protocols_for_gps_and_telemetry()`; `test_rc_protocol_from_receiver()`;
  `test_batt_monitor_and_scaling_from_power_module()`; `test_rc_loss_continues_auto_datalink_loss_returns()` (check the
  exact parameter set — e.g. `THR_FAILSAFE`, `FS_LONG_ACTN`, `FS_GCS_ENABL` — against the ArduPilot docs and the 4.7.2
  name list); `test_sitl_overrides_unchanged()` (SITL keeps BATT_MONITOR 0 etc.).
- [ ] **Steps 2-5:** FAIL → implement → PASS → commit `feat: avionics ArduPilot parameters`.

### Task 7: Report, UI and re-baseline gate

**Files:** Modify `src/ui/presenters.py` (BOM rows for every named part with reference prices), `src/agent/report.py`
(avionics/electrical section: parts, link range vs radius, horizon, power budget, wiring mass), golden/fixture data via
the project scripts; Create `docs/superpowers/plans/2026-12-01-electrical-rebaseline-notes.md`.

- [ ] **Step 1:** tests for the BOM rows and report section (`test_bom_shows_named_avionics_with_prices()`,
  `test_report_has_avionics_and_link_budget()`).
- [ ] **Step 2:** run all seven reference designs through the full `--spec` pipeline (Docker for SITL): converge, kits
  build where they built before, SITL passes; regenerate goldens/fixtures once with the scripts; write the notes
  (per design: avionics mass/power before vs after, pod size, MTOW, link chosen, why).
- [ ] **Step 3:** host suite 0 failed; Docker suite 0 failed. Commit `test: re-baseline on named avionics`.

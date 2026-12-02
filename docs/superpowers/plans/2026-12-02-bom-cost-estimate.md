# Bill-of-Materials Cost Estimate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give every design an honest low–high cost range per BOM line and in total (parts list, report, PDF,
`cost.json`), every figure traceable to a dated, sourced price in a reviewed price list in the repo.

**Architecture:** Researched CSV files under `data/prices/` are loaded and schema-validated (`src/tools/cost/
price_list.py`); one function per pricing rule (exact, comparables with a named widening factor, kit quantities)
turns the BOM, the sizing's wiring estimate (or the routed connection table) and the kit's quantities into
`CostLine`s; the run prices itself once at the end (after CAD when it runs) and writes a `cost.json` snapshot that
the UI, report and PDF read. Cost is a leaf: nothing in sizing or selection reads a price.

**Tech Stack:** Python 3.11, pydantic v2 (frozen models), stdlib `csv`/`urllib`, build123d (kit quantities only),
Streamlit, ReportLab, pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-bom-cost-estimate-design.md` (approved, binding; §8 lists the user's
calls). Read it with this plan.

## Global Constraints

- Worktree `/Users/sauravagarwal/Engineering/agentic-drone-designer-cost`, branch `feat/bom-cost` (master 1b5fc51 +
  the spec merge). Touch no other worktree.
- From the worktree root, `$PY` = `/Users/sauravagarwal/Engineering/agentic-drone-designer/.venv/bin/python` and
  `$PYTEST <paths>` = `PROP_TABLE_CACHE_DIR=/Users/sauravagarwal/Engineering/agentic-drone-designer/.cache/prop_tables
  $PY -m pytest -q -p no:cacheprovider <paths>`. build123d is on the host; OpenVSP/SITL tests are
  `@pytest.mark.docker`.
- Every commit message ends with these two lines:
  `Co-Authored-By: WOZCODE <contact@withwoz.com>` and
  `Claude-Session: https://claude.ai/code/session_01RJfaxdHYf7KowUaPPCoa8G`.
- Files ≤ 800 lines, functions < 50 lines, frozen pydantic models / frozen dataclasses, named constants with a short
  basis comment, type hints on everything, `pathlib`, f-strings. New code under `src/tools/cost/`.
- Saved records load: every new field Optional with a default; a run without `cost.json` shows
  "not priced — re-run to price" (`NOT_PRICED_TEXT`).
- Never invent a figure (standing rule). A row without `source_url` and `retrieved` fails validation; no exact row and
  no comparables → "no estimate"; a researcher who finds no readable price writes no row and says so in the note.
- Cost is reported only: no sizing, selection or golden output changes. `git diff --quiet master -- tests/data/golden`
  must hold at every commit.
- Basis (§3): one aircraft, retail USD, excluding shipping, tax, labour, tooling, certification, spares. The datalink
  ground unit is a separate "ground kit" subtotal; the RC transmitter is not priced.
- No live web lookups during a design run; the network is used only by `--check --network`.
- Non-USD prices are converted once by the researcher at a recorded rate and date (in the row), never at run time.
- Fixed values: `STALE_AFTER_DAYS = 180`; `MAX_COMPARABLES = 4`; `MIN_UNWIDENED_COMPARABLES = 3`;
  `FEW_COMPARABLES_WIDENING = 0.25` (low × 0.75, high × 1.25 when 1–2 comparables); `PROP_DP_TOLERANCE = 0.10`.

## Review Focus

1. A price CSV re-saved from a spreadsheet (UTF-8 BOM, CRLF, trailing blank rows, "$1,234.00" in `price_usd`) — it
   must load when only the encoding/blank rows differ and be refused with file and line when a figure carries a
   symbol or separator (Task 3 tests `test_spreadsheet_saved_csv_loads`, `test_price_with_symbol_or_separator_is_refused`).
2. A designer-edited named payload ("NextVision Raptor (edited)") or a Custom payload matched to a generic class — the
   edited one is priced as the same product (suffix stripped), Custom by its generic class (Task 5 test
   `test_edited_payload_is_priced_as_its_product`).
3. A legacy `bom.json` (no ESC, no named avionics, a fixed pack with no `cell_name`) — the estimate prices what is
   there, shows the pack as "no estimate", never crashes (Task 8 test `test_legacy_bom_is_priced_without_crashing`).
4. Zero-length runs (a node at the battery) and the power-module cable — no 0 m wire line, no $0 line, the cable is
   "supplied with the module" and not priced (Task 7 test `test_zero_length_runs_and_module_cable_add_no_lines`).
5. CAD ran but the kit was refused, or an older kit folder has no `quantities.json` — the airframe line says why it is
   not priced, the total says "excludes airframe", and wiring still comes from the routed table (Task 8 test
   `test_refused_kit_excludes_airframe_but_uses_routed_table`).

---

## Rulings made while planning (spec ambiguities)

- **R1 — catalogue price text vs. golden.** §5.1 fills catalogue `reference_price_usd` from the price list, and
  sizing's `avionics_set` (in the golden `sizing.json`) embeds that text. Price text is display, not a sizing output:
  the golden harness strips `reference_price_usd` (`DISPLAY_ONLY_KEYS`) before comparing; the stored golden files are
  not rewritten, and a non-interference test pins every other field (Task 4).
- **R2 — airframe materials are researched (amended 2026-12-02, coordinator).** In the full Docker pipeline g1,
  g1_vtail and g1_epp_hand build kits (`docs/superpowers/plans/2026-12-01-electrical-rebaseline-notes.md`, final
  table), so §5.2 rule 3 applies to reference designs: Task 2 researches the materials those three kits use and
  `materials.csv` gets real rows. (On the host, without the Docker CAD packing, g1 builds its kit but g1_vtail and
  g1_epp_hand are refused at MP-B; the host g1 kit uses 2 × Birch ply 3 mm, 1 × Birch ply 1.5 mm, carbon tubes
  6×4, 8×6, 10×8, 12×10, 14×12, 16×14, 40×36, rods 3 and 4 mm, stringer/LE/TE balsa strip, film, fuselage cover,
  4-layer overwrap.)
- **R3 — wiring and builder-supplied items are in scope.** The references' run sets select them (§5.3, §5.4), so the
  research covers their gauges, connector types and the regulator / HV DC-DC / HV connector classes they need.
- **R4 — multi-unit listings.** Props, connectors, cells and wire are sold in packs or spools: two columns, `unit` and
  `unit_qty`, follow the spec's ten; per-unit price = `price_usd ÷ unit_qty`.
- **R5 — comparable attributes.** Comparable rows (`item_key` starting `cmp:`) carry per-file attribute columns
  (stator size, KV, D×P, …) so the documented matching key runs in code (§7 "named constants").
- **R6 — bundles.** A line made of several named products (ARK Jetson PAB stack; Mesh Rider + Boost pairs) is the sum
  of its components' exact prices (`BUNDLES`), basis "exact".
- **R7 — battery as two lines.** "Battery cells (N × cell)" and "Pack assembly allowance", each priced or "no
  estimate" on its own, so a missing allowance is counted, not hidden.
- **R8 — wiring estimate without touching sizing.** The estimate run set is rebuilt from `SizingOutput` (Geometry,
  `sizing_booms`, `wiring_geometry`, `estimated_runs`); verified during planning to reproduce
  `estimated_wiring_kg` exactly for all seven references.
- **R9 — kit quantities file.** `export_kit` also writes `kit/quantities.json` (sheets per stock from the nesting,
  tube/strip metres, film/cover/D-box/cloth areas, foam volumes), which the cost stage reads.
- **R10 — failure policy.** A `CostEstimateError` (bad price list, unreadable table/quantities) becomes a run warning
  "Cost not estimated: …" and no `cost.json`; any other exception propagates.
- **R11 — "N lines not priced"** counts every line without a figure except the "no kit" airframe line, which the
  "excludes airframe" label already reports.
- **R12 — VAT.** Researchers record ex-VAT prices where shown; a price shown only with VAT carries `inc. VAT` in
  `notes` and the line gets the flag "price includes VAT".

## File Structure

| File | Responsibility |
|---|---|
| `data/prices/{avionics,payloads,motors,propellers,escs,cells,pack_assembly,generators,electrical,materials}.csv` | The researched price list (create) |
| `docs/research/2026-12-02-bom-prices.md` | Research note: every row's source, gaps, quote-only products (create) |
| `docs/research/2026-12-02-g1-cost-worked-example.md` | Hand-checked G1 example (create) |
| `src/schemas/price_list.py` | `PriceRow` + per-file attribute subclasses (create) |
| `src/schemas/cost.py` | `CostLine`, `CostTotals`, `PriceSource`, `CostEstimate` (create) |
| `src/schemas/kit_quantities.py` | `KitQuantities` and its use records (create) |
| `src/tools/cost/__init__.py` | `CostEstimateError` (create) |
| `src/tools/cost/price_list.py` | Load/validate CSVs, `PriceList`, `reference_text`, `--check` CLI entry (create) |
| `src/tools/cost/rules.py` | `Priced`, exact / bundle / comparable / scaled rules, widening (create) |
| `src/tools/cost/comparables.py` | Matching keys per part kind (create) |
| `src/tools/cost/parts.py` | `price_part` dispatch, `BUNDLES` (create) |
| `src/tools/cost/kit_pricing.py` | Bought-sheet rule, material keys, kit lines, no-kit line (create) |
| `src/tools/cost/wiring_runs.py` | `RunRow`; estimate run set from `SizingOutput`; connection-table reader (create) |
| `src/tools/cost/wiring_pricing.py` | Wire metres per gauge, connectors, builder-supplied lines (create) |
| `src/tools/cost/estimate.py` | `estimate_cost` → `CostEstimate` (create) |
| `src/tools/cost/snapshot.py` | `price_run` (write `cost.json`), `load_cost` (create) |
| `src/tools/cost/refresh.py` | Stale / unpriced / unresolved-URL report (create) |
| `src/tools/fabrication/kit_quantities.py` | `kit_quantities(kit, settings, placements)` (create) |
| `src/ui/cost_presenters.py` | Cost cell text, summary/detail rows, footnote (create) |
| `src/schemas/{avionics_catalog,payload_catalog,kit_files,state}.py`, `src/tools/database/{seed_data,matcher}.py`, `src/tools/fabrication/kit_export.py`, `src/pipeline.py`, `src/agent/{nodes,graph,report}.py`, `src/ui/{presenters,app,agent_service,design_archive}.py`, `tests/golden.py` | Modify |

---

### Task 1: Research exact prices for every named catalogue product

**Files:**
- Create: `data/prices/avionics.csv`, `data/prices/payloads.csv` (exact rows), `docs/research/2026-12-02-bom-prices.md` (§1)

**Interfaces:**
- Produces: CSV header (every file) `item_key,vendor,product,price_usd,currency_original,price_original,fx_date,
  source_url,retrieved,notes,unit,unit_qty` then the file's attribute columns (Task 2 table; `avionics.csv` adds
  `rated_range_km`, `payloads.csv` adds `sensor_type,mass_kg`, blank on exact rows). Exact rows: `item_key` = the
  catalogue `name` verbatim; one row per retailer (up to 3). Bundle components use the keys below.

- [ ] **Step 1: Research each product** (WebSearch/WebFetch; read the retailer page itself — a search summary is not a
  source; US retailers first; ex-VAT where shown, R12). Targets (49):
  - GPS: `CubePilot Here3`, `CubePilot Here4`.
  - Airspeed (7): the `AIRSPEED_SENSORS` names in `src/schemas/avionics_catalog.py`.
  - Power modules (3), RC receivers (2), datalinks (10 air units): the names in `POWER_MODULES`, `RC_RECEIVERS`,
    `TELEMETRY_LINKS`. For the two "(assumed pair)" rows research the components instead: `Doodle Labs Boost S-Band`,
    `Doodle Labs Boost C-Band` (the radios are rows of their own).
  - Flight-controller stacks: `CubePilot Cube Orange+ (ADS-B carrier)`; ARK stack components `ARK Jetson PAB Carrier`,
    `ARK Electronics ARKV6X`, `NVIDIA Jetson Orin NX 16 GB module`.
  - Payloads (19): `SIYI A8 mini`, `SIYI ZT6`, `SIYI ZR10`, `SIYI UniPod MT11`, `SIYI UniPod NV10`, `SIYI ZR30`,
    `SIYI ZT30`, and the 12 NextVision names in `GIMBALS` (expected quote-only).
- [ ] **Step 2: Write rows.** USD listing: `currency_original=USD`, `price_original = price_usd`, `fx_date` blank.
  Non-USD: `price_usd` = converted at a published rate; `fx_date` = the rate's date; rate source URL in `notes`.
  `retrieved` = the day you read the page (YYYY-MM-DD). Quote-only / no readable price → no row.
- [ ] **Step 3: Write §1 of the research note** in the format of `docs/research/2026-12-01-avionics-parts.md`: a table
  per group (Product | Price | Retailer | Retrieved | Source URL), then "Quote only / not found" with the page read.
- [ ] **Step 4: Check the files are well-formed**

Run: `$PY -c "import csv,sys; [print(f, sum(1 for r in csv.DictReader(open(f, encoding='utf-8-sig')) if not (r['source_url'].startswith('http') and r['retrieved']))) for f in sys.argv[1:]]" data/prices/avionics.csv data/prices/payloads.csv`
Expected: each file prints `0`.

- [ ] **Step 5: Commit** — `git add data/prices docs/research/2026-12-02-bom-prices.md && git commit -m "docs: researched exact prices for named catalogue parts"` (+ trailers).

### Task 2: Research comparables for the parts the seven reference designs select

**Files:**
- Create: `data/prices/{motors,propellers,escs,cells,pack_assembly,generators,electrical,materials}.csv`
- Modify: `data/prices/payloads.csv`, `data/prices/avionics.csv` (comparable rows), research note §2

**Interfaces:**
- Produces: comparable rows `item_key = cmp:<category>:<slug>` (category ∈ motor, propeller, esc, cell,
  pack_assembly, generator, payload, datalink, companion, regulator, dc_dc, hv_connector, current_sensor,
  high_current_connector) with the attribute columns below; exact-by-key electrical rows `wire:silicone:<awg>`
  (`unit=m`, `unit_qty` = spool metres) and `connector:<name>` (`unit=pair`), names `XT30, XT60, XT90, AS150, AS300,
  JST-GH, servo-plug`. `materials.csv`: exact-by-key rows under the Task 6 material keys (`sheet:`, `balsa-sheet:`,
  `tube:carbon:`, `rod:carbon:`, `strip:balsa:`, `film:covering`, `cloth:carbon:`, `foam:epp-`, `allowance:`), with the
  listing's retail size in the attribute columns (R2).

| File | Attribute columns (required on `cmp:` rows) |
|---|---|
| motors.csv | `stator_diameter_mm, stator_height_mm, kv, rated_power_w` (stator blank for axial-flux) |
| propellers.csv | `diameter_in, pitch_in, folding` |
| escs.csv | `continuous_a, max_voltage_v` |
| cells.csv | `chemistry, cell_format, capacity_ah` |
| pack_assembly.csv | `chemistry, max_series` |
| generators.csv | `continuous_power_w, fuel_type` |
| payloads.csv | `sensor_type, mass_kg` |
| avionics.csv | `rated_range_km` (datalink rows) |
| electrical.csv | `rated_w, max_input_v, rated_v, rated_a` (as the class needs) |
| materials.csv | `sheet_width_mm, sheet_length_mm, thickness_mm, od_mm, id_mm, section_w_mm, section_h_mm, length_m, area_m2, volume_l` |

- [ ] **Step 1: Research 2–4 real comparables per target** (dated, sourced; never a figure from memory). Targets
  (sizing-only run of all seven `CASES`, master 1b5fc51):
  - Motors (6): Outrunner 2212-966KV (g1, g1_vtail, g1_epp_hand), 2814-1009KV (g1_hand), 5025-203KV (g2, g2_vtail),
    Axial-flux AX-40-25KV (g3, by power); Lift 6215-111KV (g2, g2_vtail), Lift 18050-16KV (g3).
  - Propellers (8): carbon cruise 10×8, 10×7 folding, 11×7 folding, 18×12.6, 50×35; lift 28×9, 28×11.2, 62×31 (in).
  - ESCs (8): 30 A 4S, 40 A 4S, 80 A 4S, 60 A 12S, 30 A 12S, 40 A 12S, 200 A 250 V, 120 A 250 V.
  - Cells (5): Li-ion 21700 power 4.2 Ah, 18650 power 3.0 Ah, 18650 high-drain 2.5 Ah, 4680 22 Ah; LiPo pouch 1.3 Ah 50C.
  - Pack assembly (3): BMS / balance lead / wrap for Li-ion 4S, Li-ion 12S, LiPo 49S.
  - Generator (1): ~15 kW gasoline UAV genset.
  - Payloads (4): LiDAR mapping unit (1.2 kg), hyperspectral imager (3.0 kg), long-range MWIR EO/IR turret (28 kg),
    NextVision Raptor class (EO/IR 0.64 kg, quote-only).
  - Datalinks (2, only if Task 1 found no exact price): Mini Mesh Rider class (50 km), BluSDR-200 class (200 km).
  - Wire (8): silicone 26, 22, 18, 12, 10, 8, 6, 2 AWG. Connectors (7): the names above.
  - Builder-supplied (3): 12 V regulator (8–300 W out; inputs up to 50.4 V), HV DC-DC ≥ 205.8 V in / ≥ 600 W,
    HV connector ≥ 205.8 V DC / ≥ 232 A continuous (g3 battery lead; motor feeds 74–116 A).
  - Airframe materials (22 keys, 1–3 retailers each; R2) — the stocks of the g1, g1_vtail and g1_epp_hand kits, read
    from `DEFAULT_FABRICATION` (`src/schemas/fabrication.py`: `DEFAULT_SHEETS`, `DEFAULT_TUBES`, `DEFAULT_RODS_M`,
    strip sections, `DEFAULT_OVERWRAP_CLOTH_G_M2`), the EPP densities in `DesignAssumptions`, the saved kit fixtures
    (`tests/data/kit_designs/`, golden `g1/kit.json`) and, for the two V-tail kits, the `kit/build_sheet.md` "Stock"
    and "Tubes" tables of a Docker `--spec` run:
    - sheets with retail sheet size (`sheet_width_mm`, `sheet_length_mm`, `thickness_mm`) (3): birch ply 3 mm, birch
      ply 1.5 mm, balsa sheet 1.5 mm (fuselage cover and D-box);
    - carbon tube per metre by OD/ID with the listing length (7): 6×4, 8×6, 10×8, 12×10, 14×12, 16×14, 40×36 mm — plus
      any further `DEFAULT_TUBES` size the V-tail/EPP build sheets list; carbon rod (3): 3, 4, 5 mm;
    - balsa strip per metre (3): stringer 3×3, LE 6×6, TE 5×15 mm;
    - covering film per m² (1), carbon cloth 200 g/m² per m² (1), EPP foam block for the panel and block densities
      with `volume_l` (2), allowances (2): `allowance:glue` (epoxy + CA), `allowance:fasteners` (M5 nylon bolts,
      nuts, pins).
- [ ] **Step 2: Write rows** as in Task 1 Step 2; record each comparable's attributes from its own listing.
- [ ] **Step 3: Write §2 of the note**: per target, the comparables found (or "none found", with the pages tried).
- [ ] **Step 4: Check well-formedness** — the Task 1 Step 4 command over all ten files; Expected: every file `0`.
- [ ] **Step 5: Commit** — `git commit -m "docs: researched comparables for reference-design parts"` (+ trailers).

### Task 3: Price-list schema, loading and validation

**Files:**
- Create: `src/schemas/price_list.py`, `src/tools/cost/__init__.py`, `src/tools/cost/price_list.py`
- Test: `tests/test_price_list.py`

**Interfaces:**
- Produces:
  - `src/tools/cost/__init__.py`: `class CostEstimateError(RuntimeError)` (used by Tasks 6–8).
  - `PriceUnit = Literal["each", "pair", "m", "m2", "sheet", "block", "kit"]`; `COMPARABLE_PREFIX: Final = "cmp:"`.
  - `class PriceRow(BaseModel)` (frozen, extra forbid): the 12 CSV fields (`fx_date: Optional[date]`,
    `retrieved: date`, `unit_qty: float > 0`) + `source_file: str`, `line: int` (set by the loader); properties
    `unit_price_usd -> float`, `is_comparable -> bool`, `category -> Optional[str]` (`cmp:<category>:…`),
    `ref -> str` (`f"{source_file}:{line}"`). Subclasses `MotorPriceRow, PropellerPriceRow, EscPriceRow,
    CellPriceRow, PackAssemblyPriceRow, GeneratorPriceRow, PayloadPriceRow, AvionicsPriceRow, ElectricalPriceRow,
    MaterialPriceRow` add the Task 2 attribute columns as Optional fields.
  - `PRICE_FILES: Final[dict[str, type[PriceRow]]]` (file name → model); `DEFAULT_PRICE_DIR: Final[Path]` (repo
    `data/prices`); `class PriceListError(ValueError)`.
  - `@dataclass(frozen=True) class PriceList: rows: tuple[PriceRow, ...]` with `exact(item_key: str) ->
    tuple[PriceRow, ...]`, `comparables(category: str) -> tuple[PriceRow, ...]`, `oldest() / newest() ->
    Optional[date]`.
  - `load_price_list(price_dir: Path) -> PriceList`; `default_price_list() -> PriceList` (reads
    `DEFAULT_PRICE_DIR` at call time so tests can monkeypatch it).

- [ ] **Step 1: Write the failing tests** (fixtures write CSVs into `tmp_path`)

```python
def test_repo_price_list_loads():                      # the researched files validate
    prices = load_price_list(DEFAULT_PRICE_DIR)
    assert prices.rows and all(r.source_url.startswith(("https://", "http://")) for r in prices.rows)
def test_row_without_source_or_date_is_refused(tmp_path):   # blank source_url / retrieved
    with pytest.raises(PriceListError, match=r"avionics\.csv:2.*source_url"): load_price_list(tmp_path)
def test_non_usd_row_needs_fx_date(tmp_path): ...      # EUR row, blank fx_date -> PriceListError "fx_date"
def test_usd_row_price_original_must_equal_price_usd(tmp_path): ...
def test_future_retrieved_date_is_refused(tmp_path): ...
def test_unknown_file_or_column_is_refused(tmp_path): ...   # data/prices/foo.csv; an extra column
def test_comparable_row_needs_its_attributes(tmp_path): ... # cmp:motor row without kv -> "kv"
def test_duplicate_item_vendor_product_is_refused(tmp_path): ...
def test_spreadsheet_saved_csv_loads(tmp_path):        # Review Focus 1: UTF-8 BOM, CRLF, trailing blank rows
    assert len(load_price_list(tmp_path).rows) == 1
def test_price_with_symbol_or_separator_is_refused(tmp_path):   # "$1,234.00" -> PriceListError with line 2
def test_unit_price_divides_by_unit_qty(tmp_path):     # price 10.00, unit_qty 5 -> unit_price_usd == 2.0
def test_exact_and_comparables_lookups(tmp_path):      # exact("CubePilot Here4") has 2 rows; comparables("motor")
```

- [ ] **Step 2: Run** `$PYTEST tests/test_price_list.py -v` — Expected: FAIL (`ModuleNotFoundError: src.tools.cost`).
- [ ] **Step 3: Implement** the models and `load_price_list` (read with `encoding="utf-8-sig"`, `newline=""`, skip
  rows whose every cell is blank; wrap every `ValidationError` as `PriceListError(f"{file}:{line}: {reason}")`).
- [ ] **Step 4: Run** `$PYTEST tests/test_price_list.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** — `feat: price list schema and validated loader` (+ trailers).

### Task 4: One price source — catalogue price text filled from the price list

**Files:**
- Modify: `src/schemas/avionics_catalog.py` (drop `_dated` price literals; `reference_price_usd` no longer passed),
  `src/schemas/payload_catalog.py` (drop the price column from `GIMBALS`; keep `QUOTE_ONLY`/`NOT_PUBLIC` constants for
  loading), `src/tools/database/matcher.py` (`AVIONICS_REFERENCE` keeps names only), `src/tools/database/seed_data.py`
  (`CATALOG_VERSION = 11`, comment "11: reference_price_usd filled from data/prices"), `src/tools/cost/price_list.py`,
  `tests/golden.py`, `tests/test_avionics_catalog.py`, `tests/test_payload_catalog.py`
- Test: `tests/test_catalogue_prices.py`

**Interfaces:**
- Consumes: `default_price_list()`, `PriceList.exact`.
- Produces: `reference_text(prices: PriceList, item_key: str) -> Optional[str]` — `"$267.59 (RobotShop, retrieved
  2026-12-02)"`, or `"$450.00–$546.00 (2 retailers, retrieved 2026-12-02)"`; None without an exact row.
  `seed_data.build_catalog()` fills `reference_price_usd` on every row via `model_copy`; `flight_controller_stack`
  fills its parts the same way (bundles: the components' summed range), falling back to `PRICE_NOT_FOUND` (the field
  is required there). `tests/golden.py`: `DISPLAY_ONLY_KEYS: Final = frozenset({"reference_price_usd"})`, stripped
  recursively in `_sizing_text` (R1).

- [ ] **Step 1: Write the failing tests**

```python
def test_catalogue_price_text_comes_from_the_price_list():
    prices = default_price_list()
    for table in ("gps_units", "airspeed_sensors", "power_modules", "rc_receivers", "telemetry_links", "payloads"):
        for row in catalog_rows(table):
            assert row.reference_price_usd == reference_text(prices, row.name), row.name
def test_no_price_literal_left_in_catalogue_sources():      # "_dated(" / "≈ $" absent from both catalogue modules
def test_price_list_never_changes_sizing_or_selection(tmp_path, monkeypatch):
    # g1 and g3 sized + selected with the real list and with an empty one (header-only copies of every file,
    # DEFAULT_PRICE_DIR monkeypatched, seed_data._cached_catalog.cache_clear() before each); the two
    # sizing.model_dump() and bom.model_dump() are equal after stripping DISPLAY_ONLY_KEYS
def test_golden_harness_ignores_display_only_price_text():  # _sizing_text unchanged when a nested price text differs
```

- [ ] **Step 2: Run** `$PYTEST tests/test_catalogue_prices.py -v` — Expected: FAIL (`reference_text` undefined).
- [ ] **Step 3: Implement** the fill and the harness exclusion; update the two catalogue tests to assert
  `reference_text` equality instead of literal strings.
- [ ] **Step 4: Run** `$PYTEST tests/test_catalogue_prices.py tests/test_avionics_catalog.py tests/test_payload_catalog.py tests/test_layout_golden.py tests/test_database.py -v` and `git diff --quiet master -- tests/data/golden` — Expected: PASS, exit 0.
- [ ] **Step 5: Commit** — `refactor: catalogue reference prices come from the price list` (+ trailers).

### Task 5: Pricing rules — exact, bundles and comparables

**Files:**
- Create: `src/schemas/cost.py`, `src/tools/cost/rules.py`, `src/tools/cost/comparables.py`, `src/tools/cost/parts.py`
- Test: `tests/test_cost_rules.py`

**Interfaces:**
- Consumes: `PriceList`, `PriceRow`.
- Produces:
  - `src/schemas/cost.py`: `CostBasis = Literal["exact", "comparables", "kit"]`; `CostGroup = Literal["propulsion",
    "energy", "avionics", "payload", "airframe", "wiring", "ground"]`; `PriceSource` (frozen: `ref, vendor, product,
    price_usd, unit_qty, source_url, retrieved`); `CostLine` (frozen: `label, item, group, quantity: float > 0, unit,
    cost_low_usd/cost_high_usd: Optional[float ≥ 0], cost_basis: Optional[CostBasis], cost_sources: tuple[str, ...],
    cost_flags: tuple[str, ...], bom_field: Optional[str]`; validator: both figures or neither, low ≤ high, a figure
    needs a basis and ≥ 1 source); `CostTotals` (`air_vehicle_low_usd, air_vehicle_high_usd, ground_kit_low_usd,
    ground_kit_high_usd, lines_not_priced: int ≥ 0, excludes_airframe: bool, oldest_price, newest_price:
    Optional[date]`); `CostEstimate` (`format_version: Literal[1] = 1, lines, totals, sources:
    tuple[PriceSource, ...], basis_note: str`; validator: every line's source ref is in `sources`);
    `BASIS_NOTE: Final[str]` ("One aircraft, retail USD, excluding shipping, tax, labour, tooling, certification and
    spares; the ground kit is listed separately; the RC transmitter is the operator's own.").
  - `rules.py`: `@dataclass(frozen=True) class Priced: low_usd, high_usd: float; basis: CostBasis; sources:
    tuple[PriceRow, ...]; flags: tuple[str, ...]`; `exact_price(rows) -> Optional[Priced]` (min–max unit price over
    retailers); `bundle_price(parts: Sequence[Optional[Priced]]) -> Optional[Priced]` (sum; None if any part None);
    `comparable_price(matches: Sequence[tuple[PriceRow, float]]) -> Optional[Priced]` (the `MAX_COMPARABLES`
    smallest distances; widened by `FEW_COMPARABLES_WIDENING` below `MIN_UNWIDENED_COMPARABLES`, flag
    `"few comparables (n): range widened ±25%"`; always flag `"comparable-based"`); `scaled(p: Priced, quantity:
    float) -> Priced`; `line(label, item, group, quantity, unit, priced: Optional[Priced], bom_field=None,
    flags=()) -> CostLine` (None → "no estimate" line; an `inc. VAT` source note adds "price includes VAT", R12).
  - `comparables.py` constants (basis comment each): `STATOR_DIAMETER_TOLERANCE_MM = 3.0` ("±1 stator size"),
    `STATOR_HEIGHT_TOLERANCE_MM = 4.0`, `KV_BAND = 0.25`, `MOTOR_POWER_BAND = 0.30` (parts with no stator code),
    `PROP_DP_TOLERANCE = 0.10` (spec), `ESC_CURRENT_BAND = (1.0, 1.5)`, `ESC_VOLTAGE_HEADROOM = 2.0`,
    `CELL_CAPACITY_BAND = 0.15`, `PACK_SERIES_BAND = 4`, `GENERATOR_POWER_BAND = 0.30`, `PAYLOAD_MASS_BAND = 0.40`,
    `DATALINK_RANGE_BAND = 0.50`, `STATOR_CODE = re.compile(r"(\d{2,3})(\d{2})-\d+KV$")`,
    `CELL_FORMAT = re.compile(r"18650|21700|4680|pouch")`. Matchers, each `-> tuple[tuple[PriceRow, float], ...]`
    (row, normalised key distance): `motor_matches(part: CruiseMotor | VtolMotor, prices)`,
    `propeller_matches(part: Propeller, prices)` (D and P each within ±10 %, `folding` equal),
    `esc_matches(part: Esc, prices)`, `cell_matches(part: Cell, prices)` (same chemistry and format, Ah = Wh ÷
    nominal V within ±15 %), `pack_assembly_matches(chemistry: str, series: int, prices)` (max_series in
    [S, S + 4]), `generator_matches(part: IceGenerator, prices)` (same fuel), `payload_matches(part: Payload, prices)`
    (same sensor type, catalogue mass ±40 %), `datalink_matches(part: TelemetryLink, prices)`,
    `companion_matches(prices)` (every `cmp:companion:` row, distance 0).
  - `parts.py`: `BUNDLES: Final[dict[str, tuple[str, ...]]]` — ARK stack name → (`ARK Jetson PAB Carrier`,
    `ARK Electronics ARKV6X`, `NVIDIA Jetson Orin NX 16 GB module`); each "(assumed pair)" air and ground name →
    (radio name, `Doodle Labs Boost S-Band` / `C-Band`). `price_part(part: BaseModel, prices: PriceList) ->
    Optional[Priced]`: bundle if keyed, else exact rows for the catalogue name (payload name with `EDITED_SUFFIX`
    stripped), else the part kind's comparables, else None. `price_key(key: str, prices) -> Optional[Priced]`
    (exact or bundle only, for ground units and electrical keys).

- [ ] **Step 1: Write the failing tests** (fixture price lists built in-memory)

```python
def test_exact_single_retailer_is_a_point():           # 267.59 -> (267.59, 267.59), basis "exact"
def test_exact_several_retailers_give_min_max():       # 450, 546 -> (450, 546); scaled(.., 4) -> (1800, 2184)
def test_three_comparables_are_not_widened():          # 100, 140, 120 -> (100, 140), flags == ("comparable-based",)
def test_two_comparables_are_widened():                # 100, 140 -> (75.0, 175.0), "few comparables (2)" flag
def test_one_comparable_is_widened():                  # 100 -> (75.0, 125.0)
def test_no_comparables_is_no_estimate():              # line(...) has None figures, flags include "no estimate"
def test_more_than_four_takes_the_closest():           # 6 matches -> the 4 smallest distances are the sources
def test_motor_key_stator_and_kv_band():               # 2212-966KV matches a 2212 1000KV, not a 2216 or 1400KV
def test_axial_motor_matches_by_power():               # no stator code -> rated_power_w within ±30 %
def test_prop_key_dp_within_ten_percent_and_folding(): # 10x8 matches 11x8.5 (D +10 %, P +6.25 %);
                                                       #   not 12x8 (D +20 %), not a folding 10x8
def test_cell_key_chemistry_format_capacity():
def test_bundle_sums_components_and_fails_if_one_missing():
def test_edited_payload_is_priced_as_its_product():    # Review Focus 2: "SIYI ZR10 (edited)" -> SIYI ZR10 rows
def test_cost_line_refuses_a_figure_without_a_source(): # CostLine(low=1, high=2, sources=()) -> ValidationError
```

- [ ] **Step 2: Run** `$PYTEST tests/test_cost_rules.py -v` — Expected: FAIL (imports).
- [ ] **Step 3: Implement** the three modules (distance = sum of each key's relative deviation; ties by price).
- [ ] **Step 4: Run** `$PYTEST tests/test_cost_rules.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** — `feat: exact, bundle and comparable pricing rules` (+ trailers).

### Task 6: Kit quantities and the kit pricing rule

**Files:**
- Create: `src/schemas/kit_quantities.py`, `src/tools/fabrication/kit_quantities.py`, `src/tools/cost/kit_pricing.py`
- Modify: `src/schemas/kit_files.py` (`QUANTITIES_FILE: Final = "quantities.json"`; docstring layout line),
  `src/tools/fabrication/kit_export.py` (`_write_kit_files` writes it; `remove_kit_files` deletes it; `KitFiles`
  gains `quantities: Optional[Path] = None`)
- Test: `tests/test_kit_quantities.py`, `tests/test_cost_kit.py`

**Interfaces:**
- Produces:
  - `KitQuantities` (frozen: `format_version: Literal[1] = 1, bed_width_m, bed_height_m, sheets: tuple[SheetUse, ...]
    (stock, thickness_m, nested_sheets: int ≥ 1), tubes: tuple[TubeUse, ...] (od_m, id_m, length_m — summed per
    OD/ID; id 0 = rod), strips: tuple[StripUse, ...] (kind, width_m, height_m, length_m), film_m2, balsa_sheets:
    tuple[AreaUse, ...] (thickness_m, area_m2 — fuselage cover and D-box by thickness), overwrap_m2,
    overwrap_g_m2, foam: tuple[FoamUse, ...] (kind, volume_m3)`).
  - `kit_quantities(kit: Kit, settings: FabricationSettings, placements: Mapping[str, Sequence[Placement]]) ->
    KitQuantities`; overwrap cloth = `layers × π × od_m × OVERWRAP_LAP_SIDES (2) × lap_m`.
  - `kit_pricing.py`: `bought_sheets(nested: int, bed_w_m: float, bed_h_m: float, retail_w_m: float, retail_h_m:
    float) -> tuple[int, Optional[str]]` — fit = max over the two orientations of ⌊retail_w/bed_w⌋·⌊retail_h/bed_h⌋;
    fit ≥ 1 → ⌈nested ÷ fit⌉; fit = 0 → `nested` with flag `"laser bed larger than the retail sheet"` (spec §5.2).
    Material keys: `sheet:<stock_slug(stock)>`, `balsa-sheet:<t_mm:g>mm`, `tube:carbon:<od:g>x<id:g>`,
    `rod:carbon:<od:g>`, `strip:balsa:<w:g>x<h:g>`, `film:covering`, `cloth:carbon:<g_m2:g>gsm`, `foam:epp-<kind>`,
    and the allowance bundle `KIT_ALLOWANCE_KEYS = ("allowance:glue", "allowance:fasteners")` (one each per kit).
    Per-metre items: unit price ÷ `length_m`; per-area items: ÷ `area_m2` (film, cloth) or whole retail sheets
    ⌈area ÷ sheet area⌉ (balsa sheet); foam: ⌈volume ÷ block `volume_l`⌉ blocks. `kit_lines(q: KitQuantities, prices:
    PriceList) -> tuple[CostLine, ...]` (group "airframe", basis "kit", one line per key); `no_kit_line(reason: str)
    -> CostLine` (label "Airframe materials", item `f"no kit — not priced ({reason})"`, flag `NO_KIT_FLAG`).
  - `read_kit_quantities(kit_dir: Path) -> Optional[KitQuantities]` (None when the file is absent;
    `CostEstimateError` when unreadable).

- [ ] **Step 1: Write the failing tests**

```python
def test_g1_kit_quantities_match_its_nesting(kit):     # tests/test_kit_quantities.py, fixture as test_fabrication_export
    q = kit_quantities(kit, S, nest(kit.parts, S))
    assert {s.stock: s.nested_sheets for s in q.sheets}["Birch ply 3 mm"] == 2
    assert sum(t.length_m for t in q.tubes) == pytest.approx(sum(t.length_m for t in kit.tubes))
def test_export_writes_and_removes_quantities_json(kit, tmp_path):   # file round-trips; remove_kit_files deletes it
def test_bought_sheets_several_beds_per_retail_sheet():  # 1220x610 retail, 600x400 bed, 4 nested -> (2, None)
def test_bought_sheets_bed_larger_than_retail():         # 300x300 retail, 4 nested -> (4, flag)
def test_tube_priced_per_metre():                        # 8x6 listing 1.0 m $10 -> 2.35 m kit -> (23.5, 23.5)
def test_missing_material_row_is_no_estimate():          # kit line None figures, "no estimate"
def test_allowance_bundle_one_each_per_kit():
def test_no_kit_line_carries_the_reason():
```

- [ ] **Step 2: Run** `$PYTEST tests/test_kit_quantities.py tests/test_cost_kit.py -v` — Expected: FAIL (imports).
- [ ] **Step 3: Implement**; keep `kit_export.py` under 800 lines (the builder lives in `kit_quantities.py`).
- [ ] **Step 4: Run** `$PYTEST tests/test_kit_quantities.py tests/test_cost_kit.py tests/test_fabrication_export.py tests/test_layout_golden.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** — `feat: kit quantities file and kit pricing by bought sheet` (+ trailers).

### Task 7: Wiring quantities and pricing

**Files:**
- Create: `src/tools/cost/wiring_runs.py`, `src/tools/cost/wiring_pricing.py`
- Test: `tests/test_cost_wiring.py`

**Interfaces:**
- Consumes: `estimated_runs`, `wiring_geometry` (`src/tools/electrical/wiring_estimate.py`), `sizing_booms`,
  `Geometry` (`src/tools/sizing/mass_model.py`), `layout_spec`, `supply_of`, `payload_spec`, `catalog_rows`,
  `CONNECTIONS_COLUMNS`, `run_set` names (`DC_DC`, `CURRENT_SENSOR`, `JST_GH`, `SERVO_PLUG`, `PM_CABLE`),
  `is_regulator`, `HV_CONNECTOR`, `OVER_CURRENT_CONNECTOR`.
- Produces:
  - `RunRow` (frozen dataclass: `from_part, to_part, voltage_v, current_a: Optional[float], gauge_awg: int,
    length_m, connector, conductors: int, kind`); `estimate_run_rows(sizing: SizingOutput, req:
    OperationalRequirements) -> tuple[RunRow, ...]` (R8: rotors 4 for a quadplane, propeller diameter from the
    matched cruise propeller's catalogue row; `()` when `sizing.propulsion_match` or `avionics_set` is None);
    `read_connection_table(path: Path) -> tuple[RunRow, ...]` (`CostEstimateError` on a bad header/row);
    `parse_awg(text: str) -> int` (inverse of `awg_text`: `"2/0"` → −1).
  - `wiring_lines(runs: Sequence[RunRow], prices: PriceList, routed: bool) -> tuple[CostLine, ...]`: one "Wire <awg>
    AWG silicone" line per gauge with Σ length × conductors > 0 (key `wire:silicone:<awg_text>`, unit "m"); one
    "Connector <name>" line per connector class (`CONNECTOR_PAIRS_PER_RUN = 1`, keys `connector:<name>`,
    `JST_GH` → `connector:JST-GH`, `SERVO_PLUG` → `connector:servo-plug`; `PM_CABLE` not priced); builder-supplied
    lines (group "wiring"): each regulator (need W = current × voltage of the regulator→part run, input = voltage of
    the run into it; `REGULATOR_POWER_HEADROOM = 4.0`), the DC-DC converter, the current sensor, and HV / over-current
    connector pairs grouped by identical rating — comparables if any, else "no estimate" with flag
    `"builder-supplied"`. Every line flagged `"estimate run set"` when `routed` is False (spec §5.3).

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("case", list(CASES))
def test_rebuilt_estimate_run_set_matches_sizing(designs, case):   # R8, all seven references
    sizing, _ = designs[case]
    rows = estimate_run_rows(sizing, CASES[case])
    assert sum(...mass of the same runs...) == pytest.approx(sizing.estimated_wiring_kg, rel=1e-9)
def test_g1_wire_metres_and_connectors(designs):      # gauges {12, 18, 26}; XT60 x2, XT30 x4, JST-GH x5, servo x5
def test_connection_table_round_trips(tmp_path):      # write_connections_csv -> read_connection_table == rows
def test_parse_awg_inverts_awg_text():                # for awg in (26, 12, 0, -1)
def test_zero_length_runs_and_module_cable_add_no_lines(designs):   # Review Focus 4 (g2: a 6 AWG run of 0 m)
def test_regulators_are_builder_supplied_lines(designs):            # g1: two regulator lines, flag "builder-supplied"
def test_g3_hv_connectors_grouped_by_rating(designs):
def test_estimate_flag_only_without_routed_table():
```

- [ ] **Step 2: Run** `$PYTEST tests/test_cost_wiring.py -v` — Expected: FAIL (imports).
- [ ] **Step 3: Implement** (`estimate_run_rows` keeps the `WireRun` masses available to the test via a helper
  `estimate_wire_runs(sizing, req) -> tuple[WireRun, ...]` that `estimate_run_rows` maps).
- [ ] **Step 4: Run** `$PYTEST tests/test_cost_wiring.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** — `feat: wiring and connector pricing from the run set` (+ trailers).

### Task 8: The estimate, the `cost.json` snapshot and the pipeline hooks

**Files:**
- Create: `src/tools/cost/estimate.py`, `src/tools/cost/snapshot.py`
- Modify: `src/pipeline.py` (`DesignRun.cost: Optional[CostEstimate] = None`; `_execute` prices after the run's
  other files), `src/agent/nodes.py` (`compile_report` prices before `_report_inputs`), `src/agent/graph.py`
  (initial state), `src/schemas/state.py` (`DesignState.cost_estimate: Optional[CostEstimate]`)
- Test: `tests/test_cost_estimate.py`

**Interfaces:**
- Consumes: Tasks 5–7.
- Produces:
  - `estimate_cost(req: OperationalRequirements, sizing: SizingOutput, bom: SelectedBOM, cad:
    Optional[CADArtifacts], prices: PriceList) -> CostEstimate`. Lines in this order: BOM lines (`bom_field` set;
    lift parts × `vtol_motor_count`; battery as R7 with cells × `series × parallel` from the `cells` catalogue row;
    no `cell_name` → cells line "no estimate"), wiring (routed table when `cad.connections_path` exists, else
    `estimate_run_rows`), airframe (`kit_lines` when `cad.kit_dir` has `quantities.json`, else `no_kit_line` with
    `cad.kit_warning`, "kit folder predates quantities.json — re-run to price", or "aero/CAD stage not run"), ground
    kit (the datalink's `ground_unit_name`, group "ground"). Totals per R11; `sources` = every row any line cites;
    `oldest_price/newest_price` over those sources.
  - `snapshot.py`: `COST_FILE: Final = "cost.json"`; `price_run(out_dir: Path, req, sizing, bom: Optional
    [SelectedBOM], cad: Optional[CADArtifacts], prices: Optional[PriceList] = None) -> tuple[Optional[CostEstimate],
    Optional[str]]` — `(None, None)` without a BOM; on `CostEstimateError`/`PriceListError` returns
    `(None, f"Cost not estimated: {exc}")` and writes nothing (R10); `load_cost(out_dir: Path) ->
    Optional[CostEstimate]`.
  - `compile_report` returns `cost_estimate` in its update and passes it to `ReportInputs.cost` (Task 9); its warning
    joins the run warnings.

- [ ] **Step 1: Write the failing tests**

```python
def test_g1_sizing_only_estimate(designs):            # excludes_airframe; wiring lines flagged "estimate run set";
    est = estimate_cost(CASES["g1"], *designs["g1"], None, default_price_list())
    assert est.totals.excludes_airframe and est.totals.air_vehicle_low_usd <= est.totals.air_vehicle_high_usd
def test_not_priced_count_excludes_the_no_kit_line():
def test_ground_kit_is_separate_from_air_vehicle_total():   # Mini Mesh Rider ground unit only in ground_kit_*
def test_snapshot_round_trips_and_ignores_later_price_edits(tmp_path):  # load_cost == written, unchanged after a
                                                                        #   CSV edit
def test_legacy_bom_is_priced_without_crashing():     # Review Focus 3: tests/data/kit_designs/g1/bom.json (fixed
                                                      #   pack, no ESC) -> pack "no estimate", no exception
def test_refused_kit_excludes_airframe_but_uses_routed_table(tmp_path):  # Review Focus 5: CADArtifacts with
    # kit_dir=None, kit_warning set, connections_path -> written table: airframe line names the warning, wiring
    # lines lack the "estimate run set" flag
def test_bad_price_list_becomes_a_warning(tmp_path, monkeypatch):     # R10: no cost.json, warning text
def test_pipeline_writes_cost_json_and_keeps_sizing(tmp_path):        # run_design(G1, with_aero_cad=False):
    # cost.json present; sizing.json == size_aircraft(G1) dump; bom.json == select_bom dump
```

- [ ] **Step 2: Run** `$PYTEST tests/test_cost_estimate.py -v` — Expected: FAIL (imports).
- [ ] **Step 3: Implement** (each builder < 50 lines; `estimate.py` < 400).
- [ ] **Step 4: Run** `$PYTEST tests/test_cost_estimate.py tests/test_pipeline.py tests/test_agent.py tests/test_agent_outputs.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** — `feat: cost estimate snapshot written at the end of each run` (+ trailers).

### Task 9: Parts list, report, PDF and the saved design

**Files:**
- Create: `src/ui/cost_presenters.py`
- Modify: `src/ui/presenters.py` (`bom_rows(bom, cost=None)`; "Ref. price" → `COST_COLUMN = "Cost (USD)"`; drop
  `_part_price` and the `PRICE_NOT_FOUND`/`NO_PRICE` uses), `src/ui/app.py` (parts tab: cost column, summary table,
  detail expander, footnote caption), `src/ui/agent_service.py` (`AgentRunView.cost: Optional[CostEstimate] = None`
  from `state["cost_estimate"]`), `src/ui/design_archive.py` (`DesignRecord.cost: Optional[CostEstimate] = None`),
  `src/agent/report.py` (`ReportInputs.cost`, `cost_section`, cost totals in `facts`), `tests/test_avionics_report.py`
- Test: `tests/test_cost_ui.py`

**Interfaces:**
- Consumes: `CostEstimate`, `CostLine.bom_field`.
- Produces: `NOT_PRICED_TEXT: Final = "not priced — re-run to price"`; `money(usd: float) -> str` (2 decimals below
  `CENTS_BELOW_USD = 10`, else whole dollars with thousands separators); `cost_text(low, high) -> str`
  ("$1,200 – $1,450"; "no estimate" when None); `cost_cell(cost: Optional[CostEstimate], bom_field: str) -> str`
  (sum of that field's lines; "no estimate" if none priced; `"<range> + not priced"` if mixed; `NOT_PRICED_TEXT`
  when `cost` is None); `cost_summary_rows(cost) -> list[dict[str, str]]` (subtotal per group in
  `CostGroup` order, then "Air-vehicle total" with "(excludes airframe)" when flagged, "N lines not priced", "Ground
  kit"); `cost_detail_rows(cost) -> list[dict[str, str]]` (Line | Group | Qty | Cost (USD) | Basis | Sources |
  Flags); `cost_footnote(cost) -> str` (`BASIS_NOTE` + "oldest price <date>"). `report.cost_section(inputs) ->
  list[str]` ("## Cost estimate", summary table, detail table, footnote; `NOT_PRICED_TEXT` when cost is None).

- [ ] **Step 1: Write the failing tests**

```python
def test_cost_column_replaces_ref_price(est, bom):    # "Ref. price" not in rows[0]; rows[0]["Cost (USD)"] == cost_cell
def test_saved_design_without_cost_says_not_priced(bom):   # bom_rows(bom, None) cost cells == NOT_PRICED_TEXT
def test_money_formats():                             # money(1234.5) == "$1,235"; money(1.234) == "$1.23"
def test_summary_has_group_subtotals_totals_and_ground_kit(est):
def test_footnote_states_basis_and_oldest_date(est):
def test_report_has_cost_section(est):                # render(...) contains "## Cost estimate" and the total range
def test_pdf_renders_the_cost_tables(est):            # markdown_flowables(report) holds a Table whose header row has
                                                      #   "Cost (USD)"
def test_old_design_record_without_cost_loads():      # DesignRecord.model_validate(json without "cost")
def test_view_carries_the_saved_cost():               # to_view(state with cost_estimate).cost == est
```

- [ ] **Step 2: Run** `$PYTEST tests/test_cost_ui.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement**; update `tests/test_avionics_report.py:63` to the cost column.
- [ ] **Step 4: Run** `$PYTEST tests/test_cost_ui.py tests/test_ui.py tests/test_avionics_report.py tests/test_report_pdf.py tests/test_design_archive.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** — `feat: cost column, subtotals and footnote in the parts list, report and PDF` (+ trailers).

### Task 10: Refresh check CLI

**Files:**
- Create: `src/tools/cost/refresh.py`
- Modify: `src/tools/cost/price_list.py` (`main(argv: Optional[Sequence[str]] = None) -> int` and
  `if __name__ == "__main__"`)
- Test: `tests/test_price_refresh.py`

**Interfaces:**
- Produces: `STALE_AFTER_DAYS: Final = 180`; `URL_TIMEOUT_S: Final = 10.0`; `USER_AGENT: Final =
  "price-list-check"`; `RefreshReport` (frozen: `stale: tuple[PriceRow, ...], unpriced: tuple[str, ...],
  unresolved: tuple[tuple[PriceRow, str], ...]`); `stale_rows(prices, today: date, max_age_days: int) ->
  tuple[PriceRow, ...]`; `unpriced_catalogue_rows(prices) -> tuple[str, ...]` (every `build_catalog()` row whose
  `price_part` is None, as `"<table>: <name>"`); `url_problem(url: str) -> Optional[str]` (HEAD, GET on 405, None
  when 2xx/3xx; reason text otherwise); `check(prices, today, max_age_days, network: bool) -> RefreshReport`;
  `format_report(report) -> str`. CLI: `python -m src.tools.cost.price_list --check [--max-age-days N] [--network]`
  prints the report, exits 1 when any row is stale or unresolved, else 0; never writes a file.

- [ ] **Step 1: Write the failing tests**

```python
def test_rows_older_than_the_limit_are_stale():       # retrieved today-181 is stale, today-180 is not
def test_unpriced_catalogue_rows_are_listed():         # empty list -> every catalogue row listed
def test_network_check_reports_dead_urls(monkeypatch): # urlopen patched: 404 -> "HTTP 404"; URLError -> its reason
def test_cli_exit_codes(capsys, tmp_path, monkeypatch):  # stale row -> 1; fresh list -> 0; no network by default
def test_check_never_rewrites_the_price_files(tmp_path): # file bytes unchanged after main(["--check"])
```

- [ ] **Step 2: Run** `$PYTEST tests/test_price_refresh.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** (`urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})`).
- [ ] **Step 4: Run** `$PYTEST tests/test_price_refresh.py -v` and `$PY -m src.tools.cost.price_list --check` — Expected: PASS; the CLI prints the unpriced rows and exits 0.
- [ ] **Step 5: Commit** — `feat: price list refresh check` (+ trailers).

### Task 11: Validation — every reference priced, the G1 worked example, no golden change

**Files:**
- Create: `tests/test_cost_references.py`, `docs/research/2026-12-02-g1-cost-worked-example.md`
- Modify: `README.md` (one paragraph: what the cost estimate is, its basis, `--check`)

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("case", list(CASES))
def test_every_reference_design_gets_a_cost_range(designs, case):
    est = estimate_cost(CASES[case], *designs[case], None, default_price_list())
    assert 0 < est.totals.air_vehicle_low_usd <= est.totals.air_vehicle_high_usd
    assert est.totals.excludes_airframe            # sizing-only (no CAD): no kit in this path
    assert "## Cost estimate" in report.render(_inputs(case, est), report.fallback_narrative(_inputs(case, est), "t"))
@pytest.mark.parametrize("case", list(CASES))
def test_no_figure_without_a_dated_source(designs, case):   # every priced line: sources resolve to PriceSource rows
    # with source_url and retrieved; every unpriced line is counted in lines_not_priced (R11)
def test_g1_worked_example_matches_the_estimate(designs):   # parse the doc's per-line table and its
    # "Air-vehicle total: $X – $Y" line; each equals the estimate within $0.01
def test_g1_kit_airframe_is_priced(kit):                    # host: the g1 kit (fixture as test_fabrication_export)
    lines = kit_lines(kit_quantities(kit, S, nest(kit.parts, S)), default_price_list())
    assert lines and all(l.cost_low_usd is not None and l.cost_basis == "kit" for l in lines)   # none "no estimate"
@pytest.mark.docker
@pytest.mark.parametrize("case", ["g1", "g1_vtail", "g1_epp_hand"])
def test_g1_kits_price_their_airframe(tmp_path, case):      # run_design(CASES[case]) with aero/CAD: cost.json has
    # airframe lines from kit/quantities.json, every one priced; excludes_airframe False; airframe subtotal > 0
```

- [ ] **Step 2: Run** `$PYTEST tests/test_cost_references.py -v` — Expected: FAIL on the worked-example test (no doc).
- [ ] **Step 3: Write the worked example by hand**: for G1 (sizing-only) each line — part, quantity, rule, the
  sources (retailer, URL, date), low and high, the arithmetic for comparables and widening — then the subtotals, the
  air-vehicle total, the ground kit and the not-priced count; check every figure against the CSV rows, not the code.
- [ ] **Step 4: Run** the full suite `$PYTEST tests -q`, then `git diff --quiet master -- tests/data/golden && echo golden-unchanged` — Expected: all pass (docker tests skipped on the host); prints `golden-unchanged`.
- [ ] **Step 5: Commit** — `test: cost estimate validation and the G1 worked example` (+ trailers).

---

## Self-review (done while writing)

- **Spec coverage:** §5.1 → Tasks 1–4 (CSV per category, validation, migration, sheet sizes in `materials.csv`
  columns); §5.2 → Tasks 5–7; §5.3 → Tasks 6–8 (no-kit line, estimate run set); §5.4 → Tasks 5, 7, 8; §5.5 → Tasks 8–9;
  §5.6 → Tasks 1–2 (+ R2/R3), ground kit Task 8; §5.7 → Task 10; §5.8 → Task 11; §6 → Global Constraints, Task 4
  non-interference test, Task 8 pipeline test, Task 11 golden check.
- **Type consistency:** `Priced`, `PriceList.exact/comparables`, `price_part`, `price_key`, `CostLine.bom_field`,
  `RunRow`, `KitQuantities`, `CostEstimateError` (Task 3's `__init__.py`, used by Tasks 6–8) checked across tasks.
- **Review Focus:** each of the five lines has its test in the owning task (Tasks 3, 5, 7, 8).

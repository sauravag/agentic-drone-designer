# Bill-of-Materials Cost Estimate — Design

Status: approved by the user (2026-12-02). Builds after electrical/avionics phase 2 merges (user, 2026-11-27).

## 1. Intent and why

The bill-of-materials cost is an important factor in designing a drone (user, 2026-11-27). Every design should
carry an honest estimate of what its parts cost: named parts from real retail prices on the internet, and parts
with no public price (generic catalogue parts, quote-only payloads and datalinks) from comparables, shown as a range.

## 2. Goals, non-goals, anti-goals

Goals
- A low–high cost range per BOM line and in total, for every design, in the parts list (UI), the report, the PDF
  and `bom.json`.
- Every figure traceable to a dated, sourced price, or to named comparables that are themselves dated and sourced.
- A price list stored in the repo that a person can review and update in a diff.

Non-goals (user, 2026-11-27: "A — reported")
- Cost does not drive part selection or sizing. No budget limit or cost objective (they can come later).
- No live web lookups during a design run.
- No shipping, tax, import duty, labour, tooling, certification or spares.

Anti-goals
- An invented figure. A price with no source is "price not found"; a range with no comparables is "no estimate".
- A single number presented as precise. Totals are always ranges.
- Stale prices passed off as current: every price shows its date, and the refresh check flags old entries.

## 3. Basis (user, 2026-11-27)

One aircraft (air vehicle), retail USD, excluding shipping, tax and labour. The datalink ground unit is listed in a
separate "ground kit" subtotal, not in the air-vehicle total (see §5.6).

## 4. Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A (chosen) | Researched price list in the repo; each line priced by an exact match, comparables, or kit quantities | Repeatable, reviewable in git; needs periodic re-research |
| B | Live web price lookup per run | Always current, but non-repeatable, slow, fragile, and can't be audited |
| C | Fixed cost-per-kg or per-category factors | Simple, but not traceable to real parts and hides the spread |

The user chose A: "Researched list in repo" (2026-11-27).

## 5. Design

### 5.1 Price list (in the repo)
- One data file per category under `data/prices/` (CSV — editable without code; my call, see §8), loaded and
  schema-validated at catalogue build. Each row: `item_key`, `vendor`, `product`, `price_usd`, `currency_original`,
  `price_original`, `fx_date`, `source_url`, `retrieved` (YYYY-MM-DD), `notes`.
- Non-USD prices are converted at a recorded rate and date (stored in the row), never at run time.
- A row without `source_url` and `retrieved` fails validation.
- Existing price text already in the catalogue (avionics `reference_price_usd`, payload `QUOTE_ONLY` /
  `NOT_PUBLIC`, flight-controller reference prices) is migrated into the price list, so there is one source.
  The `reference_price_usd` schema fields stay (saved designs must load) but are no longer authored: the parts
  list's "Ref. price" column is replaced by the cost column, and catalogue rows are filled from the price list.
  (My call.)
- Retail sheet sizes per sheet stock (ply/balsa thickness) are recorded in the price list rows (the laser-bed size
  in the nesting settings is not a retail size). (My call.)

### 5.2 How each BOM line is priced (three rules, one per line)
1. **Exact match** — a named product with its own sourced price (Here4, Cube Orange+, …): low = high = the price,
   unless several retailers were recorded, in which case low–high is their min–max.
2. **Comparables** — generic catalogue parts (motors by size class and KV, propellers by diameter × pitch, ESCs by
   current and voltage, cells by chemistry and format, generators by power class) and quote-only items (payload
   gimbals, datalinks with no public price): 2–4 real comparable products, each dated and sourced, matched by a
   documented key (e.g. motor stator class ±1 size and a KV band; prop D×P within ±10 %). Range = min–max of the
   comparables, widened by a named factor when fewer than 3 comparables exist (user, 2026-11-27: "widened if
   few"). The line is flagged "comparable-based" and lists its comparables.
3. **Kit quantities** — airframe materials priced per unit × the kit's quantities: plywood and balsa by sheet
   (sheets used from the nesting, not raw area, since you buy whole sheets), carbon tube by metre per OD/ID, carbon
   strip/rod by metre, covering film by m², carbon overwrap cloth by m², EPP foam by block or litre, glue and
   fasteners as a priced allowance. Wiring and connectors from the connection table (metres per gauge, connector
   count per type). Bought sheets per stock = ceil(nested bed-sheets ÷ bed-sheets that fit on one retail sheet),
   at least one per nested sheet when a bed is larger than the retail sheet. (My call.)

Battery packs are priced as their cells × count plus a named pack-assembly allowance (BMS/balance lead/wrap),
comparable-based. Hybrid fuel is not part of the BOM.

### 5.3 Designs without a kit, and runs without the CAD stage
The kit and the routed connection table exist only after the aero/CAD stage (OpenVSP; Docker). Two cases, one
rule (my call):
- No kit (G2/G3 today, or the CAD stage not run): the airframe line is "airframe materials: no kit — not priced"
  with the reason, and the total is labelled "excludes airframe". No per-kg guess (anti-goal).
- Wiring without a routed table: priced from sizing's wiring estimate (the same run set phase 2 uses), flagged
  "estimate run set"; with a routed table, from the table.

### 5.4 Missing data
- No exact price and no comparables → the line shows "no estimate", and the totals say "N lines not priced"
  rather than silently dropping them.
- Builder-supplied items introduced by phase 2 (HV sensing, DC-DC, HV connectors, current sensor) are priced by
  comparables if any are recorded, else "no estimate", flagged.

### 5.5 Outputs
- Cost is computed once at the end of the run (after CAD when it runs) and saved as a snapshot in a new
  `cost.json` beside `bom.json` (bom.json is written before the kit exists), recording the price-list date range.
  A saved design shows its saved cost; a design saved before this feature shows "not priced — re-run to price".
  The snapshot never changes when the price list is updated; re-running prices it afresh. (My call.)
- `cost.json`: per line `cost_low_usd`, `cost_high_usd`, `cost_basis` (exact / comparables / kit), `cost_sources`
  (refs into the price list), `cost_flags`; plus totals (air vehicle, ground kit, lines not priced, excludes
  airframe flag, price-list date range).
- Parts list (UI) and report/PDF: a cost column "low – high" per line, subtotals by group (propulsion, energy,
  avionics, payload, airframe, wiring), the totals, and a footnote stating the basis (§3) and the oldest price date.
- Saved designs and older records still load (new fields optional).

### 5.6 First-build research scope (user, 2026-12-02: "Reference designs first")
- Research 2–4 dated, sourced comparables for the generic parts the seven reference designs actually select,
  plus an exact price for every named product already in the catalogue (avionics, flight controllers, payloads).
- Every other catalogue row shows "no estimate" until researched; the refresh check lists rows still unpriced.
- Ground kit: the datalink's ground unit (from the catalogue, incl. the assumed Boost on Boost pairs) only; an RC
  transmitter is the operator's own and is not priced. (My call.)

### 5.7 Refresh check
- `python -m src.tools.cost.price_list --check` lists rows older than a named age (e.g. 180 days) and, with an
  optional network flag, rows whose source URL no longer resolves, so a person re-researches them. It never
  rewrites prices by itself.

### 5.8 Validation
- Every reference design gets a cost range in the report; tests pin the rules (exact, comparables with widening,
  kit quantities by sheet, no-kit label, not-priced count) and that no line has a figure without a source.
- A hand-checked worked example (G1 electric) in the docs: each line, its source, the total.

## 6. Constraints
- Never invent a figure; every price dated and sourced (standing rule).
- Cost is reported only; it must not change any sizing, selection or golden output.
- Files ≤ 800 lines; new code under `src/tools/cost/`; schema-validated data; no secrets.

## 7. Left to the builder
- The exact comparable-matching keys and widening factor (named constants with a short basis).
- Sheet sizes per stock (from the kit's nesting settings).
- The UI layout of the cost column and subtotals; how the PDF fits the extra column.

## 8. My calls (for the user to check)
- Price list as CSV files in `data/prices/` (not Python), so prices can be edited without touching code — this
  also answers the open offer about an editable catalogue file, for prices.
- Ground-side items in a separate ground-kit subtotal, not in the air-vehicle total.
- Materials bought by whole sheet (from nesting), not by raw area.
- Designs without a kit say "excludes airframe" rather than estimating it.
- Battery packs as cells plus an assembly allowance.
- Cost saved as a run-time snapshot in `cost.json` (not recomputed on load); older designs show "re-run to price".
- No-kit and no-CAD runs both say "excludes airframe"; wiring priced from the estimate run set when no routed table.
- `reference_price_usd` fields kept for loading but filled from the price list; the cost column replaces "Ref. price".
- Retail sheet sizes recorded in the price list; bought sheets derived from nested bed-sheets.
- Ground kit = the datalink ground unit only; RC transmitter not priced.

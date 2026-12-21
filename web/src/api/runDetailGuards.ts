/**
 * The guard for the run JSON. Every key added since Phase 1 is optional (an older record reads with defaults), and one
 * bad part drops only itself: a table, tile, gate, file, card, chart or text. Only `run_id`, `status` and a present
 * summary's `verdict.{kind,label,sentence}` are required, else ApiRequestError(0, "bad_response").
 * Unknown keys are dropped, except the keys of `tables`, which pass through for the "More results" view.
 */
import { ApiRequestError, BAD_RESPONSE_MESSAGE } from "./client";
import { stageCardOrNull } from "./jobEventGuards";
import { chatEntries, chatInfo, lineageText } from "./chatGuards";
import type {
  CostGroupBar, DataTable, GateLine, KpiTile, MassItem, RunCharts, RunDetail, RunFileLink, RunSummary, RunTexts,
  RunVerdict, StageCard, TraceSample,
} from "./types";

type Json = Record<string, unknown>;

class Malformed extends Error {}

/** Fresh each call: a caller that changes a default's arrays cannot change the next run's. */
function emptyTexts(): RunTexts {
  return {
    experimental_banner: null, kit_summary: null, cost_footnote: null, payload_summary: null, avionics_summary: null,
    non_convergence: null, rc_loss: null, critic_note: null, gust_characterisation: null,
    warnings: [], assumptions: [], cost_warnings: [], avionics_notes: null, structure_estimates: null,
  };
}

function noCharts(): RunCharts {
  return { flight_trace: null, mass_budget: null, cost_by_group: null };
}

export const EMPTY_TEXTS: RunTexts = emptyTexts();
export const NO_CHARTS: RunCharts = noCharts();

const NULLABLE_TEXT_KEYS = ["experimental_banner", "kit_summary", "cost_footnote", "payload_summary", "avionics_summary",
  "non_convergence", "rc_loss", "critic_note", "gust_characterisation"] as const;
const TEXT_LIST_KEYS = ["warnings", "assumptions", "cost_warnings"] as const;
const NULLABLE_LIST_KEYS = ["avionics_notes", "structure_estimates"] as const;

function bad(): never {
  throw new Malformed();
}

function obj(raw: unknown): Json {
  return typeof raw === "object" && raw !== null && !Array.isArray(raw) ? (raw as Json) : bad();
}

function str(raw: unknown): string {
  return typeof raw === "string" ? raw : bad();
}

function num(raw: unknown): number {
  return typeof raw === "number" && Number.isFinite(raw) ? raw : bad();
}

/** A string, or null for a missing, null or wrong-typed value. */
function textOrNull(raw: unknown): string | null {
  return typeof raw === "string" ? raw : null;
}

/** The string items of a list; a missing or wrong-typed list reads as empty, a non-string item is dropped. */
function stringsOf(raw: unknown): string[] {
  return Array.isArray(raw) ? raw.filter((item): item is string => typeof item === "string") : [];
}

/** Each readable item of a list; one that throws is dropped. */
function keepGood<T>(raw: unknown, read: (item: unknown) => T): T[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((item) => {
    try {
      return [read(item)];
    } catch {
      return [];
    }
  });
}

/** A row fitted to the header: a short row is padded with empty cells and a long one trimmed (payload-placement's
 * longer rows, or an older server's shorter ones, still show rather than losing the whole table). */
function fitRow(cells: string[], width: number): string[] {
  return Array.from({ length: width }, (_, i) => cells[i] ?? "");
}

function dataTable(raw: unknown): DataTable {
  const o = obj(raw);
  const columns = Array.isArray(o.columns) ? o.columns.map(str) : bad();
  const rows = Array.isArray(o.rows) ? o.rows.map((row) => fitRow(Array.isArray(row) ? row.map(str) : bad(),
    columns.length)) : bad();
  return { columns, rows };
}

export function tableOrNull(raw: unknown): DataTable | null {
  try {
    return dataTable(raw);
  } catch {
    return null;
  }
}

function tables(raw: unknown): Record<string, DataTable> {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return {};
  const kept: Record<string, DataTable> = {};
  for (const [key, value] of Object.entries(raw)) {
    const read = tableOrNull(value);
    // defineProperty, not assignment: a server key named "__proto__" must become an own key, not set the prototype.
    if (read !== null) Object.defineProperty(kept, key, { value: read, enumerable: true, writable: true, configurable: true });
  }
  return kept;
}

function texts(raw: unknown): RunTexts {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return emptyTexts();
  const o = raw as Json;
  const out = emptyTexts();
  for (const key of NULLABLE_TEXT_KEYS) out[key] = textOrNull(o[key]);
  for (const key of TEXT_LIST_KEYS) out[key] = stringsOf(o[key]);
  for (const key of NULLABLE_LIST_KEYS) out[key] = Array.isArray(o[key]) ? stringsOf(o[key]) : null;
  return out;
}

function kpiTile(raw: unknown): KpiTile {
  const o = obj(raw);
  return { label: str(o.label), value: str(o.value), detail: textOrNull(o.detail) };
}

function gateLine(raw: unknown): GateLine {
  const o = obj(raw);
  return { name: str(o.name), title: str(o.title), status: str(o.status), sentence: str(o.sentence),
    detail: str(o.detail) };
}

function verdict(raw: unknown): RunVerdict {
  const o = obj(raw);
  return { kind: str(o.kind), label: str(o.label), sentence: str(o.sentence), bullets: stringsOf(o.bullets),
    fixes: stringsOf(o.fixes), technical: stringsOf(o.technical), fixes_note: textOrNull(o.fixes_note) };
}

function summary(raw: unknown): RunSummary | null {
  if (raw === undefined || raw === null) return null;
  const o = obj(raw);
  return { verdict: verdict(o.verdict), checks: typeof o.checks === "string" ? o.checks : "",
    parts_cost: textOrNull(o.parts_cost), asked_got: o.asked_got == null ? null : tableOrNull(o.asked_got),
    kpis: keepGood(o.kpis, kpiTile), gates: keepGood(o.gates, gateLine), assumptions_used: textOrNull(o.assumptions_used) };
}

function fileLink(raw: unknown): RunFileLink {
  const o = obj(raw);
  return { path: str(o.path), name: str(o.name), url: str(o.url), size_text: textOrNull(o.size_text) };
}

function traceSample(raw: unknown): TraceSample {
  const o = obj(raw);
  return { t_s: num(o.t_s), roll_deg: num(o.roll_deg), pitch_deg: num(o.pitch_deg) };
}

function massItem(raw: unknown): MassItem {
  const o = obj(raw);
  return { item: str(o.item), label: str(o.label), mass_kg: num(o.mass_kg), mass_text: str(o.mass_text) };
}

function costGroup(raw: unknown): CostGroupBar {
  const o = obj(raw);
  const high = o.priced_high_usd;
  return { group: str(o.group), label: str(o.label), cost_text: str(o.cost_text),
    priced_high_usd: high === undefined || high === null ? null : num(high) };
}

/** A chart is all or nothing: one bad item makes the chart null (its panel then says nothing is there). */
function chart<T>(raw: unknown, read: (item: unknown) => T): T[] | null {
  try {
    return Array.isArray(raw) ? raw.map(read) : null;
  } catch {
    return null;
  }
}

function charts(raw: unknown): RunCharts {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return noCharts();
  const o = raw as Json;
  return { flight_trace: chart(o.flight_trace, traceSample), mass_budget: chart(o.mass_budget, massItem),
    cost_by_group: chart(o.cost_by_group, costGroup) };
}

function stageCards(raw: unknown): StageCard[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((card) => {
    const read = stageCardOrNull(card);
    return read === null ? [] : [read];
  });
}

export function asRunDetail(raw: unknown): RunDetail {
  try {
    const o = obj(raw);
    return { run_id: str(o.run_id), status: str(o.status), message: textOrNull(o.message), summary: summary(o.summary),
      tables: tables(o.tables), texts: texts(o.texts), report_markdown: textOrNull(o.report_markdown),
      files: keepGood(o.files, fileLink), viewer_download_url: textOrNull(o.viewer_download_url),
      scene_url: textOrNull(o.scene_url), archive_url: textOrNull(o.archive_url), charts: charts(o.charts),
      stages: stageCards(o.stages), chat: chatEntries(o.chat), chat_info: chatInfo(o.chat_info),
      lineage: lineageText(o.lineage) };
  } catch (error) {
    if (!(error instanceof Malformed)) throw error;
    throw new ApiRequestError(0, "bad_response", BAD_RESPONSE_MESSAGE);
  }
}

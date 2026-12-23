import { describe, expect, test } from "vitest";
import { ApiRequestError, BAD_RESPONSE_MESSAGE } from "./client";
import { EMPTY_TEXTS, NO_CHARTS, asRunDetail } from "./runDetailGuards";
import { RUN_DETAIL, rawRunDetail } from "../test/fixtures";

function expectBadResponse(raw: unknown): void {
  let caught: unknown;
  try {
    asRunDetail(raw);
  } catch (error) {
    caught = error;
  }
  expect(caught).toBeInstanceOf(ApiRequestError);
  expect(caught).toMatchObject({ status: 0, code: "bad_response", message: BAD_RESPONSE_MESSAGE });
}

describe("asRunDetail", () => {
  test("reads the fixture with every section", () => {
    expect(RUN_DETAIL.summary!.kpis.map((t) => t.label)).toEqual(["Take-off mass", "Wingspan", "On station",
      "Loiter speed", "Cruise L/D", "Parts cost"]);
    expect(RUN_DETAIL.summary!.gates).toHaveLength(5);
    expect(RUN_DETAIL.stages).toHaveLength(7);
    expect(RUN_DETAIL.scene_url).toBe("/api/runs/20261219T101500Z-g1-demo/scene");
    expect(RUN_DETAIL.files.find((f) => f.name === "rib 1.dxf")!.url).toMatch(/rib%201\.dxf$/);
    expect(RUN_DETAIL.charts.flight_trace).toHaveLength(60);
    expect(RUN_DETAIL.charts.mass_budget).toHaveLength(8);
    expect(RUN_DETAIL.charts.cost_by_group).toHaveLength(4);
    expect(RUN_DETAIL.charts.cost_by_group!.filter((g) => g.priced_high_usd === null)).toHaveLength(1);
    expect(RUN_DETAIL.tables.bom!.rows.length).toBeGreaterThan(0);
  });

  test("drops the keys the Results screen never reads", () => {
    const raw = rawRunDetail();
    const read = asRunDetail(raw) as unknown as Record<string, unknown>;
    for (const key of ["record", "origin", "depth", "viewer_url"]) expect(read).not.toHaveProperty(key);
    expect(read.charts).not.toHaveProperty("sitl_attempts");
    expect(read.charts).not.toHaveProperty("mtow_kg");
    expect(RUN_DETAIL.charts.cost_by_group![0]).not.toHaveProperty("lines");
    expect(RUN_DETAIL.charts.cost_by_group![0]).not.toHaveProperty("priced_low_usd");
  });

  test("a record without the Phase 4 keys reads with empty defaults", () => {
    const raw = rawRunDetail();
    for (const key of ["stages", "archive_url", "viewer_download_url", "scene_url"]) delete raw[key];
    for (const key of ["kpis", "gates", "assumptions_used"]) delete raw.summary[key];
    delete raw.summary.verdict.technical; delete raw.summary.verdict.fixes_note; delete raw.texts.cost_warnings;
    expect(asRunDetail(raw)).toMatchObject({ stages: [], archive_url: null, scene_url: null,
      summary: { kpis: [], gates: [], assumptions_used: null, verdict: { technical: [], fixes_note: null } },
      texts: { cost_warnings: [] } });
  });

  test("a record from before Phase 4's chart and file text keeps its files", () => {
    const raw = rawRunDetail();
    for (const file of raw.files) delete file.size_text;
    for (const group of raw.charts.cost_by_group) delete group.priced_high_usd;
    delete raw.charts.mass_budget[0].mass_text;
    const read = asRunDetail(raw);
    expect(read.files).toHaveLength(5);
    expect(read.files.every((f) => f.size_text === null)).toBe(true);
    expect(read.charts.mass_budget).toBeNull();
    expect(read.charts.cost_by_group).toHaveLength(4);
    expect(read.charts.cost_by_group!.every((g) => g.priced_high_usd === null)).toBe(true);
    expect(read.charts.flight_trace).toHaveLength(60);
  });

  test("the running placeholder reads as a run with nothing loaded", () => {
    const read = asRunDetail({ run_id: "r", status: "running", message: null, summary: null, tables: null, texts: null,
      report_markdown: null, files: [], viewer_download_url: null, archive_url: null, scene_url: null, charts: null,
      stages: [] });
    expect(read).toEqual({ run_id: "r", status: "running", message: null, summary: null, tables: {},
      texts: EMPTY_TEXTS, report_markdown: null, files: [], viewer_download_url: null, archive_url: null,
      scene_url: null, charts: NO_CHARTS, stages: [], chat: [],
      chat_info: { opening: null, closed_reason: null },
      options: { note: null, explanation: null, closure: null, alternatives: null, can_explore: false }, suggestions: [],
      lineage: null });
  });

  test("a malformed table drops only that table", () => {
    const raw = rawRunDetail();
    raw.tables.sizing = { columns: ["a", 2], rows: [] };
    raw.tables.propulsion = null;
    raw.tables.gates = "not a table";
    const read = asRunDetail(raw);
    for (const key of ["sizing", "propulsion", "gates"]) expect(read.tables).not.toHaveProperty(key);
    expect(read.tables.bom).toEqual(RUN_DETAIL.tables.bom);
    expect(Object.keys(read.tables).length).toBe(Object.keys(RUN_DETAIL.tables).length - 3);
  });

  test("ragged rows are fitted to the columns (short padded, long trimmed), not dropped with the table", () => {
    const raw = rawRunDetail();
    raw.tables.phases = { columns: ["a", "b"], rows: [["x"], ["1", "2", "3"], ["p", "q"]] };
    expect(asRunDetail(raw).tables.phases).toEqual({ columns: ["a", "b"], rows: [["x", ""], ["1", "2"], ["p", "q"]] });
  });

  test("unknown table keys are kept; gust keys read by name when present", () => {
    const raw = rawRunDetail();
    raw.tables.structure = { columns: ["Part", "Mass"], rows: [["Spar", "0.1 kg"]] };
    raw.tables.gust_flight = { columns: ["Gust", "Result"], rows: [["5 m/s", "pass"]] };
    raw.texts.structure_estimates = ["Spar sized by bending", 7];
    raw.texts.gust_characterisation = "Gust response is mild.";
    raw.texts.future_text = "unknown";
    raw.future_top = 1;
    const read = asRunDetail(raw);
    expect(read.tables.structure!.rows).toEqual([["Spar", "0.1 kg"]]);
    expect(read.tables.gust_flight!.columns).toEqual(["Gust", "Result"]);
    expect(read.texts.structure_estimates).toEqual(["Spar sized by bending"]);
    expect(read.texts.gust_characterisation).toBe("Gust response is mild.");
    expect(read.texts).not.toHaveProperty("future_text");
    expect(read).not.toHaveProperty("future_top");
  });

  test("a wrong-typed text takes its default", () => {
    const raw = rawRunDetail();
    raw.texts.cost_footnote = { a: 1 };
    raw.texts.warnings = "one warning";
    raw.texts.avionics_notes = "x";
    raw.texts.critic_note = 4;
    const read = asRunDetail(raw);
    expect(read.texts).toMatchObject({ cost_footnote: null, warnings: [], avionics_notes: null, critic_note: null });
    expect(read.texts.kit_summary).toBe(RUN_DETAIL.texts.kit_summary);
  });

  test("a bad stage card, tile or file drops only itself", () => {
    const raw = rawRunDetail();
    raw.stages[0] = { stage: 3 };
    raw.stages[1] = null;
    raw.summary.kpis[0] = { label: "x" };
    raw.summary.gates[0] = ["no"];
    raw.files[0] = { path: "a", name: ["b"], url: "u" };
    const read = asRunDetail(raw);
    expect(read.stages).toHaveLength(5);
    expect(read.summary!.kpis).toHaveLength(5);
    expect(read.summary!.gates).toHaveLength(4);
    expect(read.files).toHaveLength(4);
  });

  test("non-finite chart numbers drop the chart", () => {
    const raw = rawRunDetail();
    raw.charts.flight_trace[3].roll_deg = null;
    raw.charts.mass_budget[1].mass_kg = "0.5";
    raw.charts.cost_by_group[0].priced_high_usd = "lots";
    const read = asRunDetail(raw);
    expect(read.charts).toEqual({ flight_trace: null, mass_budget: null, cost_by_group: null });
  });

  test("a missing run_id or a verdict without a sentence is a bad response", () => {
    const noId = rawRunDetail();
    delete noId.run_id;
    expectBadResponse(noId);
    const noStatus = rawRunDetail();
    noStatus.status = 5;
    expectBadResponse(noStatus);
    const noSentence = rawRunDetail();
    delete noSentence.summary.verdict.sentence;
    expectBadResponse(noSentence);
    expectBadResponse(null);
    expectBadResponse([]);
  });

  test("a summary of the wrong type is a bad response, a missing one is null", () => {
    const wrong = rawRunDetail();
    wrong.summary = "text";
    expectBadResponse(wrong);
    const none = rawRunDetail();
    delete none.summary;
    expect(asRunDetail(none).summary).toBeNull();
  });

  test("a table keyed __proto__ is an own key and leaves the prototype alone", () => {
    const raw = JSON.parse(JSON.stringify(rawRunDetail()).replace('"tables":{', '"tables":{"__proto__":{"columns":["a"],"rows":[["x"]]},'));
    const read = asRunDetail(raw);
    expect(Object.keys(read.tables)).toContain("__proto__");
    expect(Object.getPrototypeOf(read.tables)).toBe(Object.prototype);
    expect(Object.getOwnPropertyDescriptor(read.tables, "__proto__")!.value.rows).toEqual([["x"]]);
    expect(read.tables.bom).toBeDefined();
  });

  test("defaults are fresh copies, so a caller cannot change the next run's", () => {
    const first = asRunDetail({ run_id: "a", status: "running" });
    first.texts.warnings.push("leak");
    first.charts.mass_budget = [];
    const second = asRunDetail({ run_id: "b", status: "running" });
    expect(second.texts.warnings).toEqual([]);
    expect(second.charts.mass_budget).toBeNull();
    expect(second.texts).not.toBe(first.texts);
    expect(EMPTY_TEXTS.warnings).toEqual([]);
    expect(NO_CHARTS.mass_budget).toBeNull();
  });

  test("reads the fixture's chat, opening and lineage", () => {
    expect(RUN_DETAIL.chat.map((m) => m.role)).toEqual(["designer", "agent"]);
    expect(RUN_DETAIL.chat[1]!.what_ifs!.columns).toEqual(["What-if", "Change", "Closes", "MTOW (kg)", "Group", "Note"]);
    expect(RUN_DETAIL.chat[1]!.proposal!.text).toBe("Proposed: Endurance (h) 2 → 3");
    expect(RUN_DETAIL.chat_info.opening!.gates).toHaveLength(2);
    expect(RUN_DETAIL.lineage!.parent_run_id).toBe("20261218T080000Z-ridge");
  });

  test("a record from before Phase 5 reads with an empty chat and no lineage", () => {
    const raw = rawRunDetail();
    for (const key of ["chat", "chat_info", "lineage"]) delete raw[key];
    const read = asRunDetail(raw);
    expect(read.chat).toEqual([]);
    expect(read.chat_info).toEqual({ opening: null, closed_reason: null });
    expect(read.lineage).toBeNull();
  });
});

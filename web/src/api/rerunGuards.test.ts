import { describe, expect, test } from "vitest";

import { MANUAL_DRAFT, RERUN_DRAFT, rawManualDraft, rawRerunDraft } from "../test/fixtures";
import { ApiRequestError, BAD_RESPONSE_MESSAGE } from "./client";
import { asRerunDraft, asRerunReview } from "./rerunGuards";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Raw = Record<string, any>;

function badResponse(read: () => unknown): void {
  let caught: unknown;
  try {
    read();
  } catch (error) {
    caught = error;
  }
  expect(caught).toBeInstanceOf(ApiRequestError);
  expect(caught).toMatchObject({ status: 0, code: "bad_response", message: BAD_RESPONSE_MESSAGE });
}

describe("asRerunDraft", () => {
  test("the fixture reads through whole: the chat proposal, its sheet, its knob and its review", () => {
    expect(RERUN_DRAFT).toEqual(rawRerunDraft());
    expect(RERUN_DRAFT.run.requirements.endurance_hours).toBe(2);
    expect(RERUN_DRAFT.sheet.requirements.endurance_hours).toBe(3);
    expect(RERUN_DRAFT.knobs[0]).toMatchObject({ key: "aspect_ratio", run_value: 12, value: 14 });
    expect(RERUN_DRAFT.review!.rows.rows).toEqual([["Endurance (h)", "2", "3"], ["Aspect ratio", "12", "14"]]);
    expect(RERUN_DRAFT.review!.change.label).toContain("<img src=x onerror=alert(1)>");
  });

  test("a manual draft has no change and no review", () => {
    expect(MANUAL_DRAFT).toEqual(rawManualDraft());
    expect(MANUAL_DRAFT).toMatchObject({ source: "manual", change: null, review: null });
    expect(MANUAL_DRAFT.sheet).toEqual(MANUAL_DRAFT.run);
  });

  test("the changes and the kits are carried untouched, unknown keys included", () => {
    const raw = rawRerunDraft();
    raw.change.future = { a: [1] };
    raw.review.change.future = 2;
    raw.review.kit.future = "x";
    const read = asRerunDraft(raw);
    expect(read.change).toBe(raw.change);
    expect(read.review!.change).toBe(raw.review.change);
    expect(read.review!.kit).toBe(raw.review.kit);
  });

  test("keys the page does not know are dropped elsewhere, and an unknown depth is not guessed", () => {
    expect(asRerunDraft({ ...rawRerunDraft(), future: 1 })).not.toHaveProperty("future");
    badResponse(() => asRerunDraft({ ...rawRerunDraft(), depth: { recorded: "deeper", text: "x", problem: null } }));
  });

  test("a run that records no depth or kit reads, with its problems", () => {
    const raw: Raw = { ...rawRerunDraft(), review: null, problems: ["Endurance (h): too long"], kit_note: "Defaults.",
      depth: { recorded: null, text: "Not recorded", problem: null } };
    expect(asRerunDraft(raw)).toMatchObject({ review: null, problems: ["Endurance (h): too long"],
      kit_note: "Defaults.", depth: { recorded: null } });
  });

  test("a run whose kit the form cannot hold reads: no kit on either sheet, nor in the review", () => {
    const raw = rawRerunDraft();
    raw.run.kit = null;
    raw.sheet.kit = null;
    raw.review.kit = null;
    const read = asRerunDraft(raw);
    expect([read.run.kit, read.sheet.kit, read.review!.kit]).toEqual([null, null, null]);
  });

  test("a blank kit cell and a text cell read", () => {
    const raw = rawRerunDraft();
    raw.sheet.kit.sheets[0].Name = null;
    raw.sheet.kit.values.bed_width_m = null;
    const { kit } = asRerunDraft(raw).sheet;
    expect(kit!.sheets[0]!.Name).toBeNull();
    expect(kit!.values.bed_width_m).toBeNull();
  });

  test.each(["run_id", "source", "change", "run", "sheet", "knobs", "locked", "assumptions_note", "kit_note", "depth",
    "review", "problems"])(
    "a draft without %s is a bad response", (key) => {
      const raw = rawRerunDraft();
      delete raw[key];
      badResponse(() => asRerunDraft(raw));
    });

  const DAMAGE: [string, (raw: Raw) => void][] = [
    ["an unknown source", (raw) => { raw.source = "import"; }],
    ["a proposal without its change", (raw) => { raw.change = null; }],
    ["a manual edit with a change", (raw) => { raw.source = "manual"; }],
    ["a change that is a list", (raw) => { raw.change = []; }],
    ["a sheet that left out a requirement", (raw) => { delete raw.sheet.requirements.endurance_hours; }],
    ["a sheet that left out an assumption", (raw) => { delete raw.sheet.design_assumptions.battery_reserve_fraction; }],
    ["a sheet that left out a kit setting", (raw) => { delete raw.sheet.kit.values.kerf_m; }],
    ["a sheet with a requirement the run does not have", (raw) => { raw.sheet.requirements.future = 1; }],
    ["a sheet with an assumption the run does not have", (raw) => { raw.sheet.design_assumptions.future = 1; }],
    ["a sheet with a kit setting the run does not have", (raw) => { raw.sheet.kit.values.future = 1; }],
    ["a sheet without its kit", (raw) => { delete raw.sheet.kit; }],
    ["an assumption in text", (raw) => { raw.run.design_assumptions.battery_reserve_fraction = "0.2"; }],
    ["a kit value in text", (raw) => { raw.sheet.kit.values.kerf_m = "0.1"; }],
    ["a kit cell that is an object", (raw) => { raw.sheet.kit.tubes[0]["OD (mm)"] = {}; }],
    ["kit rods that are a list", (raw) => { raw.sheet.kit.rods = [3]; }],
    ["a knob without its value", (raw) => { delete raw.knobs[0].value; }],
    ["a knob bound in text", (raw) => { raw.knobs[0].max = "25"; }],
    ["a lock without its reason", (raw) => { raw.locked.mission_name = null; }],
    ["a kit note that is a number", (raw) => { raw.kit_note = 3; }],
    ["a kit note that is a list", (raw) => { raw.kit_note = ["Defaults."]; }],
    ["an assumptions note that is a number", (raw) => { raw.assumptions_note = 3; }],
    ["a kit on the sheet of a run without one", (raw) => { raw.run.kit = null; }],
    ["a sheet without the run's kit", (raw) => { raw.sheet.kit = null; }],
    ["a problem that is not text", (raw) => { raw.problems = [1]; }],
    ["a damaged review", (raw) => { delete raw.review.kit; }],
  ];
  test.each(DAMAGE)("%s is a bad response", (_name, damage) => {
    const raw = rawRerunDraft();
    damage(raw);
    badResponse(() => asRerunDraft(raw));
  });

  test.each([["null", null], ["a list", []], ["text", "x"]])("%s is a bad response", (_name, raw) => {
    badResponse(() => asRerunDraft(raw));
  });
});

describe("asRerunReview", () => {
  test("reads the review a draft holds", () => {
    const raw = rawRerunDraft().review;
    expect(asRerunReview(raw)).toEqual(raw);
  });

  const DAMAGE: [string, (raw: Raw) => void][] = [
    ["no change", (raw) => { delete raw.change; }],
    ["a null change", (raw) => { raw.change = null; }],
    ["no kit", (raw) => { delete raw.kit; }],
    ["a kit without its tubes", (raw) => { delete raw.kit.tubes; }],
    ["no caption", (raw) => { delete raw.caption; }],
    ["no rows", (raw) => { delete raw.rows; }],
    ["a row short of a cell", (raw) => { raw.rows.rows[0].pop(); }],
    ["a cell that is a number", (raw) => { raw.rows.rows[0][1] = 2; }],
  ];
  test.each(DAMAGE)("a review with %s is a bad response, never padded", (_name, damage) => {
    const raw = rawRerunDraft().review;
    damage(raw);
    badResponse(() => asRerunReview(raw));
  });
});

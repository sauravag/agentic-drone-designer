import { describe, expect, test } from "vitest";

import type { KitForm, RerunDraft } from "../api/types";
import { MANUAL_DRAFT, RERUN_DRAFT } from "../test/fixtures";
import {
  initRerun, knobErrors, rerunBody, rerunReducer, reviewBody, type RerunAction, type RerunState,
} from "./rerunState";

const REVIEW = RERUN_DRAFT.review!;
const UNRECORDED: RerunDraft = { ...MANUAL_DRAFT, depth: { recorded: null, text: "Not recorded.", problem: null } };
const run = (state: RerunState, ...actions: RerunAction[]): RerunState => actions.reduce(rerunReducer, state);
/** `state` once the server has reviewed it as it stands. */
const reviewed = (state: RerunState): RerunState => run(state, { type: "reviewed", review: REVIEW, sent: state });

describe("where it starts", () => {
  test("a proposal starts on its review with the sheet already changed", () => {
    const state = initRerun(RERUN_DRAFT, "full");
    expect(state.review).toBe(RERUN_DRAFT.review);
    expect(state.values).toEqual(RERUN_DRAFT.sheet.requirements);
    expect(state.values.endurance_hours).toBe(3);
    expect(RERUN_DRAFT.run.requirements.endurance_hours).toBe(2);
    expect(state.assumptions).toEqual(RERUN_DRAFT.sheet.design_assumptions);
    expect(state.kit).toEqual(RERUN_DRAFT.sheet.kit);
    expect(state.knobs).toEqual({ aspect_ratio: 14 });
  });

  test("an edit starts on the run's own sheet, unreviewed, with the knobs approved on the run", () => {
    const [knob] = RERUN_DRAFT.knobs;
    const state = initRerun({ ...MANUAL_DRAFT, knobs: [{ ...knob!, run_value: 14, value: 14 }] }, "full");
    expect(state.review).toBeNull();
    expect(state.values).toEqual(MANUAL_DRAFT.run.requirements);
    expect(state.knobs).toEqual({ aspect_ratio: 14 });
    expect(reviewBody(state).knobs).toEqual({ aspect_ratio: 14 });
  });

  test("the depth is asked for only when the run records none", () => {
    expect(initRerun(MANUAL_DRAFT, "full").depth).toBeNull();
    expect(initRerun(UNRECORDED, "full").depth).toBe("full");
    expect(initRerun(UNRECORDED, null).depth).toBeNull();
  });
});

describe("editing", () => {
  const kit: KitForm = { ...RERUN_DRAFT.run.kit, rods: "3" };
  test.each<[string, RerunAction, Partial<RerunState>]>([
    ["edit", { type: "edit", changes: { endurance_hours: 4, payload_mass_kg: null } },
      { values: { ...RERUN_DRAFT.sheet.requirements, endurance_hours: 4, payload_mass_kg: null } }],
    ["setAssumption", { type: "setAssumption", key: "jetson_power_w", value: 20 },
      { assumptions: { ...RERUN_DRAFT.sheet.design_assumptions, jetson_power_w: 20 } }],
    ["setKit", { type: "setKit", kit }, { kit }],
    ["setKnob", { type: "setKnob", key: "aspect_ratio", value: null }, { knobs: { aspect_ratio: null } }],
  ])("any edit clears the review: %s", (_name, action, expected) => {
    const start = initRerun(RERUN_DRAFT, null);
    expect(start.review).not.toBeNull();
    expect(run(start, action)).toEqual({ ...start, ...expected, review: null });
  });

  test("a chosen depth clears the review too, and a recorded one cannot be changed", () => {
    const state = run(reviewed(initRerun(UNRECORDED, "full")), { type: "setDepth", depth: "quick" });
    expect([state.depth, state.review]).toEqual(["quick", null]);
    const recorded = initRerun(RERUN_DRAFT, null);
    expect(run(recorded, { type: "setDepth", depth: "full" })).toBe(recorded);
  });

  test("the resets go back to the run's values, not to the proposal's or the defaults", () => {
    const own = { ...RERUN_DRAFT, sheet: { ...RERUN_DRAFT.sheet, kit,
      design_assumptions: { ...RERUN_DRAFT.sheet.design_assumptions, jetson_power_w: 20 } } };
    const assumptions = run(initRerun(own, null), { type: "resetAssumptions" });
    expect(assumptions.assumptions).toEqual(own.run.design_assumptions);
    expect([assumptions.kit, assumptions.review]).toEqual([kit, null]);
    const both = run(reviewed(assumptions), { type: "resetKit" });
    expect([both.kit, both.review]).toEqual([own.run.kit, null]);
  });

  test("a locked field cannot be edited", () => {
    const state = initRerun(RERUN_DRAFT, null);
    for (const key of Object.keys(RERUN_DRAFT.locked)) {
      expect(run(state, { type: "edit", changes: { [key]: "other" } })).toBe(state);
      expect(run(state, { type: "setAssumption", key, value: 1 })).toBe(state);
    }
    // The rest of the same edit still lands (a payload also fills its mass and power).
    const edited = run(state, { type: "edit", changes: { mission_name: "Other", payload_mass_kg: 0.2 } });
    expect([edited.values.mission_name, edited.values.payload_mass_kg]).toEqual(["Coast watch", 0.2]);
  });

  test("keys that are not on the sheet, and an edit to the same value, change nothing", () => {
    const state = initRerun(RERUN_DRAFT, null);
    for (const action of [
      { type: "edit", changes: { unknown: 1, constructor: 2, endurance_hours: 3 } },
      { type: "setAssumption", key: "constructor", value: 1 },
      { type: "setKnob", key: "tail_volume_h", value: 0.5 },
    ] satisfies RerunAction[]) expect(run(state, action)).toBe(state);
  });

  test("Edit the values keeps every edit and drops the review", () => {
    const state = reviewed(run(initRerun(RERUN_DRAFT, null), { type: "edit", changes: { endurance_hours: 4 } }));
    expect(state.review).toBe(REVIEW);
    expect(run(state, { type: "editValues" })).toEqual({ ...state, review: null });
  });

  test("a review of a sheet that was edited meanwhile is not taken", () => {
    const sent = initRerun(MANUAL_DRAFT, null);
    const edited = run(sent, { type: "edit", changes: { endurance_hours: 4 } });
    expect(run(edited, { type: "reviewed", review: REVIEW, sent })).toBe(edited);
  });
});

test("a blank or out-of-range knob is an error in the sheet's words", () => {
  const at = (value: number | null) => [...knobErrors(run(initRerun(RERUN_DRAFT, null),
    { type: "setKnob", key: "aspect_ratio", value }))];
  expect(at(16)).toEqual([]);
  expect(at(null)).toEqual([["aspect_ratio", "Enter a number."]]);
  expect(at(40)).toEqual([["aspect_ratio", "Enter a value from 4 to 25."]]);
});

describe("what is sent", () => {
  test("the review gets the whole sheet as it stands, blanks and the proposal included", () => {
    const state = run(initRerun(RERUN_DRAFT, null), { type: "edit", changes: { endurance_hours: null } });
    const body = reviewBody(state);
    expect(body).toEqual({ source: "chat", original: RERUN_DRAFT.change, kit: state.kit, knobs: { aspect_ratio: 14 },
      requirements: { ...RERUN_DRAFT.sheet.requirements, endurance_hours: null },
      design_assumptions: RERUN_DRAFT.sheet.design_assumptions });
    expect(body.original).toBe(RERUN_DRAFT.change);
  });

  test("the body to run is the reviewed change, untouched", () => {
    const body = rerunBody(initRerun(RERUN_DRAFT, null));
    expect(body.change).toBe(REVIEW.change);
    expect(body.change).not.toBe(RERUN_DRAFT.change);
    expect(body.source).toBe("chat");
    expect(body).not.toHaveProperty("depth");
  });

  test("the kit to run is the review's, untouched", () => {
    expect(rerunBody(initRerun(RERUN_DRAFT, null)).kit).toBe(REVIEW.kit);
  });

  test("a run that records no depth sends the chosen one", () => {
    expect(rerunBody(reviewed(initRerun(UNRECORDED, "full"))).depth).toBe("full");
  });

  test("nothing runs without a review", () => {
    expect(() => rerunBody(initRerun(MANUAL_DRAFT, null))).toThrow("review");
    expect(() => rerunBody(run(initRerun(RERUN_DRAFT, null), { type: "edit", changes: { endurance_hours: 4 } })))
      .toThrow("review");
  });
});

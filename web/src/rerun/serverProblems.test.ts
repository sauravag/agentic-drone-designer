import { expect, test } from "vitest";

import type { FieldValue } from "../api/types";
import { buildSheetModel } from "../sheet/sheetModel";
import { MANUAL_DRAFT, RERUN_DRAFT, SCHEMA } from "../test/fixtures";
import { initRerun, rerunReducer, type RerunAction, type RerunState } from "./rerunState";
import { followProblems, kitProblems, placeProblems, problemErrors, type ProblemFields } from "./serverProblems";

const FIELDS: ProblemFields = {
  values: [{ key: "endurance_hours", label: "Endurance (h)" }, { key: "payload_mass_kg", label: "Payload mass (kg)" }],
  assumptions: [{ key: "liion_power_cell_max_c_rate", label: "Li-ion power-cell max discharge (C)" }],
  knobs: [{ key: "aspect_ratio", label: "Aspect ratio" }],
  kitForm: SCHEMA.fabrication.form,
};
const SHEET = buildSheetModel(SCHEMA);
const STATE = initRerun(RERUN_DRAFT, null);
const DETAILS = ["Endurance (h): too long", "Endurance (h): and odd", "Li-ion power-cell max discharge (C): too high",
  "Aspect ratio: too slim", "Laser kit: Bed width (mm): too small", "No field: here"];
const PLACED = placeProblems(DETAILS, FIELDS, STATE);
const texts = (after: RerunState) => followProblems(PLACED, STATE, after).map(({ text }) => text);
const edit = (action: RerunAction) => rerunReducer(STATE, action);

test("each problem lands on the part of the sheet its label names; every one is kept, in order", () => {
  expect(PLACED.map(({ text }) => text)).toEqual(DETAILS);
  expect([...problemErrors(PLACED, "values")]).toEqual([["endurance_hours", "too long; and odd"]]);
  expect([...problemErrors(PLACED, "assumptions")]).toEqual([["liion_power_cell_max_c_rate", "too high"]]);
  expect([...problemErrors(PLACED, "knobs")]).toEqual([["aspect_ratio", "too slim"]]);
  expect(kitProblems(PLACED).map(({ message }) => message)).toEqual(["too small"]);
});

test("a problem goes with the part it names; one that names none goes with any edit", () => {
  expect(texts(STATE)).toEqual(DETAILS);
  expect(texts(edit({ type: "editValues" }))).toEqual(DETAILS);
  expect(texts(edit({ type: "edit", changes: { payload_mass_kg: 0.5 } }))).toEqual(DETAILS.slice(0, 5));
  expect(texts(edit({ type: "edit", changes: { endurance_hours: 4 } }))).toEqual(DETAILS.slice(2, 5));
  expect(texts(edit({ type: "setKnob", key: "aspect_ratio", value: 15 })))
    .toEqual([...DETAILS.slice(0, 3), DETAILS[4]]);
  const kit = STATE.kit!;
  expect(texts(edit({ type: "setKit", kit: { ...kit, values: { ...kit.values, bed_width_m: 500 } } })))
    .toEqual(DETAILS.slice(0, 4));
});

test("a rule between fields goes when any field it is about changes; a field's own error does not", () => {
  const rule = "Design headwind (m/s): must be below the cruise speed (18 m/s), or the aircraft could not make headway";
  const own = "Design headwind (m/s): Input should be less than or equal to 40";
  const values = [...SHEET.byKey.values()];
  const left = (changes: Record<string, FieldValue>) =>
    followProblems(placeProblems([rule, own], { ...FIELDS, values }, STATE), STATE, edit({ type: "edit", changes }))
      .map(({ text }) => text);
  expect(left({ cruise_speed_ms: 40 })).toEqual([own]);
  expect(left({ design_wind_ms: 3 })).toEqual([]);
  expect(left({ endurance_hours: 4 })).toEqual([rule, own]);
});

test("without a kit form a kit problem is kept in words", () => {
  const placed = placeProblems([DETAILS[4]!], { ...FIELDS, kitForm: null }, initRerun(MANUAL_DRAFT, null));
  expect(placed.map(({ text }) => text)).toEqual([DETAILS[4]]);
  expect(kitProblems(placed)).toEqual([]);
  // Nor is there a place for it when the run's kit is not on the sheet.
  const noKit = { ...MANUAL_DRAFT.run, kit: null };
  const kept = placeProblems([DETAILS[4]!], FIELDS, initRerun({ ...MANUAL_DRAFT, run: noKit, sheet: noKit }, null));
  expect(kept.map(({ text }) => text)).toEqual([DETAILS[4]]);
  expect(kitProblems(kept)).toEqual([]);
});

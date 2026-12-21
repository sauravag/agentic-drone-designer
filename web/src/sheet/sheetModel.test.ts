import { expect, test } from "vitest";

import type { Schema } from "../api/types";
import { SCHEMA, withExtraChoiceField } from "../test/fixtures";
import { buildSheetModel, FALLBACK_SECTION } from "./sheetModel";

test("follows the schema's layout and gives each field its kind", () => {
  const model = buildSheetModel(SCHEMA);
  expect(model.sections.map((s) => s.title)).toEqual(["Name", "Payload", "Mission", "Envelope", "Configuration", "Avionics"]);
  expect(model.byKey.get("mission_name")).toMatchObject({ kind: "text", maxLength: 200 });
  expect(model.byKey.get("payload_mass_kg")).toMatchObject({ kind: "number", min: 0.01, max: 200, format: "%.4f" });
  expect(model.byKey.get("group_constraint")).toMatchObject({ kind: "choice" });
  expect((model.byKey.get("group_constraint") as { options: unknown[] }).options[1]).toEqual({ value: 1, label: "Group 1" });
  expect(model.byKey.get("runway_available")).toMatchObject({ kind: "boolean" });
});

test("an extra choice field the layout does not place appears in More with its options", () => {
  const more = buildSheetModel(withExtraChoiceField(SCHEMA)).sections.at(-1)!;
  expect(more.title).toBe("More");
  expect(more.fields).toEqual([{ kind: "choice", key: "a_future_choice", label: "A future choice",
    options: [{ value: "unstated", label: "Not stated" }, { value: "eo", label: "EO camera" }] }]);
});

test("an extra choice field the layout places appears where the layout says", () => {
  const payload = buildSheetModel(withExtraChoiceField(SCHEMA, "Payload")).sections[1]!;
  expect(payload.fields.map((f) => f.key).slice(0, 2)).toEqual(["payload_model", "a_future_choice"]);
});

test("the real schema places the sensor type right after the payload model", () => {
  const payload = buildSheetModel(SCHEMA).sections[1]!;
  expect(payload.title).toBe("Payload");
  expect(payload.fields.map((f) => f.key).slice(0, 2)).toEqual(["payload_model", "payload_sensor_type"]);
  expect(payload.fields[1]).toMatchObject({ kind: "choice" });
});

test("a layout key the schema does not describe is skipped", () => {
  const ghost = { ...SCHEMA, layout: [...SCHEMA.layout, { title: "Ghost", keys: ["ghost"] }] };
  expect(buildSheetModel(ghost).byKey.has("ghost")).toBe(false);
});

test("every field appears once, and the real schema needs no More section", () => {
  const model = buildSheetModel(SCHEMA);
  const keys = model.sections.flatMap((s) => s.fields.map((f) => f.key));
  expect(new Set(keys).size).toBe(keys.length);
  expect(keys.length).toBe(model.byKey.size);
  expect(model.sections.some((s) => s.title === FALLBACK_SECTION)).toBe(false);
});

test("unplaced fields join a More section the server already sent, in labels order", () => {
  const schema: Schema = {
    ...SCHEMA,
    labels: { ...SCHEMA.labels, zeta_count: "Zeta", alpha_flag: "Alpha" },
    defaults: { ...SCHEMA.defaults, zeta_count: 4, alpha_flag: true, untitled_note: "n" },
    layout: [{ title: "More", keys: ["mission_name"] }, ...SCHEMA.layout.slice(1)],
  };
  const sections = buildSheetModel(schema).sections;
  expect(sections.filter((s) => s.title === "More")).toHaveLength(1);
  expect(sections[0]!.fields.map((f) => f.key)).toEqual(["mission_name", "zeta_count", "alpha_flag", "untitled_note"]);
});

test("a key with a default but no number spec gets a kind from its default", () => {
  const schema: Schema = { ...SCHEMA, defaults: { ...SCHEMA.defaults, spare_count: 4, spare_note: "x", spare_null: null } };
  const model = buildSheetModel(schema);
  expect(model.byKey.get("spare_count")).toEqual({ kind: "number", key: "spare_count", label: "spare_count", min: null, max: null, format: null });
  expect(model.byKey.get("spare_note")).toEqual({ kind: "text", key: "spare_note", label: "spare_note", maxLength: null });
  expect(model.byKey.has("spare_null")).toBe(false);
});

test("a layout section left with no fields is not shown", () => {
  const ghost = { ...SCHEMA, layout: [...SCHEMA.layout, { title: "Ghost", keys: ["ghost"] }] };
  expect(buildSheetModel(ghost).sections.map((s) => s.title)).not.toContain("Ghost");
});

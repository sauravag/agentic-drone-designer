import { expect, test } from "vitest";

import { SCHEMA, withExtraChoiceField } from "../test/fixtures";
import { buildSheetModel, type SheetField } from "./sheetModel";
import { fieldError, sheetErrors } from "./validate";

test("the schema defaults are a valid sheet", () => {
  expect(sheetErrors(buildSheetModel(SCHEMA), SCHEMA.defaults).size).toBe(0);
});

test("each kind explains what is wrong", () => {
  const m = buildSheetModel(SCHEMA);
  expect(fieldError(m.byKey.get("endurance_hours")!, null)).toBe("Enter a number.");
  expect(fieldError(m.byKey.get("payload_mass_kg")!, 0.001)).toBe("Enter a value from 0.01 to 200.");
  expect(fieldError(m.byKey.get("airframe_layout")!, "flying_wing")).toBe("Pick one of the options.");
  expect(fieldError(m.byKey.get("mission_name")!, "   ")).toBe("This can't be empty.");
  expect(fieldError(m.byKey.get("mission_name")!, "x".repeat(201))).toBe("Keep it to 200 characters or fewer.");
});

test("numbers must be finite numbers within both bounds", () => {
  const mass = buildSheetModel(SCHEMA).byKey.get("payload_mass_kg")!;
  expect(fieldError(mass, Number.NaN)).toBe("Enter a number.");
  expect(fieldError(mass, Number.POSITIVE_INFINITY)).toBe("Enter a number.");
  expect(fieldError(mass, "1")).toBe("Enter a number.");
  expect(fieldError(mass, 200.5)).toBe("Enter a value from 0.01 to 200.");
  expect(fieldError(mass, 200)).toBeNull();
  const unbounded: SheetField = { kind: "number", key: "k", label: "K", min: null, max: null, format: null };
  expect(fieldError(unbounded, -1e9)).toBeNull();
  expect(fieldError({ ...unbounded, min: 0 }, -1)).toBe("Enter a value of 0 or more.");
  expect(fieldError({ ...unbounded, max: 5 }, 6)).toBe("Enter a value of 5 or less.");
});

test("a choice keeps strict types: the string \"2\" is not the option 2", () => {
  const group = buildSheetModel(SCHEMA).byKey.get("group_constraint")!;
  expect(fieldError(group, 2)).toBeNull();
  expect(fieldError(group, "2")).toBe("Pick one of the options.");
});

test("booleans and text reject the wrong type", () => {
  const m = buildSheetModel(SCHEMA);
  expect(fieldError(m.byKey.get("runway_available")!, "yes")).toBe("Pick yes or no.");
  expect(fieldError(m.byKey.get("mission_name")!, null)).toBe("This can't be empty.");
  const free: SheetField = { kind: "text", key: "t", label: "T", maxLength: null };
  expect(fieldError(free, "x".repeat(5000))).toBeNull();
});

test("sheetErrors lists each bad field, including a missing value and a field the client never knew", () => {
  const schema = withExtraChoiceField(SCHEMA);
  const { endurance_hours: _dropped, ...rest } = schema.defaults;
  const errors = sheetErrors(buildSheetModel(schema), { ...rest, payload_sensor_type: "radar", payload_mass_kg: 0 });
  expect(Object.fromEntries(errors)).toEqual({
    endurance_hours: "Enter a number.",
    payload_sensor_type: "Pick one of the options.",
    payload_mass_kg: "Enter a value from 0.01 to 200.",
  });
});

test("text length counts characters as the server does (code points), so emoji count once", () => {
  const name = buildSheetModel(SCHEMA).byKey.get("mission_name")!;
  expect(fieldError(name, "\u{1F6E9}".repeat(200))).toBeNull();
  expect(fieldError(name, "\u{1F6E9}".repeat(201))).toBe("Keep it to 200 characters or fewer.");
});

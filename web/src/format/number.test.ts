import { expect, test } from "vitest";

import { buildSheetModel } from "../sheet/sheetModel";
import { SCHEMA } from "../test/fixtures";
import { boundText, formatFieldValue, formatNumber, parseNumberText } from "./number";

test("formats with the schema's printf format", () => {
  expect(formatNumber(1, "%.4f")).toBe("1.0000");
  expect(formatNumber(8.333333, "%.2f")).toBe("8.33");
  expect(formatNumber(15, "%.0f")).toBe("15");
  expect(formatNumber(0.5335, null)).toBe("0.5335");
});

test("a format that is not %.Nf falls back to the plain number", () => {
  expect(formatNumber(2.5, "%d")).toBe("2.5");
  expect(formatNumber(2.5, "%.f")).toBe("2.5");
});

test("boundText gives the shortest form", () => {
  expect(boundText(0.01)).toBe("0.01");
  expect(boundText(200.0)).toBe("200");
});

test("parseNumberText refuses half-typed and junk text", () => {
  for (const junk of ["", "  ", "-", "12abc", "Infinity", "NaN"]) expect(parseNumberText(junk)).toBeNull();
  expect(parseNumberText(" 3.5 ")).toBe(3.5);
});

test("parseNumberText takes plain decimals only, not hex, binary, octal or exponents", () => {
  for (const notDecimal of ["0x10", "0b11", "0o7", "1e3", "2E-1", ".", "+", "1.2.3", "1 000"]) {
    expect(parseNumberText(notDecimal)).toBeNull();
  }
  expect(parseNumberText("9".repeat(400))).toBeNull(); // decimal, but too large: Infinity
  expect(parseNumberText("-12")).toBe(-12);
  expect(parseNumberText("+4.25")).toBe(4.25);
  expect(parseNumberText(".5")).toBe(0.5);
  expect(parseNumberText("7.")).toBe(7);
  expect(parseNumberText("\t0010\n")).toBe(10);
});

test("a negative number that rounds to zero never shows a minus sign", () => {
  expect(formatNumber(-0.001, "%.2f")).toBe("0.00");
  expect(formatNumber(-0.4, "%.0f")).toBe("0");
  expect(formatNumber(-0, null)).toBe("0");
  expect(formatNumber(-0.006, "%.2f")).toBe("-0.01");
});

test("formatFieldValue uses option labels, yes/no and a dash for empty", () => {
  const model = buildSheetModel(SCHEMA);
  expect(formatFieldValue(model.byKey.get("group_constraint"), 2)).toBe("Group 2");
  expect(formatFieldValue(model.byKey.get("runway_available"), true)).toBe("yes");
  expect(formatFieldValue(model.byKey.get("endurance_hours"), null)).toBe("—");
  expect(formatFieldValue(model.byKey.get("airframe_layout"), "flying_wing")).toBe("flying_wing");
});

test("formatFieldValue shows a list or object value as its JSON text", () => {
  expect(formatFieldValue(undefined, [1, 2])).toBe("[1,2]");
  expect(formatFieldValue(undefined, { a: 1 })).toBe('{"a":1}');
});

test("formatFieldValue formats numbers and text, and copes with an unknown field", () => {
  const model = buildSheetModel(SCHEMA);
  expect(formatFieldValue(model.byKey.get("payload_mass_kg"), 1)).toBe("1.0000");
  expect(formatFieldValue(model.byKey.get("companion_computer"), false)).toBe("no");
  expect(formatFieldValue(model.byKey.get("mission_name"), "Recon")).toBe("Recon");
  expect(formatFieldValue(undefined, 3.25)).toBe("3.25");
  expect(formatFieldValue(undefined, false)).toBe("no");
});

test("formatFieldValue never shows [object Object] for an unknown choice value", () => {
  const choice = buildSheetModel(SCHEMA).byKey.get("group_constraint");
  expect(formatFieldValue(choice, { a: 1 })).toBe('{"a":1}');
  expect(formatFieldValue(choice, [1, 2])).toBe("[1,2]");
});

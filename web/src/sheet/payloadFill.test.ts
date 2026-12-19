import { expect, test } from "vitest";

import { SCHEMA } from "../test/fixtures";
import { editsFor, PAYLOAD_MASS_KEY } from "./payloadFill";
import { buildSheetModel } from "./sheetModel";

const keys: ReadonlySet<string> = new Set(buildSheetModel(SCHEMA).byKey.keys());

test("a catalogue payload brings its datasheet mass and power", () => {
  expect(editsFor("payload_model", "SIYI ZT6", SCHEMA.payloads, keys)).toEqual(
    { payload_model: "SIYI ZT6", payload_mass_kg: 0.197, payload_power_w: 6.5 });
});

test("Custom keeps the current numbers, and other fields pass through", () => {
  expect(editsFor("payload_model", "custom", SCHEMA.payloads, keys)).toEqual({ payload_model: "custom" });
  expect(editsFor("endurance_hours", 3, SCHEMA.payloads, keys)).toEqual({ endurance_hours: 3 });
});

test("a datasheet key the schema lacks is skipped", () => {
  const withoutMass = new Set([...keys].filter((k) => k !== PAYLOAD_MASS_KEY));
  expect(editsFor("payload_model", "SIYI ZT6", SCHEMA.payloads, withoutMass)).toEqual(
    { payload_model: "SIYI ZT6", payload_power_w: 6.5 });
});

test("a model not in the catalogue passes through", () => {
  expect(editsFor("payload_model", "Unknown cam", SCHEMA.payloads, keys)).toEqual({ payload_model: "Unknown cam" });
});

import { expect, test } from "vitest";

import type { FieldValue } from "../api/types";
import { SCHEMA } from "../test/fixtures";
import { buildAssumptionGroups } from "./assumptionModel";
import {
  AS_IN_RUN, changedText, isChangedFromRun, runValueText, UNRECORDED_WORDS, unitOf, withUnit,
} from "./rowMarks";
import { buildSheetModel } from "./sheetModel";

const MODEL = buildSheetModel(SCHEMA);
const field = (key: string) => MODEL.byKey.get(key)!;

test("the mark's words", () => {
  expect(AS_IN_RUN).toBe("as in the run");
  expect(changedText("2.0 h")).toBe("changed, was 2.0 h");
  expect(UNRECORDED_WORDS.same).toBe("default, not recorded");
  expect(UNRECORDED_WORDS.changedFrom!("600 mm")).toBe("changed, default was 600 mm");
});

test.each<[string, FieldValue, FieldValue, boolean]>([
  ["endurance_hours", 3, 2, true],
  ["endurance_hours", 2, 2, false],
  ["combat_radius_km", 15.4, 15, true],
  ["combat_radius_km", 15.0000001, 15, true],
  ["design_wind_ms", -0, 0, false],
  // The server's tolerance for the two hand limits: less than 0.005.
  ["hand_launch_max_stall_speed_ms", 8.33, 8.333333333333334, false],
  ["hand_launch_max_stall_speed_ms", 8.339, 8.333333333333334, true],
  ["endurance_hours", null, 2, true], // a blank or unreadable box
  ["group_constraint", 2, "auto", true],
  ["group_constraint", "2", 2, true],
  ["runway_available", false, true, true],
  ["mission_name", "Coast watch ", "Coast watch", true],
])("%s: %j against the run's %j is changed: %j", (key, value, run, isChanged) => {
  expect(isChangedFromRun(field(key), value, run)).toBe(isChanged);
});

test("a run's value reads as the sheet shows it, with the unit its label names", () => {
  expect(runValueText(field("endurance_hours"), 2)).toBe("2.0 h");
  expect(runValueText(field("cruise_speed_ms"), 18)).toBe("18.0 m/s");
  expect(runValueText(field("isa_temperature_offset_c"), -5)).toBe("-5 °C");
  expect(runValueText(field("runway_available"), true)).toBe("yes");
  expect(runValueText(field("group_constraint"), 2)).toBe("Group 2"); // "(US DoD group)" is no unit
  expect(runValueText(field("airframe_topology"), "blimp")).toBe("blimp");
  expect(runValueText(field("mission_name"), "")).toBe("empty");
  expect(runValueText(field("endurance_hours"), null)).toBe("empty");
});

test("a kit list reads as its text and unit", () => {
  expect(withUnit("3, 4", "Carbon rod diameters (mm)")).toBe("3, 4 mm");
  expect(withUnit("", "Carbon rod diameters (mm)")).toBe("empty");
});

test("the unit comes from the label, and only where it names one", () => {
  const form = SCHEMA.fabrication.form!;
  const labels = [
    ...[...MODEL.byKey.values()].filter(({ kind }) => kind === "number"),
    ...buildAssumptionGroups(SCHEMA).flatMap((group) => group.fields), ...form.core, ...form.advanced,
  ].map(({ label }) => label);
  const units = new Set(labels.map(unitOf));
  expect([...units].sort()).toEqual(["C", "MPa", "W", "g", "g/m^2", "h", "kg", "kg/kWh", "kg/m^2",
    "kg/m^3", "kg/m³", "km", "m", "m/s", "mm", null, "°C"].sort());
  expect(labels.filter((label) => unitOf(label) === null)).toEqual([
    "Battery reserve (fraction)",
    "Allow cells with a tentative datasheet or unconfirmed availability: 0 no, 1 yes", "Fuel reserve (fraction)", "Pusher installation factor (fraction, pusher layouts)",
    "Adhesive mass as a fraction of structure mass", "Ultimate-load safety factor",
    "Minimum spar insertion into the fuselage socket (skin to centreline), in root-tube diameters",
    "Most cloth layers a centreline overwrap may have"]);
  expect(unitOf("Carbon tube / rod bending (Young's) modulus (MPa), for boom stiffness")).toBe("MPa");
});

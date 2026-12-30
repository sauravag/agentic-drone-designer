import { expect, test } from "vitest";

import { buildSheetModel } from "../sheet/sheetModel";
import { SCHEMA } from "../test/fixtures";
import { splitFieldErrors, withServerErrors } from "./serverFieldErrors";

const MODEL = buildSheetModel(SCHEMA);
const SENT = { endurance_hours: 99, combat_radius_km: 15 };

test("an error that starts with a sheet field's label goes to that field, the rest stay for the thread", () => {
  const split = splitFieldErrors(["Endurance (h): Input should be less than or equal to 48", "request: Field required",
    "Endurance (h) without a colon"], MODEL, SENT);

  expect([...split.onFields]).toEqual([["endurance_hours", { message: "Input should be less than or equal to 48",
    value: 99 }]]);
  expect(split.rest).toEqual(["request: Field required", "Endurance (h) without a colon"]);
});

test("server errors show only while the field still holds the value that was sent, and local errors win", () => {
  const { onFields } = splitFieldErrors(["Endurance (h): too long", "Range: radius from base (km): too far"], MODEL,
    SENT);
  const local = new Map([["combat_radius_km", "Enter a number."]]);

  expect([...withServerErrors(local, onFields, { endurance_hours: 99, combat_radius_km: null })])
    .toEqual([["endurance_hours", "too long"], ["combat_radius_km", "Enter a number."]]);
  expect([...withServerErrors(new Map(), onFields, { endurance_hours: 4, combat_radius_km: 15 })])
    .toEqual([["combat_radius_km", "too far"]]);
});

test("a rule between fields shows only while every field it is about is as it was sent", () => {
  const sent = { design_wind_ms: 30, cruise_speed_ms: 25 };
  const { onFields } = splitFieldErrors(["Design headwind (m/s): must be below the cruise speed (25 m/s)"], MODEL,
    sent);
  expect([...withServerErrors(new Map(), onFields, sent).keys()]).toEqual(["design_wind_ms"]);
  expect([...withServerErrors(new Map(), onFields, { ...sent, cruise_speed_ms: 40 })]).toEqual([]);
});

test("a Group 1 refused a runway take-off clears when the size class changes, not only the launch", () => {
  const sent = { group_constraint: 1, airframe_layout: "pod_boom_tractor", airframe_topology: "auto",
    launch_method: "runway", runway_available: true };
  const { onFields } = splitFieldErrors(["Launch: Group 1 aircraft are hand-launched and land on their belly, with no "
    + "landing gear, so not from a runway; choose hand launch as the Launch, or Group 2 or Group 3 as the Size class "
    + "(US DoD group) for a runway take-off"], MODEL, sent);
  expect([...withServerErrors(new Map(), onFields, sent).keys()]).toEqual(["launch_method"]);
  expect([...withServerErrors(new Map(), onFields, { ...sent, group_constraint: 2 })]).toEqual([]);
  expect([...withServerErrors(new Map(), onFields, { ...sent, runway_available: false })]).toEqual([]);
});

test("with no server errors the local map is returned as is", () => {
  const local = new Map([["a", "b"]]);
  expect(withServerErrors(local, new Map(), {})).toBe(local);
});

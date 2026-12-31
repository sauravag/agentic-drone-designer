import { expect, test } from "vitest";

import type { FieldValue } from "../api/types";
import { parseResponse, REFERENCES, SCHEMA } from "../test/fixtures";
import { buildSheetModel } from "../sheet/sheetModel";
import { initMission, missionReducer, type MissionAction, type MissionState } from "./missionState";
import {
  buildRunRequest, changedAssumptions, changedCount, fieldsSetCount, kitAtDefault, notesToSend, PARSE_NOTES_MAX,
  runSource,
} from "./selectors";

const keys: ReadonlySet<string> = new Set(buildSheetModel(SCHEMA).byKey.keys());
const run = (...actions: MissionAction[]): MissionState => actions.reduce(missionReducer, initMission(SCHEMA));
const parsed = (fields: Record<string, FieldValue>, notes: string[], note_fields: string[][]) =>
  ({ type: "applyParse", response: parseResponse({ fields, notes, note_fields }), knownKeys: keys }) as const;
const lastEditId = (s: MissionState): number => s.thread.filter((e) => e.kind === "edit").at(-1)!.id;

const RADIUS_NOTE = "Mission radius taken as half the stated range: 40 km.";

test("drops a note whose field the parse did not fill", () => {
  const s = run(parsed({ endurance_hours: 6 }, ["Read from the request: endurance.", "Cruise speed not stated: assumed 18 m/s."],
    [[], ["cruise_speed_ms"]]));
  expect(notesToSend(s)).toEqual(["Read from the request: endurance."]);
});

test("drops a note once its field is edited by hand and restores it on Undo", () => {
  const s1 = run(parsed({ combat_radius_km: 40 }, [RADIUS_NOTE], [["combat_radius_km"]]));
  expect(notesToSend(s1)).toEqual([RADIUS_NOTE]);
  const s2 = missionReducer(s1, { type: "edit", changes: { combat_radius_km: 50 } });
  expect(notesToSend(s2)).toEqual([]);
  const s3 = missionReducer(s2, { type: "undo", entryId: lastEditId(s2) });
  expect(notesToSend(s3)).toEqual([RADIUS_NOTE]);
});

test("a note about several fields goes only while all of them are from its parse", () => {
  const s1 = run(parsed({ combat_radius_km: 40, endurance_hours: 6 }, ["both"], [["combat_radius_km", "endurance_hours"]]));
  expect(notesToSend(s1)).toEqual(["both"]);
  expect(notesToSend(missionReducer(s1, { type: "edit", changes: { endurance_hours: 7 } }))).toEqual([]);
});

test("drops an earlier parse's note when a later parse restates its field", () => {
  const s = run(parsed({ combat_radius_km: 40 }, [RADIUS_NOTE], [["combat_radius_km"]]), parsed({ combat_radius_km: 60 }, [], []));
  expect(notesToSend(s)).toEqual([]);
});

test("sends general notes only while a field from their parse is still from chat", () => {
  const s1 = run(parsed({ endurance_hours: 6 }, ["General note."], [[]]));
  expect(notesToSend(s1)).toEqual(["General note."]);
  const s2 = missionReducer(s1, { type: "applyReference", reference: REFERENCES[0]! });
  expect(notesToSend(s2)).toEqual([]);
});

test("repeated notes are sent once, in their first order", () => {
  const s = run(parsed({ endurance_hours: 6 }, ["b", "a", "b"], [[], [], []]));
  expect(notesToSend(s)).toEqual(["b", "a"]);
});

test("sends at most 20 notes", () => {
  const notes = Array.from({ length: 25 }, (_, i) => `Note ${i}.`);
  const s = run(parsed({ endurance_hours: 6 }, notes, notes.map(() => [])));
  expect(PARSE_NOTES_MAX).toBe(20);
  expect(notesToSend(s)).toEqual(notes.slice(0, 20));
});

test("runSource and buildRunRequest describe the sheet as it stands", () => {
  const s = run(parsed({ endurance_hours: 6 }, [], []), { type: "setAssumption", key: "liion_power_cell_max_c_rate", value: 3 });
  const body = buildRunRequest(s, "quick");
  expect(body).toMatchObject({ requirements: s.values, depth: "quick", source: "description", parse_notes: [] });
  expect(body.design_assumptions).toMatchObject({ liion_power_cell_max_c_rate: 3, liion_energy_cell_max_c_rate: 2 });
  expect(Object.keys(body.design_assumptions!)).toHaveLength(16);
  expect(buildRunRequest(initMission(SCHEMA), "quick")).not.toHaveProperty("design_assumptions");
  expect(runSource(initMission(SCHEMA))).toBe("form");
});

test("changedAssumptions is null at the defaults and refuses a blank value", () => {
  expect(changedAssumptions(initMission(SCHEMA))).toBeNull();
  const blank = run({ type: "setAssumption", key: "liion_power_cell_max_c_rate", value: null });
  expect(() => changedAssumptions(blank)).toThrow(/liion_power_cell_max_c_rate/);
});

test("the kit is sent only when it differs from the defaults", () => {
  const defaults = SCHEMA.fabrication.form!.defaults;
  expect(kitAtDefault(initMission(SCHEMA))).toBe(true);
  expect(buildRunRequest(initMission(SCHEMA), "quick")).not.toHaveProperty("kit");
  const kit = { ...defaults, values: { ...defaults.values, bed_width_m: 500 } };
  const s = run({ type: "setKit", kit });
  expect(kitAtDefault(s)).toBe(false);
  expect(buildRunRequest(s, "quick").kit).toBe(kit);
  expect(buildRunRequest(run({ type: "setKit", kit: structuredClone(defaults) }), "quick")).not.toHaveProperty("kit");
  const older = initMission({ ...SCHEMA, fabrication: { ...SCHEMA.fabrication, form: null } });
  expect(kitAtDefault(older)).toBe(true);
  expect(buildRunRequest(older, "quick")).not.toHaveProperty("kit");
});

test("fieldsSetCount counts every field not at its default origin", () => {
  expect(fieldsSetCount(initMission(SCHEMA))).toBe(0);
  const s = run(parsed({ endurance_hours: 6 }, [], []), { type: "edit", changes: { cruise_speed_ms: 22 } });
  expect(fieldsSetCount(s)).toBe(2);
});

test("a Jetson switch the ARK stack overrules is not counted: its row reads as default", () => {
  const s = missionReducer(initMission(SCHEMA), { type: "edit",
    changes: { companion_computer: true, flight_controller: "ark_jetson_pab" } });
  expect(fieldsSetCount(s)).toBe(1);
});

test("changedCount adds the assumptions and the kit to the fields; fieldsSetCount stays the fields alone", () => {
  const defaults = SCHEMA.fabrication.form!.defaults;
  const kit = { ...defaults, rods: "3", values: { ...defaults.values, bed_width_m: 500 } };
  const kitOnly = run({ type: "setKit", kit });
  const assumptionOnly = run({ type: "setAssumption", key: "liion_power_cell_max_c_rate", value: 3 });
  expect([initMission(SCHEMA), kitOnly, assumptionOnly].map(changedCount)).toEqual([0, 2, 1]);
  expect([kitOnly, assumptionOnly].map(fieldsSetCount)).toEqual([0, 0]);
  const all = run({ type: "setKit", kit }, { type: "setAssumption", key: "liion_power_cell_max_c_rate", value: null },
    { type: "edit", changes: { endurance_hours: 3 } });
  expect(changedCount(all)).toBe(4);
  const reset = [{ type: "resetKit" }, { type: "resetAssumptions" }] as const;
  expect(changedCount(reset.reduce<MissionState>(missionReducer, all))).toBe(1);
  expect(changedCount(initMission({ ...SCHEMA, fabrication: { ...SCHEMA.fabrication, form: null } }))).toBe(0);
});

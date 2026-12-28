import { describe, expect, test } from "vitest";

import type { FieldValue } from "../api/types";
import { parseResponse, REFERENCES, SCHEMA } from "../test/fixtures";
import { buildSheetModel } from "../sheet/sheetModel";
import { canUndo, initMission, missionReducer, type MissionAction, type MissionState } from "./missionState";

const keys: ReadonlySet<string> = new Set(buildSheetModel(SCHEMA).byKey.keys());
const run = (...actions: MissionAction[]): MissionState => actions.reduce(missionReducer, initMission(SCHEMA));
const parsed = (fields: Record<string, FieldValue>, extra: Parameters<typeof parseResponse>[0] = {}): MissionAction =>
  ({ type: "applyParse", response: parseResponse({ fields, ...extra }), knownKeys: keys });

/** Deep-freezes a value so any mutation by the reducer throws (ES modules run in strict mode). */
function deepFreeze<T>(value: T): T {
  if (value !== null && typeof value === "object" && !Object.isFrozen(value)) {
    Object.freeze(value);
    Object.values(value).forEach(deepFreeze);
  }
  return value;
}

const lastEditId = (s: MissionState): number => s.thread.filter((e) => e.kind === "edit").at(-1)!.id;

test("starts from the schema defaults with every origin default", () => {
  const s = initMission(SCHEMA);
  expect(s.values).toEqual(SCHEMA.defaults);
  expect(new Set(Object.values(s.origins))).toEqual(new Set(["default"]));
  expect(Object.keys(s.assumptions)).toHaveLength(16);
  expect(s.assumptions.liion_energy_cell_max_c_rate).toBe(2);
  expect(s.thread).toEqual([]);
});

test("a hand edit sets origin user and posts a note with the old value", () => {
  const s = run({ type: "edit", changes: { endurance_hours: 3 } });
  expect(s.values.endurance_hours).toBe(3);
  expect(s.origins.endurance_hours).toBe("user");
  expect(s.thread.at(-1)).toMatchObject({ kind: "edit", undone: false,
    changes: [{ key: "endurance_hours", from: 2, to: 3, fromOrigin: "default" }] });
});

test("an edit to the same value posts nothing", () => {
  const s0 = initMission(SCHEMA);
  expect(missionReducer(s0, { type: "edit", changes: { endurance_hours: 2 } })).toBe(s0);
});

test("an edit keeps only the keys that changed", () => {
  const s = run({ type: "edit", changes: { endurance_hours: 2, cruise_speed_ms: 20 } });
  expect(s.thread.at(-1)).toMatchObject({ kind: "edit", changes: [{ key: "cruise_speed_ms", from: 18, to: 20 }] });
  expect(s.origins.endurance_hours).toBe("default");
});

test("Undo restores the value and origin and marks the note undone", () => {
  const edited = run({ type: "edit", changes: { endurance_hours: 3 } });
  const id = lastEditId(edited);
  expect(canUndo(edited, id)).toBe(true);
  const s = missionReducer(edited, { type: "undo", entryId: id });
  expect(s.values.endurance_hours).toBe(2);
  expect(s.origins.endurance_hours).toBe("default");
  expect(s.thread.find((e) => e.id === id)).toMatchObject({ kind: "edit", undone: true });
  expect(canUndo(s, id)).toBe(false);
});

test("Undo is refused once the field changed again", () => {
  const first = run({ type: "edit", changes: { endurance_hours: 3 } });
  const firstId = lastEditId(first);
  const s = missionReducer(first, { type: "edit", changes: { endurance_hours: 4 } });
  expect(canUndo(s, firstId)).toBe(false);
  expect(missionReducer(s, { type: "undo", entryId: firstId })).toBe(s);
});

test("Undo is refused for an entry that is not an edit or does not exist", () => {
  const s = run({ type: "userMessage", text: "hello" });
  expect(canUndo(s, s.thread[0]!.id)).toBe(false);
  expect(canUndo(s, 999)).toBe(false);
  expect(missionReducer(s, { type: "undo", entryId: 999 })).toBe(s);
});

test("Undo is refused once a parse restates the field with its old value", () => {
  const edited = run({ type: "edit", changes: { endurance_hours: 3 } });
  const s = missionReducer(edited, parsed({ endurance_hours: 3 }));
  expect(canUndo(s, lastEditId(edited))).toBe(false);
});

test("picking a reference fills every field with origin reference", () => {
  const ref = REFERENCES[1]!;
  const s = run({ type: "edit", changes: { endurance_hours: 9 } }, { type: "applyReference", reference: ref });
  expect(s.values).toMatchObject(ref.requirements);
  for (const key of Object.keys(ref.requirements)) expect(s.origins[key]).toBe("reference");
  expect(s.thread.at(-1)).toMatchObject({ kind: "reference", name: ref.name });
});

test("starting from defaults puts every value back with origin default and posts a note", () => {
  const s = run(parsed({ endurance_hours: 6 }), { type: "applyDefaults" });
  expect(s.values).toEqual(SCHEMA.defaults);
  expect(new Set(Object.values(s.origins))).toEqual(new Set(["default"]));
  expect(s.thread.at(-1)).toMatchObject({ kind: "defaults" });
});

test("a parse fills only the stated, known fields with origin chat", () => {
  const chips = [{ field: "endurance_hours", label: "Endurance", text: "6 h" }];
  const s = run(parsed({ endurance_hours: 6, ghost: 1 }, { chips }));
  expect(s.values.endurance_hours).toBe(6);
  expect(s.origins.endurance_hours).toBe("chat");
  expect(s.values).not.toHaveProperty("ghost");
  expect(s.origins).not.toHaveProperty("ghost");
  expect(s.values.cruise_speed_ms).toBe(18);
  expect(s.origins.cruise_speed_ms).toBe("default");
  expect(s.thread).toHaveLength(1);
  expect(s.thread[0]).toMatchObject({ kind: "understood", chips, notes: [] });
});

test("a parse with no chips, notes or question posts nothing to the thread", () => {
  const s = run(parsed({ endurance_hours: 6 }));
  expect(s.thread).toEqual([]);
  expect(s.origins.endurance_hours).toBe("chat");
});

test("a clarification posts the question and still fills the stated fields", () => {
  const s = run(parsed({ mission_name: "Recon" }, { status: "clarification", clarification: "How long should it fly?" }));
  expect(s.values.mission_name).toBe("Recon");
  expect(s.origins.mission_name).toBe("chat");
  expect(s.thread.at(-1)).toEqual({ id: expect.any(Number), kind: "agent", text: "How long should it fly?" });
});

test("parse notes are kept with their fields and their parse", () => {
  const s = run(parsed({ endurance_hours: 6 }, { notes: ["a", "b"], note_fields: [["endurance_hours"]] }));
  expect(s.parseNotes).toEqual([
    { text: "a", fields: ["endurance_hours"], parseId: s.chatParse.endurance_hours },
    { text: "b", fields: [], parseId: s.chatParse.endurance_hours },
  ]);
  expect(s.thread.at(-1)).toMatchObject({ kind: "understood", notes: ["a", "b"] });
});

test("thread entries and parses get distinct ids", () => {
  const s = run({ type: "userMessage", text: "x" }, parsed({ endurance_hours: 6 }, { notes: ["n"] }),
    { type: "agentMessage", text: "y" }, { type: "error", message: "bad" });
  const ids = [...s.thread.map((e) => e.id), s.chatParse.endurance_hours];
  expect(new Set(ids).size).toBe(ids.length);
  expect(s.thread.at(-1)).toMatchObject({ kind: "error", message: "bad", details: [] });
  expect(s.thread[0]).toMatchObject({ kind: "user", text: "x" });
  expect(s.thread[2]).toMatchObject({ kind: "agent", text: "y" });
});

test("assumptions can be set and reset without posting a note", () => {
  const set = run({ type: "setAssumption", key: "liion_power_cell_max_c_rate", value: 3 });
  expect(set.assumptions.liion_power_cell_max_c_rate).toBe(3);
  expect(set.thread).toEqual([]);
  expect(run({ type: "setAssumption", key: "liion_power_cell_max_c_rate", value: null }).assumptions.liion_power_cell_max_c_rate).toBeNull();
  expect(missionReducer(set, { type: "resetAssumptions" }).assumptions).toEqual(set.assumptionDefaults);
});

test("an unknown assumption key is ignored", () => {
  const s0 = initMission(SCHEMA);
  expect(missionReducer(s0, { type: "setAssumption", key: "ghost", value: 1 })).toBe(s0);
});

test("New design clears the thread, the notes and the assumptions", () => {
  const s = run(parsed({ endurance_hours: 6 }, { notes: ["n"] }), { type: "edit", changes: { cruise_speed_ms: 22 } },
    { type: "setAssumption", key: "liion_power_cell_max_c_rate", value: 3 }, { type: "newDesign" });
  const fresh = initMission(SCHEMA);
  expect(s.values).toEqual(fresh.values);
  expect(s.origins).toEqual(fresh.origins);
  expect(s.chatParse).toEqual({});
  expect(s.thread).toEqual([]);
  expect(s.parseNotes).toEqual([]);
  expect(s.assumptions).toEqual(fresh.assumptions);
  expect(s.writers).toEqual({});
});

test("the reducer never mutates its input", () => {
  const actions: MissionAction[] = [
    { type: "userMessage", text: "x" },
    parsed({ endurance_hours: 6 }, { notes: ["n"], chips: [{ field: "endurance_hours", label: "E", text: "6" }] }),
    { type: "edit", changes: { endurance_hours: 7 } },
    { type: "applyReference", reference: REFERENCES[0]! },
    { type: "applyDefaults" },
    { type: "setAssumption", key: "liion_power_cell_max_c_rate", value: 3 },
    { type: "resetAssumptions" },
    { type: "agentMessage", text: "y" },
    { type: "error", message: "e", details: ["d"] },
    { type: "newDesign" },
  ];
  let state = deepFreeze(initMission(SCHEMA));
  for (const action of actions) {
    state = deepFreeze(missionReducer(state, deepFreeze(action)));
  }
  const edited = deepFreeze(run({ type: "edit", changes: { endurance_hours: 3 } }));
  expect(() => missionReducer(edited, { type: "undo", entryId: lastEditId(edited) })).not.toThrow();
});

test("an older edit cannot be undone after a later parse and edit put the same value back", () => {
  const p1 = run(parsed({ combat_radius_km: 40 }, { notes: ["P1"], note_fields: [["combat_radius_km"]] }));
  const a = missionReducer(p1, { type: "edit", changes: { combat_radius_km: 50 } });
  const editA = lastEditId(a);
  const p2 = missionReducer(a, parsed({ combat_radius_km: 60 }, { notes: ["P2"], note_fields: [["combat_radius_km"]] }));
  const b = missionReducer(p2, { type: "edit", changes: { combat_radius_km: 50 } });
  expect(canUndo(b, editA)).toBe(false);
  expect(missionReducer(b, { type: "undo", entryId: editA })).toBe(b);
  const undoneB = missionReducer(b, { type: "undo", entryId: lastEditId(b) });
  expect(undoneB.values.combat_radius_km).toBe(60);
  expect(undoneB.origins.combat_radius_km).toBe("chat");
  expect(undoneB.chatParse.combat_radius_km).toBe(p2.chatParse.combat_radius_km);
  expect(canUndo(undoneB, editA)).toBe(false);
});

test("an older edit cannot be undone after a reference pick and an edit put the same value back", () => {
  const a = run({ type: "edit", changes: { endurance_hours: 3 } });
  const editA = lastEditId(a);
  const ref = { ...REFERENCES[0]!, requirements: { endurance_hours: 5 } };
  const b = [{ type: "applyReference", reference: ref } as const, { type: "edit", changes: { endurance_hours: 3 } } as const]
    .reduce(missionReducer, a);
  expect(canUndo(b, editA)).toBe(false);
  const undoneB = missionReducer(b, { type: "undo", entryId: lastEditId(b) });
  expect(undoneB.values.endurance_hours).toBe(5);
  expect(undoneB.origins.endurance_hours).toBe("reference");
});

test("two undos in a row, newest first, walk back through stacked edits", () => {
  const a = run({ type: "edit", changes: { endurance_hours: 3, cruise_speed_ms: 20 } });
  const editA = lastEditId(a);
  const b = missionReducer(a, { type: "edit", changes: { endurance_hours: 4 } });
  expect(canUndo(b, editA)).toBe(false);
  const undoneB = missionReducer(b, { type: "undo", entryId: lastEditId(b) });
  expect(undoneB.values.endurance_hours).toBe(3);
  expect(undoneB.origins.endurance_hours).toBe("user");
  expect(canUndo(undoneB, editA)).toBe(true);
  const undoneA = missionReducer(undoneB, { type: "undo", entryId: editA });
  expect(undoneA.values).toMatchObject({ endurance_hours: 2, cruise_speed_ms: 18 });
  expect(undoneA.origins).toMatchObject({ endurance_hours: "default", cruise_speed_ms: "default" });
});

test("Undo over a chat field restores exactly the parse that wrote it", () => {
  const p = run(parsed({ endurance_hours: 6 }));
  const e = missionReducer(p, { type: "edit", changes: { endurance_hours: 7 } });
  expect(e.chatParse).not.toHaveProperty("endurance_hours");
  const u = missionReducer(e, { type: "undo", entryId: lastEditId(e) });
  expect(u.chatParse).toEqual(p.chatParse);
  expect(u.origins.endurance_hours).toBe("chat");
});

test("an edit ignores keys the schema does not have", () => {
  const s0 = initMission(SCHEMA);
  expect(missionReducer(s0, { type: "edit", changes: { ghost: 1 } })).toBe(s0);
  const s = missionReducer(s0, { type: "edit", changes: { ghost: 1, endurance_hours: 3 } });
  expect(s.values).not.toHaveProperty("ghost");
  expect(s.thread.at(-1)).toMatchObject({ kind: "edit", changes: [{ key: "endurance_hours" }] });
});

test("a reference applies only the keys the schema has", () => {
  const ref = { ...REFERENCES[0]!, requirements: { ...REFERENCES[0]!.requirements, ghost: 1 } };
  const s = run({ type: "applyReference", reference: ref });
  expect(s.values).not.toHaveProperty("ghost");
  expect(s.origins).not.toHaveProperty("ghost");
});

test("inherited names like constructor are not schema keys for edit, reference or assumption", () => {
  const s0 = initMission(SCHEMA);
  const inherited = ["constructor", "toString", "__proto__", "hasOwnProperty"];
  for (const key of inherited) {
    expect(missionReducer(s0, { type: "edit", changes: { [key]: 1 } })).toBe(s0);
    expect(missionReducer(s0, { type: "setAssumption", key, value: 1 })).toBe(s0);
  }
  const ref = { ...REFERENCES[0]!, requirements: { ...REFERENCES[0]!.requirements, constructor: 1, toString: "x" } };
  const s = missionReducer(s0, { type: "applyReference", reference: ref });
  expect(Object.hasOwn(s.values, "constructor")).toBe(false);
  expect(Object.hasOwn(s.origins, "toString")).toBe(false);
});

test("the describe box's unsent text is part of the draft: kept by other moves, cleared by New design", () => {
  expect(initMission(SCHEMA).describeText).toBe("");

  const typed = run({ type: "setDescribeText", text: "six hours" });
  expect(typed.describeText).toBe("six hours");
  expect(missionReducer(typed, { type: "edit", changes: { endurance_hours: 6 } }).describeText).toBe("six hours");

  expect(missionReducer(deepFreeze(typed), { type: "newDesign" }).describeText).toBe("");
});

describe("the laser kit", () => {
  const defaults = SCHEMA.fabrication.form!.defaults;
  const changed = { ...defaults, rods: "3" };

  test("starts at the schema's defaults; an edit posts no note and resetKit puts them back", () => {
    expect(initMission(SCHEMA)).toMatchObject({ kit: defaults, kitDefaults: defaults });
    const s = run({ type: "setKit", kit: changed });
    expect(s.kit).toBe(changed);
    expect(s.thread).toEqual([]);
    expect(missionReducer(s, { type: "resetKit" }).kit).toEqual(defaults);
  });

  test("New design resets it; a reference and Start from defaults leave it", () => {
    const s = run({ type: "setKit", kit: changed });
    expect(missionReducer(s, { type: "applyReference", reference: REFERENCES[0]! }).kit).toBe(changed);
    expect(missionReducer(s, { type: "applyDefaults" }).kit).toBe(changed);
    expect(missionReducer(s, { type: "newDesign" }).kit).toEqual(defaults);
  });

  test("without the kit form there is no kit, and none can be set", () => {
    const none = initMission({ ...SCHEMA, fabrication: { ...SCHEMA.fabrication, form: null } });
    expect(none).toMatchObject({ kit: null, kitDefaults: null });
    expect(missionReducer(none, { type: "setKit", kit: changed })).toBe(none);
  });
});

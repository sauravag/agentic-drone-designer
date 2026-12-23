import { describe, expect, test } from "vitest";

import { FAILED_ROW_MESSAGE, META_DOCKER, META_HOST, parseResponse, REFERENCES, RUN_PAGE, RUN_PAGE_2, SCHEMA, withExtraChoiceField } from "../test/fixtures";
import schemaJson from "../test/fixtures/schema.json";
import { BAD_RESPONSE_MESSAGE } from "./client";
import { initMission, missionReducer } from "../mission/missionState";
import { buildRunRequest } from "../mission/selectors";
import { fieldError } from "../sheet/validate";
import { buildSheetModel } from "../sheet/sheetModel";
import { asMeta, asParseResponse, asReferences, asRunPage, asRunStart, asSchema } from "./guards";

describe("asSchema", () => {
  test("asSchema accepts the real schema fixture", () => {
    expect(SCHEMA.layout[0]).toEqual({ title: "Name", keys: ["mission_name"] });
    expect(SCHEMA.limits.mission_name_max_chars).toBe(200);
  });

  test("asSchema rejects a body without sections", () => {
    expect(() => asSchema({ ...SCHEMA, sections: undefined })).toThrow(BAD_RESPONSE_MESSAGE);
  });

  test("asSchema rejects a number field whose bound is not a number", () => {
    const [first, ...rest] = SCHEMA.sections;
    const broken = { ...first!, fields: [{ ...first!.fields[0]!, min: "0" }] };
    expect(() => asSchema({ ...SCHEMA, sections: [broken, ...rest] })).toThrow(BAD_RESPONSE_MESSAGE);
  });

  test("asSchema fills mission_name_max_chars with null when an older server omits it", () => {
    const limits = { description_max_chars: 2000 };
    expect(asSchema({ ...SCHEMA, limits }).limits).toEqual({ description_max_chars: 2000, mission_name_max_chars: null,
      chat_max_chars: null });
  });

  test("asSchema keeps numeric choice values as numbers", () => {
    const values = (SCHEMA.choices["group_constraint"] ?? []).map((o) => o.value);
    expect(values).toContain("auto");
    expect(values.some((v) => typeof v === "number")).toBe(true);
  });

  test("asSchema rejects a choice option whose value is an object", () => {
    const choices = { ...SCHEMA.choices, odd: [{ value: { a: 1 }, label: "Odd" }] };
    expect(() => asSchema({ ...SCHEMA, choices })).toThrow(BAD_RESPONSE_MESSAGE);
  });
});

describe("asSchema: a default the sheet can't render", () => {
  const defaults = { ...SCHEMA.defaults, waypoints_km: [[0, 0], [5, 2]], wind_profile: { surface_ms: 4 } };

  test("is tolerated and kept as the server sent it", () => {
    const schema = asSchema({ ...SCHEMA, defaults });

    expect(schema.defaults["waypoints_km"]).toEqual([[0, 0], [5, 2]]);
    expect(schema.defaults["wind_profile"]).toEqual({ surface_ms: 4 });
  });

  test("is not rendered, and travels back unchanged in the run's requirements", () => {
    const schema = asSchema({ ...SCHEMA, defaults });

    expect(buildSheetModel(schema).byKey.has("waypoints_km")).toBe(false);
    expect(buildSheetModel(schema).byKey.has("wind_profile")).toBe(false);
    const body = buildRunRequest(initMission(schema), "quick");
    expect(body.requirements).toMatchObject({ waypoints_km: [[0, 0], [5, 2]], wind_profile: { surface_ms: 4 } });
  });

  test("other bad values still reject the schema", () => {
    expect(() => asSchema({ ...SCHEMA, defaults: { ...SCHEMA.defaults, x: Number.NaN } })).toThrow(BAD_RESPONSE_MESSAGE);
  });
});

describe("withExtraChoiceField", () => {
  test("adds a choice field placed after the first key of the named section", () => {
    const section = SCHEMA.layout[1]!;
    const schema = withExtraChoiceField(SCHEMA, section.title);

    expect(schema.choices["a_future_choice"]).toEqual([
      { value: "unstated", label: "Not stated" },
      { value: "eo", label: "EO camera" },
    ]);
    expect(schema.labels["a_future_choice"]).toBe("A future choice");
    expect(schema.defaults["a_future_choice"]).toBe("unstated");
    expect(schema.layout[1]!.keys).toEqual([section.keys[0], "a_future_choice", ...section.keys.slice(1)]);
    expect(SCHEMA.defaults["a_future_choice"]).toBeUndefined();
  });

  test("leaves the layout alone when no section is named", () => {
    expect(withExtraChoiceField(SCHEMA).layout).toEqual(SCHEMA.layout);
  });
});

describe("asReferences", () => {
  test("accepts the real references fixture", () => {
    expect(REFERENCES.length).toBeGreaterThan(0);
    expect(REFERENCES.every((r) => typeof r.requirements === "object")).toBe(true);
  });

  test("rejects a body that is not a list", () => {
    expect(() => asReferences({ items: [] })).toThrow(BAD_RESPONSE_MESSAGE);
  });

  test("rejects a reference whose image_url is a number", () => {
    expect(() => asReferences([{ ...REFERENCES[0]!, image_url: 3 }])).toThrow(BAD_RESPONSE_MESSAGE);
  });
});

describe("asMeta", () => {
  test("accepts both meta fixtures", () => {
    expect(asMeta(META_HOST)).toEqual(META_HOST);
    expect(asMeta(META_DOCKER).depths.every((d) => d.available)).toBe(true);
  });

  test("drops a depth id this client does not know and keeps the known ones", () => {
    const turbo = { id: "turbo", label: "Turbo", available: true, hint: null };
    const depths = [META_HOST.depths[0], turbo, ...META_HOST.depths.slice(1)];
    expect(asMeta({ ...META_HOST, depths }).depths).toEqual(META_HOST.depths);
  });
});

describe("asParseResponse", () => {
  test("asParseResponse gives each note no fields when an older server omits note_fields", () => {
    const { note_fields, ...old } = parseResponse({ notes: ["a", "b"] });
    expect(note_fields).toEqual([[], []]);
    expect(asParseResponse(old).note_fields).toEqual([[], []]);
  });

  test("keeps note_fields when the server sends them", () => {
    const body = parseResponse({ notes: ["assumed 18 m/s"], note_fields: [["cruise_speed_ms"]] });
    expect(asParseResponse(body).note_fields).toEqual([["cruise_speed_ms"]]);
  });

  test("rejects an unknown status", () => {
    expect(() => asParseResponse({ ...parseResponse({}), status: "maybe" })).toThrow(BAD_RESPONSE_MESSAGE);
  });

  test("pads note_fields that are shorter than notes with empty lists", () => {
    const body = parseResponse({ notes: ["a", "b"], note_fields: [["cruise_speed_ms"]] });
    expect(asParseResponse(body).note_fields).toEqual([["cruise_speed_ms"], []]);
  });

  test("truncates note_fields that are longer than notes", () => {
    const body = parseResponse({ notes: ["a"], note_fields: [["cruise_speed_ms"], ["endurance_hours"]] });
    expect(asParseResponse(body).note_fields).toEqual([["cruise_speed_ms"]]);
  });
});

describe("asRunStart and asRunPage", () => {
  test("asRunStart accepts a job id or a clarification", () => {
    expect(asRunStart({ job_id: "j1", clarification: null })).toEqual({ job_id: "j1", clarification: null });
    expect(asRunStart({ job_id: null, clarification: "Which frame?" }).clarification).toBe("Which frame?");
  });

  test("asRunStart rejects a numeric job id", () => {
    expect(() => asRunStart({ job_id: 1, clarification: null })).toThrow(BAD_RESPONSE_MESSAGE);
  });

  test("asRunPage accepts the error status and an unknown one", () => {
    expect(asRunPage(RUN_PAGE).items.map((i) => i.status)).toEqual(["converged", "error", "mystery"]);
  });

  test("asRunPage accepts a depth this client does not know", () => {
    const [first, ...rest] = RUN_PAGE.items;
    const page = { ...RUN_PAGE, items: [{ ...first!, depth: "overnight" }, ...rest] };
    expect(asRunPage(page).items.map((i) => i.depth)).toEqual(["overnight", "quick", null]);
  });

  test("asRunPage rejects a page without has_more", () => {
    const { has_more, ...rest } = RUN_PAGE;
    expect(has_more).toBe(false);
    expect(() => asRunPage(rest)).toThrow(BAD_RESPONSE_MESSAGE);
  });
});

describe("list and object values (Phase 2 follow-up)", () => {
  test("a reference or parse field holding a list passes through", () => {
    const raw = { ...REFERENCES[0], requirements: { ...REFERENCES[0]!.requirements, waypoints: [[1, 2]] } };
    expect(asReferences([raw])[0]!.requirements.waypoints).toEqual([[1, 2]]);
    expect(asParseResponse(parseResponse({ fields: { tags: ["a"] } })).fields.tags).toEqual(["a"]);
  });

  test("an object value passes through too", () => {
    const raw = { ...REFERENCES[0], requirements: { site: { lat: 1 } } };
    expect(asReferences([raw])[0]!.requirements.site).toEqual({ lat: 1 });
  });
});

describe("a list value in a reference", () => {
  test("flows unchanged into the run request, and validate calls it invalid on a number field", () => {
    const raw = { ...REFERENCES[0], requirements: { payload_mass_kg: [1, 2] } };
    const [reference] = asReferences([raw]);
    const state = missionReducer(initMission(SCHEMA), { type: "applyReference", reference: reference! });
    expect(buildRunRequest(state, "quick").requirements.payload_mass_kg).toEqual([1, 2]);
    const field = buildSheetModel(SCHEMA).byKey.get("payload_mass_kg")!;
    expect(fieldError(field, [1, 2])).toBe("Enter a number.");
  });
});

describe("Phase 5 list and schema keys", () => {
  const RUN_ID = /^[0-9]{8}T[0-9]{6}Z-[a-z0-9]+(?:-[a-z0-9]+)*$/; // src/ui/run_folder.py RUN_ID_PATTERN

  test("every fixture run id and parent id is a real run id", () => {
    for (const item of [...RUN_PAGE.items, ...RUN_PAGE_2.items]) {
      expect(item.run_id).toMatch(RUN_ID);
      if (item.parent_run_id !== null) expect(item.parent_run_id).toMatch(RUN_ID);
    }
    expect(RUN_PAGE_2).toMatchObject({ page: 2, total: 4, has_more: false });
    expect(RUN_PAGE_2.items[0]).toMatchObject({ run_id: "20261217T090000Z-older", mission_name: "Older mission",
      status: "converged" });
  });

  test("list items read change_text, null when missing", () => {
    const read = asRunPage(RUN_PAGE);
    expect(read.items.map((i) => i.change_text)).toEqual([null, "from description",
      "Longer endurance (from run 20261218T080000Z-ridge, edited)"]);
    const { change_text, ...bare } = RUN_PAGE.items[1]!;
    expect(asRunPage({ ...RUN_PAGE, items: [bare] }).items[0]!.change_text).toBeNull();
  });

  test("list items read the stored message, null when missing", () => {
    const read = asRunPage(RUN_PAGE);
    expect(read.items.map((i) => i.message)).toEqual([null, FAILED_ROW_MESSAGE, null]);
    const { message, ...bare } = RUN_PAGE.items[1]!;
    expect(asRunPage({ ...RUN_PAGE, items: [bare] }).items[0]!.message).toBeNull();
    expect(() => asRunPage({ ...RUN_PAGE, items: [{ ...bare, message: 3 }] })).toThrow(BAD_RESPONSE_MESSAGE);
  });

  test("schema limits read chat_max_chars, null when missing", () => {
    expect(typeof SCHEMA.limits.chat_max_chars).toBe("number");
    const limits = { description_max_chars: 2000 };
    expect(asSchema({ ...SCHEMA, limits }).limits.chat_max_chars).toBeNull();
  });
});

describe("asSchema: the laser kit form", () => {
  const { defaults } = SCHEMA.fabrication;
  const form = SCHEMA.fabrication.form!;
  const withForm = (changes: object) => ({ ...SCHEMA, fabrication: { defaults, form: { ...form, ...changes } } });

  test("the real schema's form reads whole", () => {
    expect(form).toEqual(schemaJson.fabrication.form);
    expect(form.core[0]).toEqual({ key: "bed_width_m", label: "Bed width (mm)", help: "Laser bed width (m).", min: 0,
      max: null, min_exclusive: true, whole: false });
    expect(form.tables.map((t) => t.key)).toEqual(["sheets", "tubes"]);
    expect(form.lists.map((l) => l.key)).toEqual(["rods", "dbox"]);
    expect([...form.core, ...form.advanced].map((f) => f.key).sort()).toEqual(Object.keys(form.defaults.values).sort());
  });

  test("a schema without the kit form reads as null", () => {
    expect(asSchema({ ...SCHEMA, fabrication: { defaults } }).fabrication.form).toBeNull();
    expect(asSchema({ ...SCHEMA, fabrication: { defaults, form: null } }).fabrication.form).toBeNull();
  });

  test.each([
    ["no defaults", { defaults: undefined }],
    ["a default in text", { defaults: { ...form.defaults, values: { bed_width_m: "600" } } }],
    ["a field without its bound", { core: [{ ...form.core[0], min: undefined }] }],
    ["a bound in text", { advanced: [{ ...form.advanced[0], max: "1" }] }],
    ["an unknown table", { tables: [{ ...form.tables[0], key: "foams" }] }],
    ["an unknown kind of column", { tables: [{ ...form.tables[0], columns: [{ name: "Name", kind: "date" }] }] }],
    ["an unknown list", { lists: [{ ...form.lists[0], key: "foams" }] }],
  ])("a form with %s is a bad response", (_name, changes) => {
    expect(() => asSchema(withForm(changes))).toThrow(BAD_RESPONSE_MESSAGE);
  });
});

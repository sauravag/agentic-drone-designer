import { describe, expect, test } from "vitest";

import { SCHEMA } from "../test/fixtures";
import schemaJson from "../test/fixtures/schema.json";
import { Malformed } from "./guardPrimitives";
import { kitForm, readKitFormSchema } from "./kitGuards";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Raw = Record<string, any>;
const rawForm = (): Raw => structuredClone(schemaJson.fabrication.form);

describe("readKitFormSchema", () => {
  test("the real schema's form reads whole", () => {
    expect(readKitFormSchema(rawForm())).toEqual({ form: rawForm(), is_form_damaged: false });
    expect(SCHEMA.fabrication.form).toEqual(rawForm());
  });

  test.each([["missing", undefined], ["null", null]])("a form that is %s is an older server's, not a damaged one",
    (_name, raw) => {
      expect(readKitFormSchema(raw)).toEqual({ form: null, is_form_damaged: false });
    });

  const DAMAGE: [string, (raw: Raw) => void][] = [
    ["no defaults", (raw) => { delete raw.defaults; }],
    ["a default in text", (raw) => { raw.defaults.values.bed_width_m = "600"; }],
    ["a field without its bound", (raw) => { delete raw.core[0].min; }],
    ["a bound in text", (raw) => { raw.advanced[0].max = "1"; }],
    ["a field whose label is a number", (raw) => { raw.core[1].label = 3; }],
    ["a core field without a default", (raw) => { delete raw.defaults.values.kerf_m; }],
    ["an advanced field with a blank default", (raw) => { raw.defaults.values.safety_factor = null; }],
    ["an unknown table", (raw) => { raw.tables[0].key = "foams"; }],
    ["an unknown kind of column", (raw) => { raw.tables[0].columns[0].kind = "date"; }],
    ["an unknown list", (raw) => { raw.lists[0].key = "foams"; }],
    ["no limits", (raw) => { delete raw.limits; }],
    ["a limit in text", (raw) => { raw.limits.table_rows = "100"; }],
    ["fields that are not a list", (raw) => { raw.core = {}; }],
  ];
  test.each(DAMAGE)("a form with %s is dropped whole and said to be damaged", (_name, damage) => {
    const raw = rawForm();
    damage(raw);
    expect(readKitFormSchema(raw)).toEqual({ form: null, is_form_damaged: true });
  });

  test.each([["a list", []], ["text", "x"], ["a number", 3]])("%s is damaged too", (_name, raw) => {
    expect(readKitFormSchema(raw)).toEqual({ form: null, is_form_damaged: true });
  });
});

describe("kitForm", () => {
  test("gives back the server's own object, unknown keys included", () => {
    const raw = { ...rawForm().defaults, future: 1 };
    expect(kitForm(raw)).toBe(raw);
  });

  test("blank numbers and cells read", () => {
    const raw = rawForm().defaults;
    raw.values.kerf_m = null;
    raw.tubes[0]["OD (mm)"] = null;
    expect(kitForm(raw).values.kerf_m).toBeNull();
  });

  const DAMAGE: [string, (raw: Raw) => void][] = [
    ["values that are a list", (raw) => { raw.values = []; }],
    ["an infinite value", (raw) => { raw.values.kerf_m = Infinity; }],
    ["a true cell", (raw) => { raw.sheets[0].Name = true; }],
    ["a row that is null", (raw) => { raw.tubes[0] = null; }],
    ["no sheets", (raw) => { delete raw.sheets; }],
    ["rods that are a number", (raw) => { raw.rods = 3; }],
    ["no D-box list", (raw) => { delete raw.dbox; }],
  ];
  test.each(DAMAGE)("a kit with %s is refused", (_name, damage) => {
    const raw = rawForm().defaults;
    damage(raw);
    expect(() => kitForm(raw)).toThrow(Malformed);
  });
});

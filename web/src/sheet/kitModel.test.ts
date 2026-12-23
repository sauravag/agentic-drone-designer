import { describe, expect, test } from "vitest";

import type { KitForm } from "../api/types";
import { SCHEMA } from "../test/fixtures";
import { assumptionBoundsText } from "./assumptionModel";
import {
  changedKitCount, ENTER_A_WHOLE_NUMBER, firstChangedKitId, helpBeyondLabel, isBlankRow, isKitChanged, kitErrorKey,
  kitErrors, kitField,
} from "./kitModel";

const FORM = SCHEMA.fabrication.form!;
const KIT = FORM.defaults;
const withValues = (values: Record<string, number | null>): KitForm =>
  ({ ...KIT, values: { ...KIT.values, ...values } });

test("a setting's bounds are the schema's, in the assumptions' words", () => {
  const specs = [...FORM.core, ...FORM.advanced];
  expect(Object.fromEntries(specs.map((spec) => [spec.key, assumptionBoundsText(kitField(spec))]))).toMatchObject({
    bed_width_m: "> 0", margin_m: "≥ 0", glue_fraction: "0–1", overwrap_max_layers: "1–1000" });
});

describe("kitErrors", () => {
  test("the defaults have none", () => {
    expect(kitErrors(FORM, KIT).size).toBe(0);
  });

  test("a blank, a value out of bounds and a fraction of a whole number, in the order shown", () => {
    const kit = withValues({ overwrap_max_layers: 12.5, glue_fraction: 2, bed_width_m: null, bed_height_m: 0 });
    expect([...kitErrors(FORM, kit)]).toEqual([
      ["bed_width_m", "Enter a number."],
      ["bed_height_m", "Enter a value above 0."],
      ["glue_fraction", "Enter a value from 0 to 1."],
      ["overwrap_max_layers", ENTER_A_WHOLE_NUMBER],
    ]);
    expect(ENTER_A_WHOLE_NUMBER).toBe("Enter a whole number.");
  });

  test("text a number cell can't hold is an error at the cell, after the bed and before the allowables", () => {
    const tubes = [...KIT.tubes, { "OD (mm)": "6,5", "ID (mm)": "1e1" }];
    const kit = { ...withValues({ kerf_m: null, safety_factor: null }), tubes };
    expect([...kitErrors(FORM, kit)]).toEqual([
      ["kerf_m", "Enter a number."],
      [kitErrorKey("tubes", KIT.tubes.length, 0), "Enter a number."],
      [kitErrorKey("tubes", KIT.tubes.length, 1), "Enter a number."],
      ["safety_factor", "Enter a number."],
    ]);
  });

  test("a row of unreadable text is not a blank one", () => {
    expect(isBlankRow({ "OD (mm)": "6,5", "ID (mm)": null })).toBe(false);
    expect(isKitChanged({ ...KIT, tubes: [...KIT.tubes, { "OD (mm)": "6,5", "ID (mm)": null }] }, KIT)).toBe(true);
  });

  test("blank cells, short tables and the lists are left to the server", () => {
    const kit = { ...KIT, sheets: [], tubes: [{ "OD (mm)": null, "ID (mm)": 3 }], rods: "x", dbox: "" };
    expect(kitErrors(FORM, kit).size).toBe(0);
  });
});

describe("isKitChanged", () => {
  test("a copy with the same content is unchanged, whatever its key order", () => {
    const copy = structuredClone(KIT);
    copy.values = Object.fromEntries(Object.entries(copy.values).reverse());
    copy.tubes = copy.tubes.map((row) => Object.fromEntries(Object.entries(row).reverse()));
    expect(isKitChanged(copy, KIT)).toBe(false);
  });

  test.each<[string, KitForm]>([
    ["a number", withValues({ bed_width_m: 500 })],
    ["a blank number", withValues({ bed_width_m: null })],
    ["a cell", { ...KIT, tubes: [{ ...KIT.tubes[0]!, "OD (mm)": 7 }, ...KIT.tubes.slice(1)] }],
    ["a removed row", { ...KIT, sheets: KIT.sheets.slice(1) }],
    ["the order of the rows", { ...KIT, sheets: [...KIT.sheets].reverse() }],
    ["the rods", { ...KIT, rods: "3, 4" }],
    ["the D-box sheets", { ...KIT, dbox: "" }],
  ])("%s is a change, counted once", (_name, kit) => {
    expect(isKitChanged(kit, KIT)).toBe(true);
    expect(changedKitCount(kit, KIT)).toBe(1);
  });

  test("a wholly blank row is no change: the server skips it", () => {
    const blank = { "OD (mm)": null, "ID (mm)": "" };
    expect(isKitChanged({ ...KIT, tubes: [blank, ...KIT.tubes, blank] }, KIT)).toBe(false);
  });

  test("a table counts once however many of its cells changed", () => {
    const tubes = KIT.tubes.map((row) => ({ ...row, "OD (mm)": 99 }));
    expect(changedKitCount({ ...withValues({ kerf_m: 0.2, margin_m: 6 }), tubes }, KIT)).toBe(3);
  });
});

test("help that only repeats the label is not shown twice", () => {
  expect(helpBeyondLabel("Bed width (mm)", "Laser bed width (mm).")).toBe("Laser bed width (mm).");
  expect(helpBeyondLabel("Stringer wood density (kg/m^3)", "Stringer wood density (kg/m^3).")).toBeNull();
  expect(helpBeyondLabel("X", " ")).toBeNull();
});

describe("firstChangedKitId", () => {
  const form = SCHEMA.fabrication.form!;
  const base = form.defaults;
  const firstOf = (kit: Partial<KitForm>) => firstChangedKitId(form, { ...base, ...kit }, base);

  test("finds the first difference in the order shown", () => {
    expect(firstOf({})).toBeNull();
    expect(firstOf({ rods: "3", values: { ...base.values, overwrap_max_layers: 3 } })).toBe("kit-rods");
    expect(firstOf({ rods: "3", values: { ...base.values, bed_width_m: 500 } })).toBe("kit-bed_width_m");
    expect(firstOf({ values: { ...base.values, overwrap_max_layers: 3 } })).toBe("kit-overwrap_max_layers");
  });

  test("a table's first changed or added row, or its Add row button when rows were only removed", () => {
    const edited = base.tubes.map((row, i) => (i === 1 ? { ...row, "OD (mm)": 99 } : row));
    expect(firstOf({ tubes: edited })).toBe("kit-tubes.1.0");
    expect(firstOf({ tubes: [...base.tubes, base.tubes[0]!] })).toBe(`kit-tubes.${base.tubes.length}.0`);
    expect(firstOf({ tubes: base.tubes.slice(0, -1) })).toBe("kit-tubes-add");
  });
});

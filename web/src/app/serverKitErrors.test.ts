import { describe, expect, test } from "vitest";

import type { KitForm } from "../api/types";
import { KIT_SECTION_ERROR, kitErrorKey } from "../sheet/kitModel";
import { SCHEMA } from "../test/fixtures";
import { followKit, splitKitErrors, withServerKitErrors, type ServerKitError } from "./serverKitErrors";

const FORM = SCHEMA.fabrication.form!;
const KIT = FORM.defaults;
const BLANK = { "OD (mm)": null, "ID (mm)": null };
/** What shows for these errors about `sent`, once the kit has gone through each of `edits`. */
function shown(details: string[], sent: KitForm = KIT, ...edits: KitForm[]): [string, string][] {
  const steps = [sent, ...edits];
  const errors = edits.reduce<readonly ServerKitError[]>((kept, kit, i) => followKit(kept, steps[i]!, kit),
    splitKitErrors(details, FORM, sent));
  return [...withServerKitErrors(new Map(), errors)];
}
const withValues = (values: Record<string, number>): KitForm => ({ ...KIT, values: { ...KIT.values, ...values } });
const withTube = (index: number, cells: Record<string, number>, kit: KitForm = KIT): KitForm =>
  ({ ...kit, tubes: kit.tubes.map((row, i) => (i === index ? { ...row, ...cells } : row)) });

const MARGIN = "Laser kit: Margin (mm): 500 leaves no usable bed: twice the margin must be below the bed's "
  + "smaller side, Bed height (mm) 400";
const INVERTED = "Laser kit: Tube row 2: inner diameter must be below outer diameter";

describe("splitKitErrors", () => {
  // The messages are the server's own (tests/test_web_kit_errors.py pins the words they start with).
  test.each<[string, string, string]>([
    ["Laser kit: Bed width (mm): Input should be greater than 0", "bed_width_m", "Input should be greater than 0"],
    ["Laser kit: Most cloth layers a centreline overwrap may have: enter a whole number", "overwrap_max_layers",
      "enter a whole number"],
    [MARGIN, "margin_m", MARGIN.slice("Laser kit: Margin (mm): ".length)],
    ["Laser kit: Tube row 2: ID (mm) must be a number", kitErrorKey("tubes", 1, 1), "must be a number"],
    ["Laser kit: Tube row 2: OD (mm): Input should be greater than 0", kitErrorKey("tubes", 1, 0),
      "Input should be greater than 0"],
    ["Laser kit: Sheet row 1: Name is required", kitErrorKey("sheets", 0, 0), "is required"],
    ["Laser kit: Sheet row 2: Families: 'zz' is not a part family", kitErrorKey("sheets", 1, 3),
      "'zz' is not a part family"],
    [INVERTED, kitErrorKey("tubes", 1), "inner diameter must be below outer diameter"],
    ["Laser kit: Tube: duplicate tube 6 x 4 mm", "tubes", "duplicate tube 6 x 4 mm"],
    ["Laser kit: Tube stock needs at least one entry", "tubes", "Tube stock needs at least one entry"],
    ["Laser kit: Tube stock takes at most 100 rows", "tubes", "Tube stock takes at most 100 rows"],
    ["Laser kit: Rod diameters: use numbers in mm separated by commas", "rods",
      "use numbers in mm separated by commas"],
    ["Laser kit: Rod: rod diameters must be positive", "rods", "rod diameters must be positive"],
    ["Laser kit: D-box sheets: Use at most 500 characters", "dbox", "Use at most 500 characters"],
    ["Laser kit: D-box sheet stock needs at least one entry", "dbox", "D-box sheet stock needs at least one entry"],
    ["Laser kit: D-box sheet row 2: Input should be a valid number", "dbox", "row 2: Input should be a valid number"],
    ["Laser kit: part family 'rib' must be on exactly one sheet, found 2", "sheets",
      "part family 'rib' must be on exactly one sheet, found 2"],
    ["Laser kit: something about the whole kit", KIT_SECTION_ERROR, "something about the whole kit"],
    ["Laser kit: Tube row 99: no such row", "tubes", "row 99: no such row"],
  ])("%s goes to its part", (detail, key, message) => {
    expect(shown([detail])).toEqual([[key, message]]);
  });

  test("every error of the kit shows, two on one part together; other errors are left alone", () => {
    expect(shown(["Endurance (h): too long", "Laser kit: Tube: first", "Laser kit: Tube: second",
      "Laser kit: Tube row 3: OD (mm): bad", "Laser kit: Tube row 3: ID (mm): worse"])).toEqual([
      ["tubes", "first; second"], [kitErrorKey("tubes", 2, 0), "bad"], [kitErrorKey("tubes", 2, 1), "worse"]]);
  });

  test("the server counts rows without the wholly blank ones; the page counts the rows it shows", () => {
    const sent = { ...KIT, tubes: [BLANK, KIT.tubes[0]!, BLANK, KIT.tubes[1]!] };
    expect(shown(["Laser kit: Tube row 2: ID (mm) must be a number"], sent)).toEqual([
      [kitErrorKey("tubes", 3, 1), "must be a number"]]);
  });
});

describe("followKit", () => {
  const keys = (details: string[], ...edits: KitForm[]) => shown(details, KIT, ...edits).map(([key]) => key);

  test("an error goes once its setting, list or table changes, and stays while another does", () => {
    const details = ["Laser kit: Bed width (mm): bad", "Laser kit: Rod: bad rods", "Laser kit: Tube: bad tubes"];
    expect(keys(details, withValues({ bed_width_m: 500 }))).toEqual(["rods", "tubes"]);
    expect(keys(details, { ...KIT, rods: "3" })).toEqual(["bed_width_m", "tubes"]);
    expect(keys(details, { ...KIT, tubes: KIT.tubes.slice(1) })).toEqual(["bed_width_m", "rods"]);
    expect(keys(["Laser kit: something"], withValues({ bed_width_m: 500 }))).toEqual([]);
  });

  test("a rule across settings goes when any setting it names changes", () => {
    expect(keys([MARGIN], withValues({ kerf_m: 1 }))).toEqual(["margin_m"]);
    expect(keys([MARGIN], withValues({ margin_m: 5.5 }))).toEqual([]);
    expect(keys([MARGIN], withValues({ bed_height_m: 1200 }))).toEqual([]);
  });

  test.each([["width (mm)", "a label inside a longer one"], ["Bed", "a label that starts a longer word"]])(
    "a rule names a setting only by its whole label: %s, %s", (label) => {
      const core = FORM.core.map((spec) => (spec.key === "kerf_m" ? { ...spec, label } : spec));
      const errors = splitKitErrors(["Laser kit: Margin (mm): too wide for the Bedding, Bed width (mm) 400"],
        { ...FORM, core }, KIT);
      expect(followKit(errors, KIT, withValues({ kerf_m: 1 }))).toHaveLength(1);
      expect(followKit(errors, KIT, withValues({ bed_width_m: 500 }))).toHaveLength(0);
    });

  test("editing one cell clears only that cell's error, whatever else is wrong in the row or the table", () => {
    const details = ["Laser kit: Tube row 1: OD (mm): a", "Laser kit: Tube row 1: ID (mm): b",
      "Laser kit: Tube row 3: ID (mm): c"];
    const once = withTube(0, { "OD (mm)": 9 });
    expect(keys(details, once)).toEqual([kitErrorKey("tubes", 0, 1), kitErrorKey("tubes", 2, 1)]);
    expect(keys(details, once, withTube(0, { "ID (mm)": 1 }, once))).toEqual([kitErrorKey("tubes", 2, 1)]);
  });

  test("a row's error follows its row, and goes when the row is edited or removed", () => {
    expect(keys([INVERTED], { ...KIT, tubes: KIT.tubes.slice(1) })).toEqual([kitErrorKey("tubes", 0)]);
    expect(keys([INVERTED], withTube(1, { "ID (mm)": 1 }))).toEqual([]);
    expect(keys([INVERTED], { ...KIT, tubes: [KIT.tubes[0]!, ...KIT.tubes.slice(2)] })).toEqual([]);
    // Removed, and another added, before the page looked again: the row now in its place is not the one refused.
    expect(keys([INVERTED], { ...KIT, tubes: [KIT.tubes[0]!, ...KIT.tubes.slice(2), BLANK] })).toEqual([]);
    // Also when it happens to hold the same value (tubes 7 and 8 are 18 x 16 and 20 x 16).
    const withoutSeventh = [...KIT.tubes.slice(0, 6), ...KIT.tubes.slice(7), BLANK];
    expect(keys(["Laser kit: Tube row 7: ID (mm): bad"], { ...KIT, tubes: withoutSeventh })).toEqual([]);
  });
});

test("the page's own errors win", () => {
  const server = splitKitErrors(["Laser kit: Bed width (mm): bad"], FORM, KIT);
  expect([...withServerKitErrors(new Map([["bed_width_m", "Enter a number."]]), server)]).toEqual([
    ["bed_width_m", "Enter a number."]]);
  const local = new Map([["kerf_m", "x"]]);
  expect(withServerKitErrors(local, [])).toBe(local);
});

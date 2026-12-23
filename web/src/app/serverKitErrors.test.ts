import { describe, expect, test } from "vitest";

import type { KitForm } from "../api/types";
import { KIT_SECTION_ERROR, kitRowErrorKey } from "../sheet/kitModel";
import { SCHEMA } from "../test/fixtures";
import { splitKitErrors, withServerKitErrors } from "./serverKitErrors";

const FORM = SCHEMA.fabrication.form!;
const KIT = FORM.defaults;
const BLANK = { "OD (mm)": null, "ID (mm)": null };
const shown = (details: string[], sent: KitForm = KIT, now: KitForm = sent) =>
  [...withServerKitErrors(new Map(), splitKitErrors(details, FORM, sent), now)];

describe("splitKitErrors", () => {
  // The messages are the server's own (tests/test_web_kit_errors.py pins the words they start with).
  test.each<[string, string, string]>([
    ["Laser kit: Bed width (mm): Input should be greater than 0", "bed_width_m", "Input should be greater than 0"],
    ["Laser kit: Most cloth layers a centreline overwrap may have: enter a whole number", "overwrap_max_layers",
      "enter a whole number"],
    ["Laser kit: Tube row 2: ID (mm) must be a number", kitRowErrorKey("tubes", 1), "ID (mm) must be a number"],
    ["Laser kit: Sheet row 1: Name is required", kitRowErrorKey("sheets", 0), "Name is required"],
    ["Laser kit: Tube: duplicate tube 6 x 4 mm", "tubes", "duplicate tube 6 x 4 mm"],
    ["Laser kit: Tube stock needs at least one entry", "tubes", "Tube stock needs at least one entry"],
    ["Laser kit: Rod diameters: use numbers in mm separated by commas", "rods", "use numbers in mm separated by commas"],
    ["Laser kit: Rod: rod diameters must be positive", "rods", "rod diameters must be positive"],
    ["Laser kit: D-box sheets: use numbers in mm separated by commas", "dbox", "use numbers in mm separated by commas"],
    ["Laser kit: D-box sheet stock needs at least one entry", "dbox", "D-box sheet stock needs at least one entry"],
    ["Laser kit: D-box sheet row 2: Input should be a valid number", "dbox", "row 2: Input should be a valid number"],
    ["Laser kit: part family 'rib' must be on exactly one sheet, found 2", "sheets",
      "part family 'rib' must be on exactly one sheet, found 2"],
    ["Laser kit: margin (0.5) leaves no usable bed", KIT_SECTION_ERROR, "margin (0.5) leaves no usable bed"],
    ["Laser kit: Tube row 99: no such row", "tubes", "row 99: no such row"],
  ])("%s goes to its part", (detail, key, message) => {
    expect(shown([detail])).toEqual([[key, message]]);
  });

  test("other errors are left alone, and a part's first error is the one shown", () => {
    expect(shown(["Endurance (h): too long", "Laser kit: Tube: first", "Laser kit: Tube: second"])).toEqual([["tubes", "first"]]);
  });

  test("the server counts rows without the wholly blank ones; the page counts the rows it shows", () => {
    const sent = { ...KIT, tubes: [BLANK, KIT.tubes[0]!, BLANK, KIT.tubes[1]!] };
    expect(shown(["Laser kit: Tube row 2: ID (mm) must be a number"], sent)).toEqual([
      [kitRowErrorKey("tubes", 3), "ID (mm) must be a number"]]);
  });
});

describe("withServerKitErrors", () => {
  const ROW = "Laser kit: Tube row 2: inner diameter must be below outer diameter";

  test("an error goes once its part changes, and stays while another does", () => {
    const wider = { ...KIT, values: { ...KIT.values, bed_width_m: 500 } };
    const details = ["Laser kit: Bed width (mm): bad", "Laser kit: Rod: bad rods", "Laser kit: Tube: bad tubes"];
    expect(shown(details, KIT, wider).map(([key]) => key)).toEqual(["rods", "tubes"]);
    expect(shown(details, KIT, { ...KIT, rods: "3" }).map(([key]) => key)).toEqual(["bed_width_m", "tubes"]);
    expect(shown(details, KIT, { ...KIT, tubes: KIT.tubes.slice(1) }).map(([key]) => key)).toEqual(["bed_width_m", "rods"]);
    expect(shown(["Laser kit: margin leaves no bed"], KIT, wider)).toEqual([]);
  });

  test("a row's error follows its row, and goes when the row is edited or removed", () => {
    expect(shown([ROW], KIT, { ...KIT, tubes: KIT.tubes.slice(1) })).toEqual([
      [kitRowErrorKey("tubes", 0), "inner diameter must be below outer diameter"]]);
    const edited = KIT.tubes.map((row, i) => (i === 1 ? { ...row, "ID (mm)": 1 } : row));
    expect(shown([ROW], KIT, { ...KIT, tubes: edited })).toEqual([]);
    expect(shown([ROW], KIT, { ...KIT, tubes: [KIT.tubes[0]!, ...KIT.tubes.slice(2)] })).toEqual([]);
  });

  test("the page's own errors win", () => {
    const server = splitKitErrors(["Laser kit: Bed width (mm): bad"], FORM, KIT);
    expect([...withServerKitErrors(new Map([["bed_width_m", "Enter a number."]]), server, KIT)]).toEqual([
      ["bed_width_m", "Enter a number."]]);
    const local = new Map([["kerf_m", "x"]]);
    expect(withServerKitErrors(local, [], KIT)).toBe(local);
  });
});

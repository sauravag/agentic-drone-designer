import { expect, test } from "vitest";

import { buildAssumptionGroups } from "../sheet/assumptionModel";
import { buildSheetModel } from "../sheet/sheetModel";
import { META_DOCKER, META_HOST, SCHEMA } from "../test/fixtures";
import {
  defaultDepth, designBlocker, firstInvalidFieldId, PARSE_PENDING_REASON, PREVIEW_PENDING_REASON,
} from "./designRules";

const MODEL = buildSheetModel(SCHEMA);
const GROUPS = buildAssumptionGroups(SCHEMA);
const NONE: ReadonlyMap<string, string> = new Map();

test("the default depth is the most thorough one this machine can run", () => {
  expect(defaultDepth(META_HOST.depths)).toBe("quick");
  expect(defaultDepth(META_DOCKER.depths)).toBe("full");
  expect(defaultDepth(META_HOST.depths.map((d) => ({ ...d, available: false })))).toBeNull();
  expect(defaultDepth([])).toBeNull();
});

test("the blocker counts invalid fields", () => {
  expect(designBlocker(1, "quick")).toBe("Fix 1 field on the sheet first.");
  expect(designBlocker(2, "quick")).toBe("Fix 2 fields on the sheet first.");
  expect(designBlocker(0, null)).toBe("No depth can run on this machine.");
  expect(designBlocker(0, "quick")).toBeNull();
});

test("a parse in flight blocks Design first: its answer may still change the sheet", () => {
  expect(PARSE_PENDING_REASON).toBe("Waiting for the description to be read…");
  expect(designBlocker(0, "quick", "send")).toBe(PARSE_PENDING_REASON);
  expect(designBlocker(2, null, "send")).toBe(PARSE_PENDING_REASON);
  expect(designBlocker(0, "quick", null)).toBeNull();
});

test("a preview in flight blocks Design with its own reason", () => {
  expect(PREVIEW_PENDING_REASON).toBe("Waiting for the description preview…");
  expect(designBlocker(1, "quick", "preview")).toBe(PREVIEW_PENDING_REASON);
});

test("the first invalid field is the sheet's, in the order shown, before any assumption", () => {
  // Arrange: the first and the last shown sheet fields are invalid (inserted last-first), plus an assumption.
  const shown = MODEL.sections.flatMap((section) => section.fields.map((field) => field.key));
  const first = shown[0]!;
  const last = shown[shown.length - 1]!;
  const sheet = new Map([[last, "bad"], [first, "bad"]]);
  const assumptions = new Map([["liion_power_cell_max_c_rate", "bad"]]);

  // Act / Assert
  expect(firstInvalidFieldId(MODEL, sheet, GROUPS, assumptions)).toBe(`field-${first}`);
  expect(firstInvalidFieldId(MODEL, NONE, GROUPS, assumptions)).toBe("assumption-liion_power_cell_max_c_rate");
  expect(firstInvalidFieldId(MODEL, NONE, GROUPS, NONE)).toBeNull();
});

test("assumptions are searched in the order shown", () => {
  const keys = GROUPS.flatMap((group) => group.fields.map((field) => field.key));
  const errors = new Map([[keys[5]!, "bad"], [keys[2]!, "bad"]]);
  expect(firstInvalidFieldId(MODEL, NONE, GROUPS, errors)).toBe(`assumption-${keys[2]!}`);
});

test("a kit setting comes last: after the sheet and the assumptions, in the order shown", () => {
  const kit = new Map([["kerf_m", "bad"], ["tubes.3.1", "bad"], ["safety_factor", "bad"]]);
  const assumptions = new Map([["liion_power_cell_max_c_rate", "bad"]]);
  expect(firstInvalidFieldId(MODEL, NONE, GROUPS, assumptions, kit)).toBe("assumption-liion_power_cell_max_c_rate");
  expect(firstInvalidFieldId(MODEL, NONE, GROUPS, NONE, kit)).toBe("kit-kerf_m");
  expect(firstInvalidFieldId(MODEL, NONE, GROUPS, NONE, new Map([["tubes.3.1", "bad"]]))).toBe("kit-tubes.3.1");
  expect(firstInvalidFieldId(MODEL, NONE, GROUPS, NONE, NONE)).toBeNull();
});

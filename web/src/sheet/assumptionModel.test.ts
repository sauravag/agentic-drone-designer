import { expect, test } from "vitest";

import { SCHEMA } from "../test/fixtures";
import { aboveMessage, atLeastMessage, atMostMessage, belowMessage, betweenMessage } from "./validate";
import { assumptionError, assumptionErrors, buildAssumptionGroups, type AssumptionField } from "./assumptionModel";

const field = (overrides: Partial<AssumptionField>): AssumptionField => ({
  key: "k", label: "K", min: null, max: null, minExclusive: false, maxExclusive: false, ...overrides,
});

test("bounds come from the model's JSON schema", () => {
  const first = buildAssumptionGroups(SCHEMA)[0]!.fields[0]!;
  expect(first).toMatchObject({ key: "liion_energy_cell_max_c_rate", min: 0.5, max: 2 });
  expect(assumptionError(first, 50)).toBe("Enter a value from 0.5 to 2.");
  expect(assumptionError(first, 1.5)).toBeNull();
});

test("an exclusive bound says above, not from", () => {
  const f = field({ min: 0, minExclusive: true });
  expect(assumptionError(f, 0)).toBe("Enter a value above 0.");
  expect(assumptionError(f, 0.1)).toBeNull();
  expect(assumptionError(field({ max: 1, maxExclusive: true }), 1)).toBe("Enter a value below 1.");
});

test("exclusive keywords in the schema set the flags", () => {
  const schema = {
    ...SCHEMA,
    assumptions: { ...SCHEMA.assumptions, json_schema: { properties: {
      ...SCHEMA.assumptions.json_schema.properties,
      liion_power_cell_max_c_rate: { exclusiveMinimum: 0, exclusiveMaximum: 9 },
    } } },
  };
  const f = buildAssumptionGroups(schema)[0]!.fields[1]!;
  expect(f).toMatchObject({ min: 0, max: 9, minExclusive: true, maxExclusive: true });
});

test("a blank value asks for a number, and one-sided bounds read naturally", () => {
  expect(assumptionError(field({}), null)).toBe("Enter a number.");
  expect(assumptionError(field({ min: 2 }), 1)).toBe("Enter a value of 2 or more.");
  expect(assumptionError(field({ max: 2 }), 3)).toBe("Enter a value of 2 or less.");
});

test("errors are collected by key for every invalid value", () => {
  const groups = buildAssumptionGroups(SCHEMA);
  const defaults = Object.fromEntries(SCHEMA.assumptions.groups.flatMap((g) => g.fields.map((f) => [f.key, f.default])));
  const values = { ...defaults, liion_energy_cell_max_c_rate: 50, battery_reserve_fraction: null };
  const errors = assumptionErrors(groups, values);
  expect([...errors.keys()]).toEqual(["liion_energy_cell_max_c_rate", "battery_reserve_fraction"]);
});

test("the bound wording is the sheet's own builders", () => {
  expect(betweenMessage(1, 2)).toBe("Enter a value from 1 to 2.");
  expect(atLeastMessage(2)).toBe("Enter a value of 2 or more.");
  expect(atMostMessage(2)).toBe("Enter a value of 2 or less.");
  expect(aboveMessage(0)).toBe("Enter a value above 0.");
  expect(belowMessage(1)).toBe("Enter a value below 1.");
});

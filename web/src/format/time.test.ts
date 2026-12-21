import { expect, test } from "vitest";

import elapsedCases from "../test/fixtures/elapsed_cases.json";
import { formatElapsed, UNKNOWN_ELAPSED_TEXT } from "./time";

test("formats like the server", () => {
  expect([0, 4.2, 59.9, 75, 754.2].map(formatElapsed)).toEqual(["0:00", "0:04", "0:59", "1:15", "12:34"]);
});

test("formats past an hour the way the server does", () => expect(formatElapsed(4500)).toBe("75:00"));

test("rounds down rather than to the nearest second", () => expect(formatElapsed(59.99)).toBe("0:59"));

test("agrees with the server's format_elapsed on every shared case", () => {
  expect(elapsedCases.cases.length).toBeGreaterThan(10);
  for (const { seconds, text } of elapsedCases.cases) expect(formatElapsed(seconds)).toBe(text);
});

test("a value that is not a number shows a placeholder, never NaN", () => {
  expect(UNKNOWN_ELAPSED_TEXT).toBe("–:––");
  for (const bad of [Number.NaN, Infinity, -Infinity]) expect(formatElapsed(bad)).toBe(UNKNOWN_ELAPSED_TEXT);
});

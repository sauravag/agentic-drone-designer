import { expect, test } from "vitest";

import { formatElapsed } from "./time";

test("formats like the server", () => {
  expect([0, 4.2, 59.9, 75, 754.2].map(formatElapsed)).toEqual(["0:00", "0:04", "0:59", "1:15", "12:34"]);
});

test("formats past an hour the way the server does", () => expect(formatElapsed(4500)).toBe("75:00"));

test("rounds down rather than to the nearest second", () => expect(formatElapsed(59.99)).toBe("0:59"));

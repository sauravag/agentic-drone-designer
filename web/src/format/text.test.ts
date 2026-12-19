import { expect, test } from "vitest";

import { charCount, clipToChars } from "./text";

test("charCount counts code points, so an emoji counts once", () => {
  expect(charCount("")).toBe(0);
  expect(charCount("abc")).toBe(3);
  expect(charCount("a😀b")).toBe(3);
});

test("clipToChars keeps whole code points and leaves short text alone", () => {
  expect(clipToChars("😀😀😀", 2)).toBe("😀😀");
  expect(clipToChars("abc", 5)).toBe("abc");
  expect(clipToChars("abcdef", 4)).toBe("abcd");
});

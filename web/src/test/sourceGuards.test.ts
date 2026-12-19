import { expect, test } from "vitest";

const sources = import.meta.glob("../**/*.{ts,tsx,css}", { query: "?raw", import: "default", eager: true }) as
  Record<string, string>;
const MAX_LINES = 800;

test("no file renders HTML from strings", () => {
  for (const [path, text] of Object.entries(sources)) {
    if (path.endsWith("sourceGuards.test.ts")) continue;
    expect(text, path).not.toMatch(/dangerouslySetInnerHTML|\.innerHTML\s*=|insertAdjacentHTML|outerHTML\s*=/);
  }
});

test("every source file stays under 800 lines", () => {
  for (const [path, text] of Object.entries(sources)) expect(text.split("\n").length, path).toBeLessThan(MAX_LINES);
});

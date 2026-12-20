import { expect, test } from "vitest";

// Everything under src/, plus the build config and the HTML entry outside it.
const sources = import.meta.glob(["../**/*.{ts,tsx,css}", "../../vite.config.ts", "../../index.html"],
  { query: "?raw", import: "default", eager: true }) as Record<string, string>;
const MAX_LINES = 800;
// Ways to turn a string into markup: React's escape hatch, (compound) assignment to inner/outerHTML,
// insertAdjacentHTML and document.write/writeln.
const HTML_FROM_STRING = /dangerouslySetInnerHTML|\.(?:inner|outer)HTML\s*\+?=|insertAdjacentHTML|document\.write(?:ln)?\s*\(/;

test("the guards scan the build config and the HTML entry as well as src/", () => {
  expect(Object.keys(sources)).toEqual(expect.arrayContaining(["../../vite.config.ts", "../../index.html"]));
});

test("no file renders HTML from strings", () => {
  for (const [path, text] of Object.entries(sources)) {
    if (path.endsWith("sourceGuards.test.ts")) continue;
    expect(text, path).not.toMatch(HTML_FROM_STRING);
  }
});

test("every source file stays under 800 lines", () => {
  for (const [path, text] of Object.entries(sources)) expect(text.split("\n").length, path).toBeLessThan(MAX_LINES);
});

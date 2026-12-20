import { expect, test } from "vitest";
import tokens from "./tokens.css?raw";
import base from "./base.css?raw";

const REQUIRED = ["--bg", "--side", "--card", "--card2", "--line", "--line2", "--text", "--muted", "--dim", "--accent",
  "--accent-text", "--blue", "--green", "--red", "--amber", "--focus", "--origin-chat", "--origin-user",
  "--origin-reference", "--brand", "--on-brand",
  ...Array.from({ length: 8 }, (_, i) => `--chart-${i + 1}`)];
const namesIn = (selector: string): string[] => {
  const start = tokens.indexOf(selector);
  const block = tokens.slice(tokens.indexOf("{", start) + 1, tokens.indexOf("}", start));
  return [...block.matchAll(/(--[a-z0-9-]+)\s*:/g)].map((m) => m[1]!).sort();
};

test("light and dark define the same colour tokens, all of the required ones", () => {
  const dark = namesIn(':root[data-theme="dark"]');
  expect(namesIn(':root[data-theme="light"]')).toEqual(dark);
  expect(dark).toEqual(expect.arrayContaining(REQUIRED));
});

test("focus is visible in every theme", () => {
  expect(base).toMatch(/:focus-visible\s*{[^}]*outline:\s*2px solid var\(--focus\)/);
});

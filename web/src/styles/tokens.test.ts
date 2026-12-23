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

/** WCAG relative luminance of a #rrggbb colour. */
function luminance(hex: string): number {
  const channels = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const [r, g, b] = channels.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi! + 0.05) / (lo! + 0.05);
}

const valueIn = (selector: string, name: string): string => {
  const start = tokens.indexOf(selector);
  const block = tokens.slice(tokens.indexOf("{", start) + 1, tokens.indexOf("}", start));
  const match = new RegExp(`${name}:\\s*(#[0-9a-f]{6})`).exec(block);
  if (!match?.[1]) throw new Error(`${name} missing from ${selector}`);
  return match[1];
};

test("the 3D trail and scale bar keep 3:1 against the viewer background in both themes", () => {
  for (const selector of [':root[data-theme="dark"]', ':root[data-theme="light"]']) {
    const background = valueIn(selector, "--viewer-bg");
    for (const token of ["--viewer-trail", "--viewer-scale-bar"]) {
      expect(contrast(valueIn(selector, token), background), `${selector} ${token}`).toBeGreaterThanOrEqual(3);
    }
  }
});

test("small red text keeps 4.5:1 on every surface it sits on, in both themes", () => {
  for (const selector of [':root[data-theme="dark"]', ':root[data-theme="light"]']) {
    for (const surface of ["--side", "--bg", "--card", "--card2"]) {
      expect(contrast(valueIn(selector, "--red"), valueIn(selector, surface)), `${selector} ${surface}`)
        .toBeGreaterThanOrEqual(4.5);
    }
  }
});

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

// An import of "three" or any "three/..." path (e.g. three/examples/jsm/controls/OrbitControls.js) in any form:
// `import … from`, `export … from`, a bare `import "three"` and a dynamic `import("three")`.
const THREE_IMPORT = /(?:\bfrom\s*|\bimport\s*\(?\s*)["']three(?:\/|["'])/;
const VIEWER3D_DIR = "../viewer3d/";

test("the three import pattern catches the package and its examples, not look-alikes", () => {
  expect('import { Vector3 } from "three";').toMatch(THREE_IMPORT);
  expect("import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';").toMatch(THREE_IMPORT);
  expect('import "three";').toMatch(THREE_IMPORT);
  expect('const three = await import("three");').toMatch(THREE_IMPORT);
  expect("import('three/examples/jsm/controls/OrbitControls.js')").toMatch(THREE_IMPORT);
  expect('export { Vector3 } from "three";').toMatch(THREE_IMPORT);
  expect('import x from "three-stdlib";').not.toMatch(THREE_IMPORT);
  expect('import("three-stdlib");').not.toMatch(THREE_IMPORT);
  expect('import x from "./three";').not.toMatch(THREE_IMPORT);
});

test("only viewer3d imports three", () => {
  for (const [path, text] of Object.entries(sources)) {
    if (path.startsWith(VIEWER3D_DIR) || path.endsWith("sourceGuards.test.ts")) continue;
    expect(text, path).not.toMatch(THREE_IMPORT);
  }
});

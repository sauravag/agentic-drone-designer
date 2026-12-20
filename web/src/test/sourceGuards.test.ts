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

// The viewer3d modules the main bundle may load by value: the frame (busy and failure boxes) and the copy. The view
// itself is reached only through LazyAircraftView's dynamic import; types are erased and always allowed.
const MAIN_BUNDLE_VIEWER3D: ReadonlySet<string> = new Set(["ViewerFrame", "viewerCopy"]);
const LAZY_ENTRY = "../results/LazyAircraftView.tsx";
const LAZY_TARGET = "AircraftView";
// `import … from`/`export … from` (not `import type`/`export type`), a bare `import "…"`, and a dynamic `import("…")`.
const STATIC_VIEWER3D = /\b(?:import|export)\s+(?!type\b)[^;"']*?from\s*["'][^"']*viewer3d\/([^"'/]+)["']/g;
const BARE_VIEWER3D = /\bimport\s*["'][^"']*viewer3d\/([^"'/]+)["']/g;
const DYNAMIC_VIEWER3D = /\bimport\s*\(\s*["'][^"']*viewer3d\/([^"'/]+)["']/g;

function moduleName(spec: string): string {
  return spec.replace(/\.(?:tsx?|css)$/, "");
}

/** Every viewer3d module a file loads by value, split into static and dynamic imports. */
function viewer3dValueImports(text: string): { static: string[]; dynamic: string[] } {
  const names = (pattern: RegExp) => Array.from(text.matchAll(pattern), (match) => moduleName(match[1] ?? ""));
  return { static: [...names(STATIC_VIEWER3D), ...names(BARE_VIEWER3D)], dynamic: names(DYNAMIC_VIEWER3D) };
}

/** Files that ship: not tests and not the test helpers under src/test/. */
function isShipped(path: string): boolean {
  return /\.(?:ts|tsx)$/.test(path) && !/\.test\.tsx?$/.test(path) && !path.startsWith("./");
}

test("the viewer3d import pattern sees value imports, not type-only ones", () => {
  expect(viewer3dValueImports('import { SceneStage } from "../viewer3d/SceneStage";').static).toEqual(["SceneStage"]);
  expect(viewer3dValueImports('import {\n  ViewerBusy,\n  ViewerFailure,\n} from "../viewer3d/ViewerFrame";').static)
    .toEqual(["ViewerFrame"]);
  expect(viewer3dValueImports('export { decode } from "../viewer3d/decode";').static).toEqual(["decode"]);
  expect(viewer3dValueImports('import "../viewer3d/Viewer3d.css";').static).toEqual(["Viewer3d"]);
  expect(viewer3dValueImports('const m = await import("../viewer3d/sceneEngine");').dynamic).toEqual(["sceneEngine"]);
  expect(viewer3dValueImports('import type { SceneData } from "../viewer3d/sceneTypes";').static).toEqual([]);
  expect(viewer3dValueImports('export type { SceneData } from "../viewer3d/sceneTypes";').static).toEqual([]);
});

test("outside viewer3d, only the frame and the copy are imported by value; the view only lazily, from one place", () => {
  for (const [path, text] of Object.entries(sources)) {
    if (path.startsWith(VIEWER3D_DIR) || !isShipped(path)) continue;
    const found = viewer3dValueImports(text);
    for (const name of found.static) expect(MAIN_BUNDLE_VIEWER3D.has(name), `${path} imports viewer3d/${name}`).toBe(true);
    const allowed = path === LAZY_ENTRY ? [LAZY_TARGET] : [];
    for (const name of found.dynamic) expect(allowed, `${path} lazily imports viewer3d/${name}`).toContain(name);
  }
});

test("the frame and the copy pull nothing else from viewer3d into the main bundle", () => {
  for (const name of MAIN_BUNDLE_VIEWER3D) {
    const entry = Object.entries(sources).find(([path]) => moduleName(path) === `${VIEWER3D_DIR}${name}`);
    expect(entry, name).toBeDefined();
    const text = entry?.[1] ?? "";
    expect(text).not.toMatch(THREE_IMPORT);
    const local = Array.from(text.matchAll(/\bimport\s+(?!type\b)[^;"']*?from\s*["']\.\/([^"'/]+)["']/g),
      (match) => moduleName(match[1] ?? ""));
    for (const imported of local) expect(MAIN_BUNDLE_VIEWER3D.has(imported), `${name} imports ./${imported}`).toBe(true);
  }
});

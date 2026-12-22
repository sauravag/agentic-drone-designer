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
// `import … from` and `export … from` with their clause, a bare `import "…"`, and a dynamic `import("…")`. The path is
// captured whole after `viewer3d/`, so a nested module (`viewer3d/parts/Part`) is seen as `parts/Part`.
const STATIC_VIEWER3D = /\b(?:import|export)\s+([^;"']*?)\s*from\s*["'][^"']*\bviewer3d\/([^"']+)["']/g;
const BARE_VIEWER3D = /\bimport\s*["'][^"']*\bviewer3d\/([^"']+)["']/g;
const DYNAMIC_VIEWER3D = /\bimport\s*\(\s*["'][^"']*\bviewer3d\/([^"']+)["']/g;

function moduleName(spec: string): string {
  return spec.replace(/\.(?:tsx?|css)$/, "");
}

/** True when an import/export clause brings in types only: `type …`, or braces whose every specifier is `type X`. */
function isTypeOnly(clause: string): boolean {
  if (/^type\b/.test(clause)) return true;
  const braces = /^\{([^}]*)\}$/.exec(clause.trim());
  if (braces === null) return false; // a default import, `* as x`, or a mix: a value import
  const specifiers = (braces[1] ?? "").split(",").map((item) => item.trim()).filter((item) => item !== "");
  return specifiers.length > 0 && specifiers.every((item) => /^type\s/.test(item));
}

/** Every viewer3d module a file loads by value, split into static and dynamic imports. */
function viewer3dValueImports(text: string): { static: string[]; dynamic: string[] } {
  const statics = Array.from(text.matchAll(STATIC_VIEWER3D))
    .filter((match) => !isTypeOnly(match[1] ?? ""))
    .map((match) => moduleName(match[2] ?? ""));
  const bare = Array.from(text.matchAll(BARE_VIEWER3D), (match) => moduleName(match[1] ?? ""));
  const dynamic = Array.from(text.matchAll(DYNAMIC_VIEWER3D), (match) => moduleName(match[1] ?? ""));
  return { static: [...statics, ...bare], dynamic };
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

test("an import whose specifiers are all inline type-only is type-only; one value specifier makes it a value import", () => {
  expect(viewer3dValueImports('import { type SceneData } from "../viewer3d/sceneTypes";').static).toEqual([]);
  expect(viewer3dValueImports('import {\n  type SceneData,\n  type ScenePart,\n} from "../viewer3d/sceneTypes";').static)
    .toEqual([]);
  expect(viewer3dValueImports('import { type SceneData, asSceneData } from "../viewer3d/sceneGuards";').static)
    .toEqual(["sceneGuards"]);
  expect(viewer3dValueImports('import Def, { type SceneData } from "../viewer3d/AircraftView";').static)
    .toEqual(["AircraftView"]);
  expect(viewer3dValueImports('import * as engine from "../viewer3d/sceneEngine";').static).toEqual(["sceneEngine"]);
});

test("nested viewer3d paths are seen, by their path under viewer3d", () => {
  expect(viewer3dValueImports('import { Part } from "../viewer3d/parts/Part";').static).toEqual(["parts/Part"]);
  expect(viewer3dValueImports('import "../viewer3d/parts/parts.css";').static).toEqual(["parts/parts"]);
  expect(viewer3dValueImports('import("../viewer3d/parts/Part")').dynamic).toEqual(["parts/Part"]);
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
    const local = Array.from(text.matchAll(/\bimport\s+([^;"']*?)\s*from\s*["']\.\/([^"']+)["']/g))
      .filter((match) => !isTypeOnly(match[1] ?? ""))
      .map((match) => moduleName(match[2] ?? ""));
    for (const imported of local) expect(MAIN_BUNDLE_VIEWER3D.has(imported), `${name} imports ./${imported}`).toBe(true);
  }
});

test("chatGuards does not import runDetailGuards, which imports it (shared parts live in guardPrimitives)", () => {
  const chat = sources["../api/chatGuards.ts"]!;
  const detail = sources["../api/runDetailGuards.ts"]!;
  expect(chat).not.toMatch(/from\s*["']\.\/runDetailGuards["']/);
  expect(detail).toMatch(/from\s*["']\.\/chatGuards["']/);
  expect(sources["../api/guardPrimitives.ts"]).toBeDefined();
});

// The build check for three.js's own chunk (plan Global Constraints): the build must emit exactly one lazy
// AircraftView-*.js chunk, and no index-*.js chunk may contain WebGLRenderer. Usage: node scripts/checkChunks.mjs [assets dir]
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const DEFAULT_ASSETS = fileURLToPath(new URL("../dist/assets/", import.meta.url));
const VIEWER_CHUNK = /^AircraftView-.*\.js$/;
const INDEX_CHUNK = /^index-.*\.js$/;
const THREE_MARKER = "WebGLRenderer";

function problemsIn(assetsDir) {
  const files = readdirSync(assetsDir);
  const viewerChunks = files.filter((name) => VIEWER_CHUNK.test(name));
  const leaking = files.filter((name) => INDEX_CHUNK.test(name)
    && readFileSync(join(assetsDir, name), "utf8").includes(THREE_MARKER));
  const problems = [];
  if (viewerChunks.length !== 1) {
    problems.push(`expected one AircraftView-*.js chunk, found ${viewerChunks.length}: ${viewerChunks.join(", ")}`);
  }
  for (const name of leaking) problems.push(`${name} contains ${THREE_MARKER}: three.js leaked into the main bundle`);
  return { problems, viewerChunks };
}

const assetsDir = process.argv[2] ?? DEFAULT_ASSETS;
const { problems, viewerChunks } = problemsIn(assetsDir);
if (problems.length > 0) {
  for (const problem of problems) process.stderr.write(`chunk check failed: ${problem}\n`);
  process.exit(1);
}
process.stdout.write(`chunk check ok: ${viewerChunks[0]} is separate; no index chunk holds ${THREE_MARKER}\n`);

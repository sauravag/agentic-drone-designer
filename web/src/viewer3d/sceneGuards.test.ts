import { describe, expect, test } from "vitest";
import { ApiRequestError } from "../api/client";
import { RAW_SCENE, SCENE, rawScene } from "../test/fixtures";
import { decodeBase64 } from "./decode";
import {
  MAX_SCENE_TRIANGLES, PARTS_DROPPED_NOTE, REPLAY_UNREADABLE_NOTE, SCENE_TOO_LARGE_MESSAGE, asSceneData,
} from "./sceneGuards";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Loose = Record<string, any>;

/** Base64 of a typed array's bytes, as the server writes it. */
function b64(view: ArrayBufferView): string {
  const bytes = new Uint8Array(view.buffer, view.byteOffset, view.byteLength);
  return btoa(String.fromCharCode(...bytes));
}

const TRIANGLE = new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]);
const ONE_TRIANGLE = new Uint32Array([0, 1, 2]);

function goodPart(overrides: Loose = {}): Loose {
  return { name: "Spar", group: "structure", mass_text: null, positions_b64: b64(TRIANGLE),
    indices_b64: b64(ONE_TRIANGLE), triangles: 1, ...overrides };
}

/** The fixture with its parts replaced by one good part followed by `extra`. */
function withParts(...extra: unknown[]) {
  const raw = rawScene();
  raw.parts = [goodPart(), ...extra];
  return asSceneData(raw);
}

function caughtBy(raw: unknown): ApiRequestError {
  try {
    asSceneData(raw);
  } catch (error) {
    if (error instanceof ApiRequestError) return error;
    throw error;
  }
  throw new Error("asSceneData did not throw");
}

function expectBadResponse(raw: unknown): void {
  const error = caughtBy(raw);
  expect([error.status, error.code]).toEqual([0, "bad_response"]);
}

describe("asSceneData", () => {
  test("reads the fixture; a bad part drops only itself; a broken replay becomes null", () => {
    expect(SCENE.parts.map((p) => [p.name, p.group, p.mass_text, p.triangles])).toEqual([
      ["Fuselage skin", "skin", null, 1],
      ["<img src=x onerror=alert(1)>", "component", "0.12 kg", 1],
    ]);
    expect(SCENE.cg_m).toEqual([0.3861, -0.0012, -0.0071]);
    expect(SCENE.parts[0]?.positions).toEqual(new Float32Array([0, 0, 0, 1, 0, 0, 0, 0.1, 0]));
    expect(SCENE.parts[0]?.indices).toEqual(new Uint32Array([0, 1, 2]));
    expect(SCENE.replay?.samples).toHaveLength(20);
    expect(SCENE.replay?.samples.at(-1)?.t_s).toBe(1.9);
    expect(SCENE.replay?.has_pose).toBe(true);
    expect(SCENE.replay?.readouts.map((r) => r.key)).toEqual(
      ["t_s", "agl_m", "airspeed_ms", "roll_deg", "pitch_deg", "heading_deg"]);
    expect(SCENE.notes).toEqual([]);

    const raw = rawScene();
    raw.parts[0].group = "wing";
    raw.replay.samples[3].agl_m = "high";
    const read = asSceneData(raw);
    expect(read.parts.map((p) => p.name)).toEqual(["<img src=x onerror=alert(1)>"]);
    expect(read.replay).toBeNull();
    expect(read.notes).toEqual([PARTS_DROPPED_NOTE, REPLAY_UNREADABLE_NOTE]);
  });

  test("a scene without three finite CG numbers is a bad response", () => {
    for (const cg of [[0, 0], [0, 0, 0, 0], [0, 0, null], [0, 0, Infinity], [0, 0, Number.NaN], "0,0,0", null]) {
      const raw = rawScene();
      raw.cg_m = cg;
      expectBadResponse(raw);
    }
  });

  test("a malformed top level is a bad response", () => {
    expectBadResponse(null);
    expectBadResponse([]);
    expectBadResponse("scene");
    const damages: [string, unknown][] = [["format_version", 2], ["format_version", undefined], ["cg_text", 1],
      ["description", null], ["parts", {}]];
    for (const [key, value] of damages) {
      const raw = rawScene();
      raw[key] = value;
      expectBadResponse(raw);
    }
  });

  test.each<[string, unknown]>([
    ["an unknown group", goodPart({ group: "wing" })],
    ["a non-string base64", goodPart({ positions_b64: 12 })],
    ["a non-string name", goodPart({ name: 3 })],
    ["base64 outside the alphabet", goodPart({ positions_b64: "!!!!" })],
    ["a partial float", goodPart({ positions_b64: b64(new Uint8Array(5)) })],
    ["a partial index", goodPart({ indices_b64: b64(new Uint8Array(10)) })],
    ["positions that are not whole vertices", goodPart({ positions_b64: b64(new Float32Array(4)) })],
    ["indices that are not whole triangles", goodPart({ indices_b64: b64(new Uint32Array([0, 1])), triangles: 0 })],
    ["an index past the last vertex", goodPart({ indices_b64: b64(new Uint32Array([0, 1, 3])) })],
    ["a NaN position", goodPart({ positions_b64: b64(new Float32Array([0, 0, 0, 1, Number.NaN, 0, 0, 1, 0])) })],
    ["an infinite position", goodPart({ positions_b64: b64(new Float32Array([0, 0, 0, 1, Infinity, 0, 0, 1, 0])) })],
    ["a triangle count that disagrees with the indices", goodPart({ triangles: 2 })],
    ["a non-number triangle count", goodPart({ triangles: "1" })],
    ["a mass text that is not text", goodPart({ mass_text: 0.12 })],
    ["a part that is not an object", "Spar"],
  ])("a part with %s drops only itself and says so", (_name, bad) => {
    const read = withParts(bad);
    expect(read.parts.map((p) => p.name)).toEqual(["Spar"]);
    expect(read.notes).toContain(PARTS_DROPPED_NOTE);
  });

  test("the guarded part carries its mesh decoded once, as typed arrays", () => {
    const part = withParts().parts[0];
    expect(part?.positions).toBeInstanceOf(Float32Array);
    expect(part?.indices).toBeInstanceOf(Uint32Array);
    expect(Array.from(part?.positions ?? [])).toEqual(Array.from(TRIANGLE));
    expect(Array.from(part?.indices ?? [])).toEqual([0, 1, 2]);
  });

  test("a model over the server's triangle cap is refused before any mesh is decoded", () => {
    // Undecodable meshes: were they decoded, the parts would be dropped instead of the scene refused.
    const raw = rawScene();
    raw.parts = [goodPart({ positions_b64: "!!!!", triangles: MAX_SCENE_TRIANGLES }),
      goodPart({ positions_b64: "!!!!", triangles: 1 })];
    const error = caughtBy(raw);
    expect([error.status, error.code, error.message]).toEqual([0, "too_large", SCENE_TOO_LARGE_MESSAGE]);
  });

  test("a model at the triangle cap is read; non-number counts do not add to the total", () => {
    const raw = rawScene();
    raw.parts = [goodPart(), goodPart({ positions_b64: "!!!!", triangles: MAX_SCENE_TRIANGLES - 1 }),
      goodPart({ triangles: "900000" })];
    const read = asSceneData(raw);
    expect(read.parts.map((p) => p.name)).toEqual(["Spar"]);
    expect(read.notes).toContain(PARTS_DROPPED_NOTE);
  });

  test("an empty part is kept and unknown part keys are dropped", () => {
    const read = withParts(goodPart({ name: "Empty", positions_b64: "", indices_b64: "", triangles: 0, extra: 1 }));
    expect(read.parts.map((p) => p.name)).toEqual(["Spar", "Empty"]);
    expect(Object.keys(read.parts[1] ?? {})).toEqual(
      ["name", "group", "mass_text", "positions", "indices", "triangles"]);
    expect([read.parts[1]?.positions.length, read.parts[1]?.indices.length]).toEqual([0, 0]);
    expect(read.notes).toEqual([]);
  });

  test("unknown top-level, replay, sample and readout keys are dropped", () => {
    const raw = rawScene();
    raw.extra = 1;
    raw.replay.extra = 1;
    raw.replay.samples[0].extra = 1;
    raw.replay.readouts[0].extra = 1;
    const read = asSceneData(raw);
    expect(Object.keys(read)).toEqual(["cg_m", "cg_text", "description", "chips", "parts", "replay", "notes"]);
    expect(Object.keys(read.replay ?? {})).toEqual(["samples", "has_pose", "sitl_passed", "readouts", "notes"]);
    expect(Object.keys(read.replay?.samples[0] ?? {})).not.toContain("extra");
    expect(Object.keys(read.replay?.readouts[0] ?? {})).toEqual(["key", "label", "format", "unit"]);
  });

  test("chips and notes keep only their readable items", () => {
    const raw = rawScene();
    raw.chips = [{ label: "Static margin", value: "12.0%" }, { label: 1, value: "x" }, "chip"];
    raw.notes = ["Kept.", 3];
    const read = asSceneData(raw);
    expect(read.chips).toEqual([{ label: "Static margin", value: "12.0%" }]);
    expect(read.notes).toEqual(["Kept."]);
  });

  test("a missing chips or notes list reads as empty", () => {
    const raw = rawScene();
    delete raw.chips;
    delete raw.notes;
    const read = asSceneData(raw);
    expect([read.chips, read.notes]).toEqual([[], []]);
  });

  test("no replay stays null and the server's notes say why", () => {
    const raw = rawScene();
    raw.replay = null;
    raw.notes = ["A quick check does not fly the simulated flight test, so there is no replay."];
    const read = asSceneData(raw);
    expect(read.replay).toBeNull();
    expect(read.notes).toEqual(raw.notes);
  });

  test.each<[string, (raw: Loose) => void]>([
    ["one sample", (r) => { r.replay.samples = r.replay.samples.slice(0, 1); }],
    ["an infinite sample value", (r) => { r.replay.samples[2].roll_deg = Infinity; }],
    ["a missing sample value", (r) => { delete r.replay.samples[2].pitch_deg; }],
    ["a missing pose value with has_pose", (r) => { delete r.replay.samples[2].heading_deg; }],
    ["a non-finite pose value", (r) => { r.replay.samples[2].north_m = Number.NaN; }],
    ["times out of order", (r) => { r.replay.samples[2].t_s = 5; }],
    ["samples that are not a list", (r) => { r.replay.samples = {}; }],
    ["a sample that is not an object", (r) => { r.replay.samples[1] = 3; }],
    ["a non-boolean has_pose", (r) => { r.replay.has_pose = "yes"; }],
    ["a replay that is not an object", (r) => { r.replay = [r.replay]; }],
  ])("a replay with %s becomes no replay, with a note", (_name, damage) => {
    const raw = rawScene();
    damage(raw);
    const read = asSceneData(raw);
    expect(read.replay).toBeNull();
    expect(read.notes).toEqual([REPLAY_UNREADABLE_NOTE]);
    expect(read.parts).toHaveLength(2);
  });

  test("without pose the pose keys and the heading readout are dropped", () => {
    const raw = rawScene();
    raw.replay.has_pose = false;
    delete raw.replay.samples[4].heading_deg;
    const replay = asSceneData(raw).replay;
    expect(replay?.has_pose).toBe(false);
    expect(Object.keys(replay?.samples[0] ?? {})).toEqual(["t_s", "agl_m", "roll_deg", "pitch_deg", "airspeed_ms"]);
    expect(replay?.readouts.map((r) => r.key)).not.toContain("heading_deg");
  });

  test("a readout naming no sample key, or with non-text parts, is dropped", () => {
    const raw = rawScene();
    raw.replay.readouts = [
      { key: "agl_m", label: "Altitude", format: "%.1f", unit: "m" },
      { key: "toString", label: "Proto", format: "%.1f", unit: "" },
      { key: "battery_v", label: "Battery", format: "%.1f", unit: "V" },
      { key: "roll_deg", label: 3, format: "%.1f", unit: "°" },
      "readout",
    ];
    expect(asSceneData(raw).replay?.readouts.map((r) => r.label)).toEqual(["Altitude"]);
  });

  test("sitl_passed reads as a boolean or null; replay notes keep their text items", () => {
    const raw = rawScene();
    raw.replay.sitl_passed = "yes";
    raw.replay.notes = ["Thinned.", 2];
    const replay = asSceneData(raw).replay;
    expect(replay?.sitl_passed).toBeNull();
    expect(replay?.notes).toEqual(["Thinned."]);
  });

  test("the raw fixture is the server's shape", () => {
    expect(RAW_SCENE.format_version).toBe(1);
    expect(RAW_SCENE.frame).toBe("x_aft_y_right_z_up");
  });
});

describe("decodeBase64", () => {
  test("decodes little-endian float32 and uint32 arrays", () => {
    expect(Array.from(decodeBase64(b64(TRIANGLE), Float32Array))).toEqual(Array.from(TRIANGLE));
    expect(Array.from(decodeBase64(b64(ONE_TRIANGLE), Uint32Array))).toEqual([0, 1, 2]);
  });

  test("a payload with a partial element throws as viewer.js does", () => {
    expect(() => decodeBase64(b64(new Uint8Array(6)), Float32Array)).toThrow("mesh payload has a partial element");
  });
});

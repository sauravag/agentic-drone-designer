/**
 * The guard for GET /api/runs/{id}/scene (src/api/scene_payload.py). `format_version` 1, three finite `cg_m` numbers,
 * a string `cg_text` and `description` and a `parts` list are required, else ApiRequestError(0, "bad_response").
 * Anything else that is hostile drops only itself:
 * - a part that cannot be drawn as given (unknown group, bad base64, a partial element, non-finite positions, an index
 *   past the last vertex, a triangle count that disagrees with its indices) is dropped, and a note says so;
 * - a replay that cannot be played (a non-finite or missing sample value, fewer than two samples, times out of order)
 *   becomes no replay, and a note says so;
 * - a readout that names no sample key is dropped.
 * Unknown keys are dropped everywhere.
 */
import { ApiRequestError, BAD_RESPONSE_MESSAGE } from "../api/client";
import { decodeMesh } from "./decode";
import type {
  PartGroup, ReadoutSpec, ReplayData, ReplaySample, SceneChip, SceneData, ScenePart,
} from "./sceneTypes";

type Json = Record<string, unknown>;

export const SCENE_FORMAT_VERSION = 1;
export const PARTS_DROPPED_NOTE = "Some parts of the model could not be read and are not shown.";
/** The server's wording for an unreadable flight log (REPLAY_UNREADABLE_NOTE in scene_payload.py). */
export const REPLAY_UNREADABLE_NOTE = "The simulated flight's log could not be read, so there is no replay.";

const PART_GROUPS: readonly PartGroup[] = ["skin", "structure", "component"];
const TRACE_KEYS = ["t_s", "agl_m", "roll_deg", "pitch_deg", "airspeed_ms"] as const;
const POSE_KEYS = ["heading_deg", "north_m", "east_m"] as const;
const MIN_REPLAY_SAMPLES = 2;
const CG_LENGTH = 3;
const INDICES_PER_TRIANGLE = 3;

class Malformed extends Error {}

function bad(): never {
  throw new Malformed();
}

function obj(raw: unknown): Json {
  return typeof raw === "object" && raw !== null && !Array.isArray(raw) ? (raw as Json) : bad();
}

function str(raw: unknown): string {
  return typeof raw === "string" ? raw : bad();
}

function num(raw: unknown): number {
  return typeof raw === "number" && Number.isFinite(raw) ? raw : bad();
}

function list(raw: unknown): unknown[] {
  return Array.isArray(raw) ? raw : bad();
}

function stringsOf(raw: unknown): string[] {
  return Array.isArray(raw) ? raw.filter((item): item is string => typeof item === "string") : [];
}

/** The items `read` accepts, and how many it refused. */
function readEach<T>(raw: readonly unknown[], read: (item: unknown) => T): { kept: T[]; dropped: number } {
  const kept: T[] = [];
  for (const item of raw) {
    try {
      kept.push(read(item));
    } catch {
      // A hostile item drops only itself; the caller says so where it matters.
    }
  }
  return { kept, dropped: raw.length - kept.length };
}

function group(raw: unknown): PartGroup {
  return PART_GROUPS.find((g) => g === raw) ?? bad();
}

/** A part that can be drawn exactly as given. Its mesh is decoded here only to check it (the engine decodes again). */
function part(raw: unknown): ScenePart {
  const p = obj(raw);
  const massText = p.mass_text === null ? null : str(p.mass_text);
  const positionsB64 = str(p.positions_b64);
  const indicesB64 = str(p.indices_b64);
  const triangles = num(p.triangles);
  // Throws (caught by readEach) on bad base64, a partial element, a non-finite position or a stray index.
  const { indices } = decodeMesh(positionsB64, indicesB64);
  if (indices.length !== triangles * INDICES_PER_TRIANGLE) bad();
  return { name: str(p.name), group: group(p.group), mass_text: massText, positions_b64: positionsB64,
    indices_b64: indicesB64, triangles };
}

function chip(raw: unknown): SceneChip {
  const c = obj(raw);
  return { label: str(c.label), value: str(c.value) };
}

function sample(raw: unknown, hasPose: boolean): ReplaySample {
  const s = obj(raw);
  const read: ReplaySample = { t_s: num(s.t_s), agl_m: num(s.agl_m), roll_deg: num(s.roll_deg),
    pitch_deg: num(s.pitch_deg), airspeed_ms: num(s.airspeed_ms) };
  if (!hasPose) return read;
  return { ...read, heading_deg: num(s.heading_deg), north_m: num(s.north_m), east_m: num(s.east_m) };
}

function readoutKey(raw: unknown, hasPose: boolean): keyof ReplaySample {
  const keys: readonly (keyof ReplaySample)[] = hasPose ? [...TRACE_KEYS, ...POSE_KEYS] : TRACE_KEYS;
  return keys.find((key) => key === raw) ?? bad();
}

function readout(raw: unknown, hasPose: boolean): ReadoutSpec {
  const r = obj(raw);
  return { key: readoutKey(r.key, hasPose), label: str(r.label), format: str(r.format), unit: str(r.unit) };
}

/** Throws Malformed for a replay that cannot be played as recorded. */
function replay(raw: unknown): ReplayData {
  const r = obj(raw);
  const hasPose = typeof r.has_pose === "boolean" ? r.has_pose : bad();
  const samples = list(r.samples).map((item) => sample(item, hasPose));
  if (samples.length < MIN_REPLAY_SAMPLES) bad();
  // sampleIndex is a binary search: the times must never go back.
  if (samples.some((s, i) => i > 0 && s.t_s < (samples[i - 1]?.t_s ?? s.t_s))) bad();
  const rawReadouts = Array.isArray(r.readouts) ? r.readouts : [];
  return {
    samples,
    has_pose: hasPose,
    sitl_passed: typeof r.sitl_passed === "boolean" ? r.sitl_passed : null,
    readouts: readEach(rawReadouts, (item) => readout(item, hasPose)).kept,
    notes: stringsOf(r.notes),
  };
}

function replayOrNull(raw: unknown): { replay: ReplayData | null; notes: string[] } {
  if (raw === null || raw === undefined) return { replay: null, notes: [] };
  try {
    return { replay: replay(raw), notes: [] };
  } catch {
    return { replay: null, notes: [REPLAY_UNREADABLE_NOTE] };
  }
}

function cg(raw: unknown): [number, number, number] {
  const values = list(raw);
  if (values.length !== CG_LENGTH) bad();
  return [num(values[0]), num(values[1]), num(values[2])];
}

function sceneData(raw: unknown): SceneData {
  const s = obj(raw);
  if (s.format_version !== SCENE_FORMAT_VERSION) bad();
  const cgM = cg(s.cg_m);
  const cgText = str(s.cg_text);
  const description = str(s.description);
  const parts = readEach(list(s.parts), part);
  const read = replayOrNull(s.replay);
  return {
    cg_m: cgM,
    cg_text: cgText,
    description,
    chips: readEach(Array.isArray(s.chips) ? s.chips : [], chip).kept,
    parts: parts.kept,
    replay: read.replay,
    notes: [...stringsOf(s.notes), ...(parts.dropped > 0 ? [PARTS_DROPPED_NOTE] : []), ...read.notes],
  };
}

export function asSceneData(raw: unknown): SceneData {
  try {
    return sceneData(raw);
  } catch (error) {
    if (!(error instanceof Malformed)) throw error;
    throw new ApiRequestError(0, "bad_response", BAD_RESPONSE_MESSAGE);
  }
}

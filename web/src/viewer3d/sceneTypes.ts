/**
 * GET /api/runs/{id}/scene after the guard (src/api/scene_payload.py). Every shown number is server text (N3): the CG
 * line, part masses, chips and the readouts' printf formats and units. The browser only draws the rest.
 */

export type PartGroup = "skin" | "structure" | "component";

/** A drawable part. The server's base64 `positions_b64` / `indices_b64` arrive here decoded and checked. */
export interface ScenePart {
  name: string;
  group: PartGroup;
  mass_text: string | null;
  /** Flat xyz vertex positions in the CAD frame (x aft, y right, z up; metres), decoded once by the guard. */
  positions: Float32Array;
  /** Triangle indices into the positions, decoded once by the guard; every index names a vertex. */
  indices: Uint32Array;
  triangles: number;
}

/** One recorded flight sample. Heading and position are present only when the replay has pose. */
export interface ReplaySample {
  t_s: number;
  agl_m: number;
  roll_deg: number;
  pitch_deg: number;
  airspeed_ms: number;
  heading_deg?: number;
  north_m?: number;
  east_m?: number;
}

/** A readout: the server's label, printf format (e.g. "%.1f") and unit for one sample key. */
export interface ReadoutSpec {
  key: keyof ReplaySample;
  label: string;
  format: string;
  unit: string;
}

export interface ReplayData {
  /** At least two, in time order. */
  samples: ReplaySample[];
  has_pose: boolean;
  sitl_passed: boolean | null;
  readouts: ReadoutSpec[];
  notes: string[];
}

export interface SceneChip {
  label: string;
  value: string;
}

export interface SceneData {
  cg_m: [number, number, number];
  cg_text: string;
  description: string;
  chips: SceneChip[];
  parts: ScenePart[];
  replay: ReplayData | null;
  /** Why there is no replay, or what could not be drawn, in words. */
  notes: string[];
}

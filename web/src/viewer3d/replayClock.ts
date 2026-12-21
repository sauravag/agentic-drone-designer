/**
 * The replay clock. Pose interpolation is drawing (N4, ported from src/viewer/viewer.js's stateAt); the readouts are
 * never interpolated (N3): they show the recorded sample at or before the slider time in the server's formats.
 */
import { MathUtils, type Quaternion, type Vector3 } from "three";
import { formatNumber } from "../format/number";
import { attitudeToScene, nedToScene } from "./frames";
import type { ReplayData, ReplaySample } from "./sceneTypes";

const DEGREE_UNIT = "°";
const FULL_TURN_DEG = 360;
const HALF_TURN_DEG = 180;

/** Each sample's drawn position and attitude in the scene, and the replay's time span. */
export interface PreparedReplay {
  start: number;
  end: number;
  positions: Vector3[];
  quaternions: Quaternion[];
}

export interface Pose {
  /** The recorded sample at or before the time. */
  index: number;
  position: Vector3;
  quaternion: Quaternion;
  heading: number;
}

export interface Readout {
  label: string;
  text: string;
}

/** Index of the last sample with t_s <= t (binary search; samples are in time order). Clamps to 0 before the start. */
export function sampleIndex(samples: readonly ReplaySample[], t: number): number {
  let low = 0;
  let high = samples.length - 1;
  while (low < high) {
    const mid = (low + high + 1) >> 1;
    if ((samples[mid]?.t_s ?? Infinity) <= t) low = mid; else high = mid - 1;
  }
  return low;
}

/** Without pose the aircraft flies over the start point, heading north, as in viewer.html. */
function headingOf(sample: ReplaySample): number {
  return sample.heading_deg ?? 0;
}

function positionOf(sample: ReplaySample, hasPose: boolean): Vector3 {
  return hasPose ? nedToScene(sample.north_m ?? 0, sample.east_m ?? 0, sample.agl_m) : nedToScene(0, 0, sample.agl_m);
}

/** Positions and attitudes for every sample, computed once. The guard ensures at least two samples. */
export function prepareReplay(replay: ReplayData): PreparedReplay {
  const { samples, has_pose: hasPose } = replay;
  return {
    start: samples[0]?.t_s ?? 0,
    end: samples[samples.length - 1]?.t_s ?? 0,
    positions: samples.map((s) => positionOf(s, hasPose)),
    quaternions: samples.map((s) => attitudeToScene(s.roll_deg, s.pitch_deg, hasPose ? headingOf(s) : 0)),
  };
}

/** The drawn pose at time t: position linear, attitude by slerp, heading the short way round. Drawing only (N4). */
export function poseAt(prepared: PreparedReplay, samples: readonly ReplaySample[], t: number): Pose {
  const i = sampleIndex(samples, t);
  const j = Math.min(i + 1, samples.length - 1);
  const a = samples[i];
  const b = samples[j];
  const aPosition = prepared.positions[i];
  const aQuaternion = prepared.quaternions[i];
  if (!a || !b || !aPosition || !aQuaternion) throw new Error("the replay has no samples");
  const span = b.t_s - a.t_s;
  const f = span > 0 ? MathUtils.clamp((t - a.t_s) / span, 0, 1) : 0;
  // The shortest way round: a step in [-180, 180).
  const headingStep = ((headingOf(b) - headingOf(a) + FULL_TURN_DEG + HALF_TURN_DEG) % FULL_TURN_DEG) - HALF_TURN_DEG;
  return {
    index: i,
    position: aPosition.clone().lerp(prepared.positions[j] ?? aPosition, f),
    quaternion: aQuaternion.clone().slerp(prepared.quaternions[j] ?? aQuaternion, f),
    heading: (((headingOf(a) + headingStep * f) % FULL_TURN_DEG) + FULL_TURN_DEG) % FULL_TURN_DEG,
  };
}

function withUnit(number: string, unit: string): string {
  if (unit === "") return number;
  return unit === DEGREE_UNIT ? `${number}${unit}` : `${number} ${unit}`;
}

/** The readouts at time t, from the recorded sample at or before it (N3). A key the sample lacks is left out. */
export function readoutsAt(replay: ReplayData, t: number): Readout[] {
  const sample = replay.samples[sampleIndex(replay.samples, t)];
  if (sample === undefined) return [];
  return replay.readouts.flatMap(({ key, label, format, unit }) => {
    const value = sample[key];
    return value === undefined ? [] : [{ label, text: withUnit(formatNumber(value, format), unit) }];
  });
}

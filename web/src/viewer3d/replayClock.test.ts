import type { Vector3 } from "three";
import { describe, expect, test } from "vitest";
import { SCENE } from "../test/fixtures";
import { nedToScene } from "./frames";
import type { ReplayData, ReplaySample } from "./sceneTypes";
import { poseAt, prepareReplay, readoutsAt, sampleIndex } from "./replayClock";

/** A vector's components with -0 read as 0 (lerp keeps or drops the sign depending on its operands). */
function plain(vector: Vector3): number[] {
  return vector.toArray().map((value) => value + 0);
}

function sample(t_s: number, overrides: Partial<ReplaySample> = {}): ReplaySample {
  return { t_s, agl_m: 10, roll_deg: 0, pitch_deg: 0, airspeed_ms: 15, ...overrides };
}

const REPLAY: ReplayData = {
  samples: [
    sample(0, { agl_m: 10, roll_deg: 5, heading_deg: 350, north_m: 0, east_m: 0 }),
    sample(1, { agl_m: 20, roll_deg: 5, heading_deg: 10, north_m: 10, east_m: 0 }),
    sample(2, { agl_m: 30, roll_deg: 15, heading_deg: 20, north_m: 20, east_m: 0 }),
  ],
  has_pose: true,
  sitl_passed: true,
  readouts: [
    { key: "t_s", label: "Time", format: "%.1f", unit: "s" },
    { key: "agl_m", label: "Altitude", format: "%.1f", unit: "m" },
    { key: "roll_deg", label: "Roll", format: "%.1f", unit: "°" },
    { key: "heading_deg", label: "Heading", format: "%.1f", unit: "°" },
  ],
  notes: [],
};

describe("readoutsAt", () => {
  test("readouts show the recorded sample at or before the time, formatted by the server's formats", () => {
    // samples t 0, 1, 2 with agl 10, 20, 30; t = 1.9 → "Altitude" "20.0 m", not 29.0
    expect(readoutsAt(REPLAY, 1.9)).toContainEqual({ label: "Altitude", text: "20.0 m" });
    expect(readoutsAt(REPLAY, 1.9)).toContainEqual({ label: "Roll", text: "5.0°" });
  });

  test("every readout in the server's order, the time included, from one recorded sample", () => {
    expect(readoutsAt(REPLAY, 2)).toEqual([
      { label: "Time", text: "2.0 s" }, { label: "Altitude", text: "30.0 m" },
      { label: "Roll", text: "15.0°" }, { label: "Heading", text: "20.0°" },
    ]);
  });

  test("a recorded 359.6 heading reads 359.6°, not 360° (L4)", () => {
    const replay = { ...REPLAY, samples: [sample(0, { heading_deg: 359.6 }), sample(1, { heading_deg: 0 })] };
    expect(readoutsAt(replay, 0.5)).toContainEqual({ label: "Heading", text: "359.6°" });
  });

  test("a readout whose key the sample lacks is left out; an empty unit adds no space", () => {
    const replay: ReplayData = {
      ...REPLAY, samples: [sample(0), sample(1)],
      readouts: [{ key: "heading_deg", label: "Heading", format: "%.1f", unit: "°" },
        { key: "airspeed_ms", label: "Airspeed", format: "%.0f", unit: "" }],
    };
    expect(readoutsAt(replay, 0)).toEqual([{ label: "Airspeed", text: "15" }]);
  });
});

describe("sampleIndex", () => {
  test("sampleIndex is a binary search that clamps at both ends", () => {
    const samples = [0, 1, 2, 3, 4].map((t) => sample(t));
    expect(sampleIndex(samples, -5)).toBe(0);
    expect(sampleIndex(samples, 0)).toBe(0);
    expect(sampleIndex(samples, 2.5)).toBe(2);
    expect(sampleIndex(samples, 3)).toBe(3);
    expect(sampleIndex(samples, 99)).toBe(4);
  });

  test("equal times give the last of them", () => {
    expect(sampleIndex([sample(0), sample(1), sample(1), sample(2)], 1)).toBe(2);
  });
});

describe("prepareReplay and poseAt", () => {
  test("prepareReplay spans the fixture's literal times exactly (L12)", () => {
    const replay = SCENE.replay;
    if (replay === null) throw new Error("the fixture has a replay");
    const prepared = prepareReplay(replay);
    expect([prepared.start, prepared.end]).toEqual([0, 1.9]);
    expect(prepared.positions).toHaveLength(20);
    expect(prepared.quaternions).toHaveLength(20);
  });

  test("poses are placed from north, east and altitude", () => {
    const prepared = prepareReplay(REPLAY);
    expect(prepared.positions.map(plain)).toEqual([[0, 10, 0], [0, 20, -10], [0, 30, -20]]);
  });

  test("poseAt interpolates the drawn position and turns the short way round", () => {
    const prepared = prepareReplay(REPLAY);
    const pose = poseAt(prepared, REPLAY.samples, 0.5);
    expect(pose.index).toBe(0);
    expect(plain(pose.position)).toEqual([0, 15, -5]);
    expect(pose.heading).toBeCloseTo(0, 6);
    expect(poseAt(prepared, REPLAY.samples, 0.25).heading).toBeCloseTo(355, 6);
  });

  test("poseAt holds the end pose past the end and the first before the start", () => {
    const prepared = prepareReplay(REPLAY);
    const last = poseAt(prepared, REPLAY.samples, 9);
    expect(last.index).toBe(2);
    expect(plain(last.position)).toEqual([0, 30, -20]);
    expect(last.heading).toBeCloseTo(20, 6);
    expect(plain(poseAt(prepared, REPLAY.samples, -1).position)).toEqual([0, 10, 0]);
  });

  test("without pose the aircraft stays over the start point, heading north", () => {
    const replay: ReplayData = { ...REPLAY, has_pose: false,
      samples: [sample(0, { agl_m: 10 }), sample(2, { agl_m: 30 })] };
    const prepared = prepareReplay(replay);
    expect(prepared.positions[1]?.equals(nedToScene(0, 0, 30))).toBe(true);
    const pose = poseAt(prepared, replay.samples, 1);
    expect(plain(pose.position)).toEqual([0, 20, 0]);
    expect(pose.heading).toBe(0);
  });

  test("two samples at the same time do not divide by zero", () => {
    const replay: ReplayData = { ...REPLAY, samples: [sample(1, { agl_m: 5 }), sample(1, { agl_m: 7 })] };
    const pose = poseAt(prepareReplay(replay), replay.samples, 1);
    expect(pose.index).toBe(1);
    expect(pose.position.y).toBe(7);
  });
});

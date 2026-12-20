/**
 * The replay's time and play state for the scene engine. Pose is drawn through `poseAt` (interpolated: drawing, N4);
 * readouts come from `readoutsAt` (the recorded sample, server formats: N3) and are never computed here.
 */
import { MathUtils } from "three";
import { type Pose, poseAt, prepareReplay, type Readout, readoutsAt } from "./replayClock";
import type { ReplayData } from "./sceneTypes";

export interface ReplayState {
  t: number;
  playing: boolean;
  readouts: Readout[];
}

export interface ReplayDriver {
  readonly range: { start: number; end: number };
  /** Every sample's scene position, for the trail. */
  readonly positions: ReturnType<typeof prepareReplay>["positions"];
  seek(t: number): void;
  play(): void;
  pause(): void;
  setSpeed(speed: number): void;
  /** Advances a playing replay by `dtS` seconds × speed; stops at the end. */
  tick(dtS: number): void;
}

/** Drives the replay: `onPose` draws each new pose, `onState` reports time, play state and readouts. */
export function createReplayDriver(
  replay: ReplayData, onPose: (pose: Pose) => void, onState: (state: ReplayState) => void,
): ReplayDriver {
  const prepared = prepareReplay(replay);
  const range = { start: prepared.start, end: prepared.end };
  let t = prepared.start;
  let playing = false;
  let speed = 1;

  const moveTo = (time: number): void => {
    t = MathUtils.clamp(time, range.start, range.end);
    onPose(poseAt(prepared, replay.samples, t));
  };
  const report = (): void => onState({ t, playing, readouts: readoutsAt(replay, t) });

  return {
    range,
    positions: prepared.positions,
    seek(time) {
      if (!Number.isFinite(time)) throw new RangeError(`replay time must be a finite number, not ${time}`);
      moveTo(time);
      report();
    },
    play() {
      if (t >= range.end) moveTo(range.start);
      playing = true;
      report();
    },
    pause() {
      playing = false;
      report();
    },
    setSpeed(value) {
      if (!Number.isFinite(value) || value <= 0) throw new RangeError(`replay speed must be positive, not ${value}`);
      speed = value;
    },
    tick(dtS) {
      if (!playing) return;
      moveTo(t + dtS * speed);
      if (t >= range.end) playing = false;
      report();
    },
  };
}

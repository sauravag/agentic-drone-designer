/** The 3D view's controls, all native buttons, selects and a range, each with a name. They only drive the engine. */
import { type ChangeEvent, type KeyboardEvent, useState } from "react";
import type { OrbitAction, ViewPreset } from "./orbit";
import { sampleIndex } from "./replayClock";
import { partColors } from "./sceneBuild";
import type { CameraMode, ReplayState, SceneColors, SceneEngine, ViewMode } from "./sceneEngine";
import type { ReplayData, ScenePart } from "./sceneTypes";
import { SITL_FAILED_BADGE } from "./viewerCopy";

type WithEngine = (use: (engine: SceneEngine) => void) => void;

const MODES: readonly { mode: ViewMode; label: string }[] = [
  { mode: "shape", label: "Shape" }, { mode: "xray", label: "X-ray" },
];
const PRESETS: readonly { preset: ViewPreset; label: string }[] = [
  { preset: "three_quarter", label: "Three-quarter" }, { preset: "front", label: "Front" },
  { preset: "side", label: "Side" }, { preset: "top", label: "Top" },
];
const MOVES: readonly { action: OrbitAction; label: string }[] = [
  { action: "left", label: "Rotate left" }, { action: "right", label: "Rotate right" },
  { action: "up", label: "Rotate up" }, { action: "down", label: "Rotate down" },
  { action: "zoomIn", label: "Zoom in" }, { action: "zoomOut", label: "Zoom out" },
  { action: "reset", label: "Reset view" },
];
/** Replay speeds: playback rates of the page, not engineering numbers. */
const SPEEDS: readonly number[] = [0.5, 1, 2, 4];
const DEFAULT_SPEED = "1";
const CAMERAS: readonly { camera: CameraMode; label: string }[] = [
  { camera: "orbit", label: "Orbit" }, { camera: "chase", label: "Chase" },
];
const TIME_KEY = "t_s";
const SAMPLE_STEP_KEYS: ReadonlyMap<string, 1 | -1> = new Map([
  ["ArrowRight", 1], ["ArrowUp", 1], ["ArrowLeft", -1], ["ArrowDown", -1],
] as const);

interface ViewToolbarProps {
  mode: ViewMode;
  onMode: (mode: ViewMode) => void;
  withEngine: WithEngine;
  /** False in the compact view, which shows the camera moves under "More view controls" instead. */
  showMoves?: boolean;
}

/** The camera's step buttons (the stage's keys do the same). */
export function CameraMoves({ withEngine }: { withEngine: WithEngine }) {
  return (
    <div role="group" aria-label="Move the camera" className="viewer-group">
      {MOVES.map((item) => (
        <button key={item.action} type="button" onClick={() => withEngine((engine) => engine.orbit(item.action))}>
          {item.label}
        </button>
      ))}
    </div>
  );
}

export function ViewToolbar({ mode, onMode, withEngine, showMoves = true }: ViewToolbarProps) {
  return (
    <div className="viewer-toolbar">
      <div role="group" aria-label="Display" className="viewer-group">
        {MODES.map((item) => (
          <button key={item.mode} type="button" aria-pressed={mode === item.mode} onClick={() => onMode(item.mode)}>
            {item.label}
          </button>
        ))}
      </div>
      <div role="group" aria-label="View" className="viewer-group">
        {PRESETS.map((item) => (
          <button key={item.preset} type="button" onClick={() => withEngine((engine) => engine.setPreset(item.preset))}>
            {item.label}
          </button>
        ))}
      </div>
      {showMoves && <CameraMoves withEngine={withEngine} />}
    </div>
  );
}

/** The time of the recorded sample one step from `t`: forward to the next, back to the one at or before. */
function adjacentSampleTime(samples: ReplayData["samples"], t: number, step: 1 | -1): number {
  const index = sampleIndex(samples, t);
  const atSample = (samples[index]?.t_s ?? t) === t;
  const target = step > 0 ? index + 1 : atSample ? index - 1 : index;
  return samples[Math.min(Math.max(target, 0), samples.length - 1)]?.t_s ?? t;
}

interface ReplayControlsProps {
  replay: ReplayData;
  range: { start: number; end: number };
  state: ReplayState | null;
  withEngine: WithEngine;
}

export function ReplayControls({ replay, range, state, withEngine }: ReplayControlsProps) {
  const [speed, setSpeed] = useState(DEFAULT_SPEED);
  const [camera, setCamera] = useState<CameraMode>("orbit");
  const t = state?.t ?? range.start;
  const playing = state?.playing ?? false;
  const readouts = state?.readouts ?? [];
  const timeLabel = replay.readouts.find((spec) => spec.key === TIME_KEY)?.label;
  const timeText = readouts.find((readout) => readout.label === timeLabel)?.text;

  const seek = (time: number): void => withEngine((engine) => engine.seek(time));
  const onTimeKey = (event: KeyboardEvent<HTMLInputElement>): void => {
    const step = SAMPLE_STEP_KEYS.get(event.key);
    if (step === undefined) return;
    event.preventDefault();
    seek(adjacentSampleTime(replay.samples, t, step));
  };
  const onSpeed = (event: ChangeEvent<HTMLSelectElement>): void => {
    setSpeed(event.target.value);
    withEngine((engine) => engine.setSpeed(Number(event.target.value)));
  };
  const onCamera = (event: ChangeEvent<HTMLSelectElement>): void => {
    const next = event.target.value === "chase" ? "chase" : "orbit";
    setCamera(next);
    withEngine((engine) => engine.setCameraMode(next));
  };

  return (
    <div role="group" aria-label="Replay" className="viewer-replay">
      <div className="viewer-group">
        <button type="button" aria-pressed={playing}
          onClick={() => withEngine((engine) => (playing ? engine.pause() : engine.play()))}>
          Play
        </button>
        <label className="viewer-field">Speed
          <select value={speed} onChange={onSpeed}>
            {SPEEDS.map((value) => <option key={value} value={String(value)}>{`${value}×`}</option>)}
          </select>
        </label>
        <label className="viewer-field viewer-time">Flight time
          <input type="range" min={range.start} max={range.end} step="any" value={t} aria-valuetext={timeText}
            onChange={(event) => seek(Number(event.target.value))} onKeyDown={onTimeKey} />
        </label>
        <label className="viewer-field">Camera
          <select value={camera} onChange={onCamera}>
            {CAMERAS.map((item) => <option key={item.camera} value={item.camera}>{item.label}</option>)}
          </select>
        </label>
      </div>
      <dl aria-label="Flight readouts" className="viewer-readouts">
        {readouts.map((readout) => (
          <div key={readout.label}><dt>{readout.label}</dt><dd className="mono">{readout.text}</dd></div>
        ))}
      </dl>
      {replay.notes.map((note, index) => <p key={index} className="viewer-note">{note}</p>)}
      {replay.sitl_passed === false && <p className="viewer-badge">{SITL_FAILED_BADGE}</p>}
    </div>
  );
}

interface PartLegendProps {
  parts: readonly ScenePart[];
  colors: SceneColors;
}

/** X-ray's key: every part but the skin, with its colour, name and the server's mass text. Names stay text. */
export function PartLegend({ parts, colors }: PartLegendProps) {
  const shown = partColors(parts, colors).filter(({ part }) => part.group !== "skin");
  return (
    <ul aria-label="Components" className="viewer-legend">
      {shown.map(({ part, color }, index) => (
        <li key={index}>
          <span className="viewer-swatch" style={{ background: color }} aria-hidden="true" />
          <span>{part.name}</span>
          {part.mass_text !== null && <>{" "}<span className="viewer-mass mono">{part.mass_text}</span></>}
        </li>
      ))}
    </ul>
  );
}

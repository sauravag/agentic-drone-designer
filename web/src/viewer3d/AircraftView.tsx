/**
 * The built-in 3D view (user decision Q2): fetches the run's scene, then hands it to the stage, which owns the engine.
 * Every failure is shown in words with a way to the Files tab, where viewer.html and the STEP files are. Reached only
 * through `results/LazyAircraftView`, so three.js stays out of the main chunk.
 */
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { getJson } from "../api/client";
import { asSceneData } from "./sceneGuards";
import type { SceneData } from "./sceneTypes";
import { SceneStage } from "./SceneStage";
import { SceneDescription, sceneLines } from "./SceneText";
import { PartLegend } from "./ViewerControls";
import { readViewerColors } from "./viewerEnvironment";
import { loadFailure, type ViewFailure } from "./viewFailure";
import { ViewerBusy, ViewerFailure, type ViewerSize } from "./ViewerFrame";
import "./Viewer3d.css";

export interface AircraftViewProps {
  sceneUrl: string;
  missionName: string;
  size: ViewerSize;
  onOpenFiles: () => void;
}

type ViewState =
  | { kind: "loading" }
  | { kind: "ready"; data: SceneData }
  /** `data` is kept when the scene loaded but could not be drawn (no WebGL, a lost context): its words still show. */
  | { kind: "failed"; failure: ViewFailure; data?: SceneData };

export default function AircraftView({ sceneUrl, missionName, size, onOpenFiles }: AircraftViewProps) {
  const [state, setState] = useState<ViewState>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    // A local controller per run of the effect (StrictMode-safe): unmounting or a new URL aborts the old load.
    const local = new AbortController();
    setState({ kind: "loading" });
    getJson(sceneUrl, asSceneData, local.signal).then(
      (data) => {
        if (!local.signal.aborted) setState({ kind: "ready", data });
      },
      (error: unknown) => {
        if (!local.signal.aborted) setState({ kind: "failed", failure: loadFailure(error) });
      },
    );
    return () => local.abort();
  }, [sceneUrl, attempt]);

  // The stage only fails once the scene is in hand; keep its data even if a failure is reported twice (StrictMode
  // starts the engine twice in development, so the second report finds the first one's failed state).
  const fail = useCallback((failure: ViewFailure) => setState((previous) => (
    { kind: "failed", failure, data: previous.kind === "loading" ? undefined : previous.data })), []);
  const retry = useCallback(() => setAttempt((count) => count + 1), []);

  if (state.kind === "loading") return <ViewerBusy size={size} />;
  if (state.kind === "failed") {
    const { message, canRetry } = state.failure;
    const failure = <ViewerFailure message={message} onOpenFiles={onOpenFiles} onRetry={canRetry ? retry : undefined} />;
    return state.data === undefined ? failure : <SceneWithoutCanvas data={state.data}>{failure}</SceneWithoutCanvas>;
  }
  return <SceneStage data={state.data} missionName={missionName} size={size} onFailure={fail} />;
}

/** A scene that loaded but cannot be drawn: the failure, then the scene's text alternative and its parts in words. */
function SceneWithoutCanvas({ data, children }: { data: SceneData; children: ReactNode }) {
  return (
    <div className="viewer">
      {children}
      <SceneDescription lines={sceneLines(data)} />
      <PartLegend parts={data.parts} colors={readViewerColors()} />
    </div>
  );
}

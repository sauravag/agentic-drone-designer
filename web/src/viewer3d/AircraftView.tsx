/**
 * The built-in 3D view (user decision Q2): fetches the run's scene, then hands it to the stage, which owns the engine.
 * Every failure is shown in words with a way to the Files tab, where viewer.html and the STEP files are. Reached only
 * through `results/LazyAircraftView`, so three.js stays out of the main chunk.
 */
import { useCallback, useEffect, useState } from "react";
import { getJson } from "../api/client";
import { asSceneData } from "./sceneGuards";
import type { SceneData } from "./sceneTypes";
import { SceneStage } from "./SceneStage";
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
  | { kind: "failed"; failure: ViewFailure };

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

  const fail = useCallback((failure: ViewFailure) => setState({ kind: "failed", failure }), []);
  const retry = useCallback(() => setAttempt((count) => count + 1), []);

  if (state.kind === "loading") return <ViewerBusy size={size} />;
  if (state.kind === "failed") {
    const { message, canRetry } = state.failure;
    return <ViewerFailure message={message} onOpenFiles={onOpenFiles} onRetry={canRetry ? retry : undefined} />;
  }
  return <SceneStage data={state.data} missionName={missionName} size={size} onFailure={fail} />;
}

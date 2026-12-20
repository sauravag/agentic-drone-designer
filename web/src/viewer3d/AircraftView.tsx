/**
 * The built-in 3D view (user decision Q2): fetches the run's scene, then hands it to the stage, which owns the engine.
 * Every failure is shown in words with a way to the Files tab, where viewer.html and the STEP files are. Reached only
 * through `results/LazyAircraftView`, so three.js stays out of the main chunk.
 */
import { useCallback, useEffect, useState } from "react";
import { ApiRequestError, getJson, readableMessage } from "../api/client";
import { asSceneData } from "./sceneGuards";
import type { SceneData } from "./sceneTypes";
import { SceneStage, type ViewFailure } from "./SceneStage";
import { LOADING_3D_TEXT, OPEN_FILES_LABEL, SCENE_FAILED_PREFIX, TRY_AGAIN_LABEL } from "./viewerCopy";
import "./Viewer3d.css";

export type ViewerSize = "compact" | "tall";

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

/** Answers that trying again cannot fix: no model, or one too large to draw. Only the Files tab helps. */
const FILES_ONLY_CODES: ReadonlySet<string> = new Set(["not_found", "too_large"]);

/** A failed scene load in words: the server's own sentence, with Try again only when it might help. */
export function loadFailure(error: unknown): ViewFailure {
  if (error instanceof ApiRequestError && FILES_ONLY_CODES.has(error.code)) {
    return { message: error.message, canRetry: false };
  }
  return { message: `${SCENE_FAILED_PREFIX} ${readableMessage(error)}`, canRetry: true };
}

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

  if (state.kind === "loading") {
    return (
      <div className={`viewer-stage viewer-${size} viewer-busy`} aria-busy="true">
        <p>{LOADING_3D_TEXT}</p>
      </div>
    );
  }
  if (state.kind === "failed") {
    return <ViewerFailure failure={state.failure} onRetry={retry} onOpenFiles={onOpenFiles} />;
  }
  return <SceneStage data={state.data} missionName={missionName} size={size} onFailure={fail} />;
}

interface ViewerFailureProps {
  failure: ViewFailure;
  onRetry: () => void;
  onOpenFiles: () => void;
}

function ViewerFailure({ failure, onRetry, onOpenFiles }: ViewerFailureProps) {
  return (
    <div className="viewer-failure">
      <p role="alert">{failure.message}</p>
      <div className="viewer-group">
        {failure.canRetry && <button type="button" onClick={onRetry}>{TRY_AGAIN_LABEL}</button>}
        <button type="button" onClick={onOpenFiles}>{OPEN_FILES_LABEL}</button>
      </div>
    </div>
  );
}

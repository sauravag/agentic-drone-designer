/**
 * The 3D stage once the scene is loaded: it starts the engine in its box, owns the ResizeObserver, follows the page's
 * theme, and frees everything on unmount. The canvas is described in words underneath, from the server's strings.
 */
import { Fragment, type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { readableMessage } from "../api/client";
import { useDocumentTheme } from "../theme/useDocumentTheme";
import { orbitKeyAction } from "./orbit";
import {
  createSceneEngine, type ReplayState, type SceneColors, type SceneEngine, type ViewMode, WebGLUnavailableError,
} from "./sceneEngine";
import type { SceneData } from "./sceneTypes";
import { PartLegend, ReplayControls, ViewToolbar } from "./ViewerControls";
import { KEY_HELP, NO_WEBGL_TEXT, SCENE_FAILED_PREFIX, viewerLabel } from "./viewerCopy";
import { prefersReducedMotion, readViewerColors } from "./viewerEnvironment";

/** Why the view cannot show, in words; `canRetry` offers Try again. */
export interface ViewFailure {
  message: string;
  canRetry: boolean;
}

interface SceneStageProps {
  data: SceneData;
  missionName: string;
  size: "compact" | "tall";
  /** Stable (a useCallback): the engine starts once per scene. */
  onFailure: (failure: ViewFailure) => void;
}

function engineFailure(error: unknown): ViewFailure {
  if (error instanceof WebGLUnavailableError) return { message: NO_WEBGL_TEXT, canRetry: false };
  return { message: `${SCENE_FAILED_PREFIX} ${readableMessage(error)}`, canRetry: true };
}

/** The text alternative's sentences, in order: description, CG, chips, notes, then the key help. */
function describe(data: SceneData): string[] {
  return [data.description, data.cg_text, ...data.chips.map((chip) => `${chip.label} ${chip.value}`), ...data.notes,
    KEY_HELP];
}

/** Calls `onResize` with the element's content box while it is mounted, where ResizeObserver exists. */
function observeSize(element: Element, onResize: (width: number, height: number) => void): () => void {
  if (typeof ResizeObserver !== "function") return () => undefined;
  const observer = new ResizeObserver(([entry]) => {
    if (entry) onResize(entry.contentRect.width, entry.contentRect.height);
  });
  observer.observe(element);
  return () => observer.disconnect();
}

export function SceneStage({ data, missionName, size, onFailure }: SceneStageProps) {
  const stageRef = useRef<HTMLDivElement>(null);
  const engineRef = useRef<SceneEngine | null>(null);
  const descId = useId();
  const theme = useDocumentTheme();
  const shownTheme = useRef(theme);
  const [colors, setColors] = useState<SceneColors>(readViewerColors);
  const [mode, setMode] = useState<ViewMode>("shape");
  const [replay, setReplay] = useState<ReplayState | null>(null);
  const [range, setRange] = useState<SceneEngine["replayRange"]>(null);

  useEffect(() => {
    const stage = stageRef.current;
    if (stage === null) return undefined;
    let engine: SceneEngine;
    try {
      engine = createSceneEngine(stage, data, {
        colors: readViewerColors(),
        reducedMotion: prefersReducedMotion(),
        onReplay: setReplay,
        onError: (message) => onFailure({ message, canRetry: false }),
      });
    } catch (error) {
      onFailure(engineFailure(error));
      return undefined;
    }
    engineRef.current = engine;
    setRange(engine.replayRange);
    const stopObserving = observeSize(stage, engine.resize);
    return () => {
      stopObserving();
      engineRef.current = null;
      engine.dispose();
    };
  }, [data, onFailure]);

  // The canvas cannot read CSS: repaint it when the page's theme changes (not on mount: it started in these colours).
  useEffect(() => {
    if (shownTheme.current === theme) return;
    shownTheme.current = theme;
    const next = readViewerColors();
    setColors(next);
    engineRef.current?.setColors(next);
  }, [theme]);

  const withEngine = (use: (engine: SceneEngine) => void): void => {
    if (engineRef.current) use(engineRef.current);
  };

  const onStageKey = (event: KeyboardEvent<HTMLDivElement>): void => {
    if (event.ctrlKey || event.metaKey || event.altKey) return; // browser zoom and shortcuts stay the browser's
    const action = orbitKeyAction(event.key);
    if (action === null) return;
    event.preventDefault();
    withEngine((engine) => engine.orbit(action));
  };

  const chooseMode = (next: ViewMode): void => {
    setMode(next);
    withEngine((engine) => engine.setMode(next));
  };

  return (
    <div className="viewer">
      <ViewToolbar mode={mode} onMode={chooseMode} withEngine={withEngine} />
      <div ref={stageRef} role="application" aria-roledescription="3D view" aria-label={viewerLabel(missionName)}
        aria-describedby={descId} tabIndex={0} className={`viewer-stage viewer-${size}`} onKeyDown={onStageKey} />
      <p id={descId} className="viewer-description">
        {describe(data).map((line, index) => (
          <Fragment key={index}>{index > 0 && " "}<span className="viewer-line">{line}</span></Fragment>
        ))}
      </p>
      {data.replay && range && (
        <ReplayControls replay={data.replay} range={range} state={replay} withEngine={withEngine} />
      )}
      {mode === "xray" && <PartLegend parts={data.parts} colors={colors} />}
    </div>
  );
}

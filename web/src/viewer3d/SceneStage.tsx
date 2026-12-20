/**
 * The 3D stage once the scene is loaded: it starts the engine in its box, owns the ResizeObserver, follows the page's
 * theme, and frees everything on unmount. The canvas is described in words underneath, from the server's strings.
 */
import { type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { useDocumentTheme } from "../theme/useDocumentTheme";
import { orbitKeyAction } from "./orbit";
import {
  createSceneEngine, type ReplayState, type SceneColors, type SceneEngine, type ViewMode,
} from "./sceneEngine";
import { SceneDescription, sceneLines } from "./SceneText";
import type { SceneData } from "./sceneTypes";
import { CameraMoves, PartLegend, ReplayControls, ViewToolbar } from "./ViewerControls";
import { KEY_HELP, MORE_VIEW_CONTROLS, viewerLabel } from "./viewerCopy";
import { engineFailure, type ViewFailure } from "./viewFailure";
import type { ViewerSize } from "./ViewerFrame";
import { prefersReducedMotion, readViewerColors } from "./viewerEnvironment";

interface SceneStageProps {
  data: SceneData;
  missionName: string;
  size: ViewerSize;
  /** Stable (a useCallback): the engine starts once per scene. */
  onFailure: (failure: ViewFailure) => void;
}

/** The text alternative's sentences, in order: description, CG, chips, notes, then the key help. */
function describe(data: SceneData): string[] {
  return [...sceneLines(data), KEY_HELP];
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

  const isCompact = size === "compact";
  const replayControls = data.replay && range
    ? <ReplayControls replay={data.replay} range={range} state={replay} withEngine={withEngine} /> : null;

  return (
    <div className="viewer">
      <ViewToolbar mode={mode} onMode={chooseMode} withEngine={withEngine} showMoves={!isCompact} />
      <div ref={stageRef} role="application" aria-roledescription="3D view" aria-label={viewerLabel(missionName)}
        aria-describedby={descId} tabIndex={0} className={`viewer-stage viewer-${size}`} onKeyDown={onStageKey} />
      <SceneDescription id={descId} lines={describe(data)} />
      {/* The Overview's compact view keeps the canvas above the fold: the rest of its controls fold away. */}
      {isCompact ? (
        <details className="viewer-more">
          <summary>{MORE_VIEW_CONTROLS}</summary>
          <CameraMoves withEngine={withEngine} />
          {replayControls}
        </details>
      ) : replayControls}
      {mode === "xray" && <PartLegend parts={data.parts} colors={colors} />}
    </div>
  );
}

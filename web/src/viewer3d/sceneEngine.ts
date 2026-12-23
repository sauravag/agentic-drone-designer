/**
 * The 3D view's scene engine: three.js drawing behind an injectable renderer, so tests run without WebGL (jsdom has
 * none, and `new WebGLRenderer()` throws there). Ported from src/viewer/viewer.js. Every number it shows arrives as
 * server text through `onReplay` (readouts, N3); everything else here is drawing (N4).
 *
 * Nothing auto-rotates and nothing autoplays. `dispose()` stops the loop and frees everything; after it, nothing runs.
 */
import {
  type Camera, Color, DirectionalLight, Group, HemisphereLight, PerspectiveCamera, Scene, Vector3, WebGLRenderer,
} from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { attitudeToScene } from "./frames";
import { applyOrbit, MAX_DISTANCE_RADII, MIN_DISTANCE_RADII, type OrbitAction, type OrbitView, VIEW_PRESETS,
  type ViewPreset } from "./orbit";
import type { Pose } from "./replayClock";
import {
  type Aircraft, buildAircraft, buildCgMarker, buildGround, buildScaleBar, buildTrail, disposeTree, GROUND_CLEARANCE_M,
  paintGround, repaintParts, type SceneColors,
} from "./sceneBuild";
import { chaseView, easeInOut, fittingDistance, lerpView, placeCamera, viewOf } from "./sceneCamera";
import { createReplayDriver, type ReplayDriver, type ReplayState } from "./sceneReplay";
import type { SceneData } from "./sceneTypes";
import { CONTEXT_LOST_TEXT } from "./viewerCopy";

export type { SceneColors } from "./sceneBuild";
export type { ReplayState } from "./sceneReplay";
export type { ViewPreset } from "./orbit";

export const XRAY_SKIN_OPACITY = 0.2;
export const MAX_FRAME_DT_S = 0.1;   // clamp so a background tab does not jump the replay
export const PRESET_EASE_MS = 400;
const CONTEXT_LOST_EVENT = "webglcontextlost";
const MS_PER_S = 1000;
const SCALE_BAR_OFFSET_RADII = 1.2;
const CAMERA_FOV_DEG = 45;
const CAMERA_NEAR_M = 0.02;
const CAMERA_FAR_M = 20000;
const SUN_POSITION: readonly [number, number, number] = [3, 10, 4];
const SKY_COLOR = 0xffffff;
const GROUND_LIGHT_COLOR = 0x666666;
const SKY_INTENSITY = 2.0;
const SUN_INTENSITY = 1.5;

/** What the engine needs of a renderer; `WebGLRenderer` is one, and tests pass a fake. */
export interface RendererLike {
  domElement: HTMLCanvasElement;
  setPixelRatio(ratio: number): void;
  setSize(width: number, height: number, updateStyle?: boolean): void;
  setAnimationLoop(callback: ((time: number) => void) | null): void;
  render(scene: Scene, camera: Camera): void;
  dispose(): void;
  /** Releases the WebGL context at once rather than waiting for garbage collection (WebGLRenderer has it). */
  forceContextLoss?(): void;
}

export type CreateRenderer = () => RendererLike;

const createWebGLRenderer: CreateRenderer = () => new WebGLRenderer({ antialias: true });

/** The renderer could not start: WebGL is off, blocked or unavailable. The original error is its `cause`. */
export class WebGLUnavailableError extends Error {
  constructor(cause: unknown) {
    super("WebGL is unavailable", { cause });
    this.name = "WebGLUnavailableError";
  }
}

export type ViewMode = "shape" | "xray";
export type CameraMode = "orbit" | "chase";

export interface SceneEngineOptions {
  colors: SceneColors;
  reducedMotion: boolean;
  createRenderer?: CreateRenderer;
  /**
   * Reports the replay's time, play state and readouts. It fires on start, on every seek, play and pause, when the
   * replay reaches its end and when the context is lost. While playing it fires only when the recorded sample
   * changes, because the readouts cannot change in between (the pose is still drawn every frame).
   */
  onReplay?: (state: ReplayState) => void;
  /** Called once, in words, when the view stops on its own (the WebGL context was lost). */
  onError?: (message: string) => void;
}

export interface SceneEngine {
  setMode(mode: ViewMode): void;
  setColors(colors: SceneColors): void;
  setPreset(preset: ViewPreset): void;
  orbit(action: OrbitAction): void;
  /** Orbit or chase. Chase follows the replay, so this does nothing for a model without a replay. */
  setCameraMode(mode: CameraMode): void;
  seek(t: number): void;
  play(): void;
  pause(): void;
  setSpeed(speed: number): void;
  resize(width: number, height: number): void;
  dispose(): void;
  readonly replayRange: { start: number; end: number } | null;
}

/** A camera move in progress; it starts on the next frame so its clock is the loop's. */
interface CameraEase {
  from: OrbitView;
  to: OrbitView;
  startMs: number | null;
}

interface Stage {
  scene: Scene;
  camera: PerspectiveCamera;
  aircraft: Aircraft;
  cgMarker: ReturnType<typeof buildCgMarker>;
  ground: Group;
  scaleBar: ReturnType<typeof buildScaleBar>;
  trail: ReturnType<typeof buildTrail> | null;
}

function buildStage(data: SceneData, colors: SceneColors): Stage {
  const scene = new Scene();
  scene.background = new Color(colors.background);
  const sun = new DirectionalLight(SKY_COLOR, SUN_INTENSITY);
  sun.position.set(...SUN_POSITION);
  scene.add(new HemisphereLight(SKY_COLOR, GROUND_LIGHT_COLOR, SKY_INTENSITY), sun);
  const aircraft = buildAircraft(data, colors);
  const cgMarker = buildCgMarker(aircraft.radius, colors);
  aircraft.group.add(cgMarker.marker);
  aircraft.group.quaternion.copy(attitudeToScene(0, 0, 0));
  aircraft.group.position.set(0, aircraft.lowestBodyZ + GROUND_CLEARANCE_M, 0); // resting on the grid
  const ground = buildGround(colors);
  const scaleBar = buildScaleBar(aircraft.radius * SCALE_BAR_OFFSET_RADII, colors);
  scene.add(aircraft.group, ground, scaleBar);
  const camera = new PerspectiveCamera(CAMERA_FOV_DEG, 1, CAMERA_NEAR_M, CAMERA_FAR_M);
  return { scene, camera, aircraft, cgMarker, ground, scaleBar, trail: null };
}

function startRenderer(createRenderer: CreateRenderer): RendererLike {
  try {
    return createRenderer();
  } catch (error) {
    throw new WebGLUnavailableError(error);
  }
}

/** Builds the scene into `container` and starts the render loop. Throws `WebGLUnavailableError` without WebGL. */
export function createSceneEngine(container: HTMLElement, data: SceneData, options: SceneEngineOptions): SceneEngine {
  const renderer = startRenderer(options.createRenderer ?? createWebGLRenderer);
  let stage: Stage | null = null;
  let controls: OrbitControls | null = null;
  try {
    stage = buildStage(data, options.colors);
    controls = new OrbitControls(stage.camera, renderer.domElement);
    return runEngine(container, data, options, renderer, stage, controls);
  } catch (error) {
    // Anything that fails before the engine starts frees what was made: the controls' listeners, the scene's
    // geometries and materials, and the renderer, and leaves the container as it was.
    controls?.dispose();
    if (stage) disposeTree(stage.scene);
    renderer.setAnimationLoop(null);
    renderer.domElement.remove();
    renderer.dispose();
    throw error;
  }
}

function runEngine(
  container: HTMLElement, data: SceneData, options: SceneEngineOptions, renderer: RendererLike, stage: Stage,
  controls: OrbitControls,
): SceneEngine {
  const { scene, camera, aircraft, cgMarker } = stage;
  const { radius, reach } = aircraft;
  const target = aircraft.group.position;
  let active = true;
  let lastFrameMs: number | null = null;
  let cameraMode: CameraMode = "orbit";
  let headingDeg = 0;
  let ease: CameraEase | null = null;
  let isFitted = true; // the distance is the engine's: false once the user zooms or drags, until a reset
  let followView = chaseView(radius);
  const lastTarget = new Vector3();

  controls.enableDamping = !options.reducedMotion; // damping glides on after the pointer lets go
  controls.autoRotate = false;
  controls.minDistance = MIN_DISTANCE_RADII * radius;
  controls.maxDistance = MAX_DISTANCE_RADII * radius;

  const placeAt = (view: OrbitView): void => {
    placeCamera(camera, target, view, headingDeg);
    controls.target.copy(target);
  };

  // Orbit keeps the user's offset and moves with the aircraft; chase re-places the camera behind it every frame.
  const drawPose = (pose: Pose): void => {
    aircraft.group.position.copy(pose.position);
    aircraft.group.quaternion.copy(pose.quaternion);
    headingDeg = pose.heading;
    stage.trail?.geometry.setDrawRange(0, pose.index + 1);
    if (cameraMode === "orbit") {
      camera.position.add(lastTarget.subVectors(target, controls.target));
      controls.target.copy(target);
    }
  };

  const replay: ReplayDriver | null = data.replay
    ? createReplayDriver(data.replay, drawPose, (state) => options.onReplay?.(state))
    : null;
  if (replay) {
    stage.trail = buildTrail(replay.positions, options.colors);
    scene.add(stage.trail);
  }

  const currentView = (): OrbitView => {
    if (ease) return ease.to;
    return cameraMode === "chase" ? followView : viewOf(camera, target, headingDeg);
  };

  /** Moves the camera to `view`: at once with reduced motion, otherwise eased over PRESET_EASE_MS. */
  const moveCamera = (view: OrbitView, snap: boolean): void => {
    if (snap || options.reducedMotion) {
      ease = null;
      if (cameraMode === "chase") followView = view;
      placeAt(view);
      return;
    }
    ease = { from: viewOf(camera, target, headingDeg), to: view, startMs: null };
  };

  const updateCamera = (nowMs: number): void => {
    if (ease) {
      ease.startMs ??= nowMs;
      const f = (nowMs - ease.startMs) / PRESET_EASE_MS;
      placeAt(f >= 1 ? ease.to : lerpView(ease.from, ease.to, easeInOut(f)));
      if (f >= 1) {
        if (cameraMode === "chase") followView = ease.to;
        ease = null;
      }
      return;
    }
    if (cameraMode === "chase") placeAt(followView);
  };

  const frame = (nowMs: number): void => {
    if (!active) return;
    const dtS = lastFrameMs === null ? 0 : Math.min(Math.max(nowMs - lastFrameMs, 0) / MS_PER_S, MAX_FRAME_DT_S);
    lastFrameMs = nowMs;
    replay?.tick(dtS);
    if (!active) return; // onReplay may have disposed the engine
    updateCamera(nowMs);
    controls.update();
    renderer.render(scene, camera);
  };

  const setPictureSize = (width: number, height: number): void => {
    renderer.setSize(width, height);
    camera.aspect = width > 0 && height > 0 ? width / height : 1;
    camera.updateProjectionMatrix();
  };

  const resize = (width: number, height: number): void => {
    setPictureSize(width, height);
    if (!isFitted || cameraMode === "chase") return;
    const distance = fittingDistance(camera, radius, reach);
    if (ease) ease = { ...ease, to: { ...ease.to, distance } };
    else placeAt({ ...currentView(), distance });
  };

  const onUserMove = (): void => { isFitted = false; };
  controls.addEventListener("start", onUserMove); // a drag, the wheel or a pinch

  const applyMode = (mode: ViewMode): void => {
    const xray = mode === "xray";
    for (const { part, mesh } of aircraft.entries) {
      if (part.group !== "skin") {
        mesh.visible = xray;
        continue;
      }
      mesh.material.transparent = xray;
      mesh.material.opacity = xray ? XRAY_SKIN_OPACITY : 1;
      mesh.material.depthWrite = !xray;
      mesh.material.needsUpdate = true;
    }
    cgMarker.marker.visible = xray;
  };

  const stop = (): void => {
    active = false;
    renderer.setAnimationLoop(null);
    renderer.domElement.removeEventListener(CONTEXT_LOST_EVENT, onContextLost);
  };

  // A lost context stays lost: the view stops with words and does not listen for `webglcontextrestored`. Restoring
  // would mean rebuilding every GPU resource; the page offers a reload instead. This is deliberate.
  function onContextLost(): void {
    if (!active) return;
    replay?.pause();
    stop();
    options.onError?.(CONTEXT_LOST_TEXT);
  }

  let disposed = false;
  const dispose = (): void => {
    if (disposed) return;
    disposed = true;
    stop();
    controls.dispose();
    disposeTree(scene);
    renderer.forceContextLoss?.(); // the context-lost listener is already gone, so this reports nothing
    renderer.dispose();
    renderer.domElement.remove();
  };

  // Start: draw the replay's first sample (or rest on the grid), frame the aircraft, then begin the loop.
  applyMode("shape");
  replay?.seek(replay.range.start);
  const homeView = (): OrbitView =>
    ({ ...VIEW_PRESETS.three_quarter, distance: fittingDistance(camera, radius, reach) });
  renderer.setPixelRatio(window.devicePixelRatio || 1);
  container.append(renderer.domElement);
  setPictureSize(container.clientWidth, container.clientHeight);
  placeAt(homeView());
  renderer.domElement.addEventListener(CONTEXT_LOST_EVENT, onContextLost);
  renderer.setAnimationLoop(frame);

  /** Wraps a method so it does nothing once the engine has stopped (context lost or disposed). */
  const whileActive = <A extends unknown[]>(fn: (...args: A) => void) => (...args: A): void => {
    if (active) fn(...args);
  };

  return {
    replayRange: replay ? { ...replay.range } : null,
    setMode: whileActive(applyMode),
    setColors: whileActive((colors: SceneColors) => {
      scene.background = new Color(colors.background);
      paintGround(stage.ground, colors);
      repaintParts(aircraft.entries, colors);
      stage.trail?.material.color.set(colors.trail);
      cgMarker.sphereMaterial.color.set(colors.cg);
      stage.scaleBar.material.color.set(colors.scaleBar);
    }),
    setPreset: whileActive((preset: ViewPreset) => {
      moveCamera({ ...VIEW_PRESETS[preset], distance: currentView().distance }, false);
    }),
    orbit: whileActive((action: OrbitAction) => {
      if (action === "reset") isFitted = true;
      if (action === "zoomIn" || action === "zoomOut") isFitted = false;
      if (action === "reset") moveCamera(homeView(), false);
      else moveCamera(applyOrbit(currentView(), action, radius), true);
    }),
    setCameraMode: whileActive((mode: CameraMode) => {
      if (!replay || mode === cameraMode) return;
      cameraMode = mode;
      controls.enabled = mode === "orbit";
      if (mode === "chase") moveCamera(chaseView(radius), false);
      else ease = null;
    }),
    seek: whileActive((t: number) => replay?.seek(t)),
    play: whileActive(() => replay?.play()),
    pause: whileActive(() => replay?.pause()),
    setSpeed: whileActive((speed: number) => replay?.setSpeed(speed)),
    resize: whileActive(resize),
    dispose,
  };
}

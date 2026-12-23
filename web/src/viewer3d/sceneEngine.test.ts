import {
  BufferGeometry, Color, GridHelper, Line, Material, Mesh, MeshStandardMaterial, Object3D, PerspectiveCamera, Scene,
  Vector3,
} from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { SCENE } from "../test/fixtures";
import { readoutsAt } from "./replayClock";
import { COMPONENT_PALETTE, KIT_STRUCTURE_COLORS } from "./sceneBuild";
import {
  createSceneEngine, MAX_FRAME_DT_S, PRESET_EASE_MS, XRAY_SKIN_OPACITY, WebGLUnavailableError,
  type ReplayState, type SceneColors,
} from "./sceneEngine";
import type { SceneData } from "./sceneTypes";
import { FakeRenderer } from "./testRenderer";
import { CONTEXT_LOST_TEXT } from "./viewerCopy";

const COLORS: SceneColors = {
  background: "#f4f5f7", gridFine: "#9ca3af", gridCoarse: "#d1d5db", skin: "#9fb3c8", structure: "#8a8f96",
  trail: "#f59e0b", cg: "#111111", scaleBar: "#c2410c",
};
const DARK: SceneColors = {
  background: "#14181d", gridFine: "#4b5563", gridCoarse: "#2b323b", skin: "#6b7f94", structure: "#9aa0a8",
  trail: "#fbbf24", cg: "#eeeeee", scaleBar: "#f97316",
};
const SKIN_NAME = "Fuselage skin";
const COMPONENT_NAME = "<img src=x onerror=alert(1)>";
const FRAME_MS = 16;

let host: HTMLDivElement;
let fake: FakeRenderer;

beforeEach(() => {
  host = document.createElement("div");
  document.body.append(host);
  fake = new FakeRenderer();
});

afterEach(() => {
  host.remove();
  vi.restoreAllMocks();
});

function start(data: SceneData = SCENE, extra: Partial<Parameters<typeof createSceneEngine>[2]> = {}) {
  return createSceneEngine(host, data, { colors: COLORS, reducedMotion: false, createRenderer: () => fake, ...extra });
}

/** The loop the engine handed the renderer last (null once stopped). */
function loop(): ((t: number) => void) | null {
  return fake.setAnimationLoop.mock.lastCall?.[0] ?? null;
}

/** Runs the render loop at each of the given times (ms) and returns the last scene and camera drawn. */
function runFrames(...times: number[]): { scene: Scene; camera: PerspectiveCamera } {
  for (const time of times) loop()?.(time);
  const call = fake.render.mock.lastCall;
  if (!call) throw new Error("nothing was rendered");
  return { scene: call[0], camera: call[1] };
}

function byName(scene: Scene, name: string): Object3D {
  const object = scene.getObjectByName(name);
  if (!object) throw new Error(`no object named ${name}`);
  return object;
}

function standardMaterial(object: Object3D): MeshStandardMaterial {
  if (!(object instanceof Mesh) || !(object.material instanceof MeshStandardMaterial)) throw new Error("not a part mesh");
  return object.material;
}

/** The camera's polar angle from straight up, in degrees, about the aircraft. */
function polarDeg(scene: Scene, camera: PerspectiveCamera): number {
  const aircraft = byName(scene, "aircraft");
  const offset = camera.position.clone().sub(aircraft.position);
  return (Math.acos(offset.y / offset.length()) * 180) / Math.PI;
}

test("builds one mesh per part, a CG marker and a trail for the replay", () => {
  const engine = start();
  expect(host.querySelector("canvas")).toBe(fake.domElement);
  expect(engine.replayRange).toEqual({ start: 0, end: 1.9 });
  const { scene } = runFrames(0);
  const meshes: Mesh[] = [];
  byName(scene, "aircraft").traverse((object) => { if (object instanceof Mesh && object.userData.part) meshes.push(object); });
  expect(meshes.map((mesh) => mesh.name)).toEqual([SKIN_NAME, COMPONENT_NAME]);
  expect(meshes[0]?.geometry.getAttribute("position").count).toBe(3);
  expect(byName(scene, "cg-marker").visible).toBe(false);
  expect(byName(scene, "replay-trail")).toBeInstanceOf(Line);
  expect(byName(scene, "ground").children.length).toBeGreaterThan(0);
  expect(byName(scene, "scale-bar")).toBeInstanceOf(Mesh);
  expect(standardMaterial(byName(scene, SKIN_NAME)).color.equals(new Color(COLORS.skin))).toBe(true);
  expect(fake.setPixelRatio).toHaveBeenCalled();
  expect(fake.setSize).toHaveBeenCalled();
});

test("dispose frees every geometry, material, the controls and the renderer, and stops the loop", () => {
  const geometryDispose = vi.spyOn(BufferGeometry.prototype, "dispose");
  const materialDispose = vi.spyOn(Material.prototype, "dispose");
  const controlsDispose = vi.spyOn(OrbitControls.prototype, "dispose");
  const onError = vi.fn();
  const engine = start(SCENE, { onError });
  const oldLoop = loop();
  engine.dispose(); engine.dispose();
  expect(geometryDispose.mock.calls.length).toBeGreaterThanOrEqual(SCENE.parts.length + 1);
  expect(materialDispose.mock.calls.length).toBeGreaterThanOrEqual(SCENE.parts.length + 1);
  expect(controlsDispose).toHaveBeenCalledTimes(1);
  expect(fake.setAnimationLoop).toHaveBeenLastCalledWith(null);
  expect(fake.dispose).toHaveBeenCalledTimes(1);
  expect(host.querySelector("canvas")).toBeNull();
  // Nothing runs afterwards: a stale frame draws nothing, the context-loss listener is gone, the methods are inert.
  fake.render.mockClear();
  oldLoop?.(1000);
  fake.domElement.dispatchEvent(new Event("webglcontextlost"));
  engine.play(); engine.seek(1); engine.setMode("xray"); engine.setColors(DARK); engine.setPreset("top");
  engine.orbit("left"); engine.setCameraMode("chase"); engine.resize(10, 10);
  expect(fake.render).not.toHaveBeenCalled();
  expect(onError).not.toHaveBeenCalled();
  expect(fake.dispose).toHaveBeenCalledTimes(1);
});

test("dispose frees every geometry of every part, the trail and the grids", () => {
  const engine = start();
  const { scene } = runFrames(0);
  const geometries = new Set<BufferGeometry>();
  scene.traverse((object) => { if (object instanceof Mesh || object instanceof Line) geometries.add(object.geometry); });
  const freed = new Set<unknown>();
  vi.spyOn(BufferGeometry.prototype, "dispose").mockImplementation(function (this: BufferGeometry) { freed.add(this); });
  engine.dispose();
  expect([...geometries].every((geometry) => freed.has(geometry))).toBe(true);
});

test("a renderer that cannot start raises WebGLUnavailableError", () => {
  const cause = new Error("no context");
  let caught: unknown;
  try {
    createSceneEngine(host, SCENE, { colors: COLORS, reducedMotion: false, createRenderer: () => { throw cause; } });
  } catch (error) {
    caught = error;
  }
  expect(caught).toBeInstanceOf(WebGLUnavailableError);
  expect((caught as Error).cause).toBe(cause);
  expect(host.childElementCount).toBe(0);
});

test("a scene that fails to build frees the renderer and leaves the container empty", () => {
  const broken = { ...SCENE, cg_m: null } as unknown as SceneData;
  expect(() => start(broken)).toThrow();
  expect(fake.dispose).toHaveBeenCalledTimes(1);
  expect(host.childElementCount).toBe(0);
});

test("X-ray makes the skin translucent and shows the components", () => {
  const engine = start();
  let { scene } = runFrames(0);
  const skin = standardMaterial(byName(scene, SKIN_NAME));
  expect(byName(scene, COMPONENT_NAME).visible).toBe(false);
  expect(skin.opacity).toBe(1);
  engine.setMode("xray");
  ({ scene } = runFrames(FRAME_MS));
  expect(skin.transparent).toBe(true);
  expect(skin.opacity).toBe(XRAY_SKIN_OPACITY);
  expect(skin.depthWrite).toBe(false);
  expect(byName(scene, COMPONENT_NAME).visible).toBe(true);
  expect(byName(scene, "cg-marker").visible).toBe(true);
  engine.setMode("shape");
  expect(skin.transparent).toBe(false);
  expect(skin.opacity).toBe(1);
  expect(byName(scene, COMPONENT_NAME).visible).toBe(false);
  expect(byName(scene, "cg-marker").visible).toBe(false);
});

test("seek reports the recorded readouts; play advances by speed and stops at the end", () => {
  const states: ReplayState[] = [];
  const engine = start(SCENE, { onReplay: (state) => states.push(state) });
  const replay = SCENE.replay;
  if (!replay) throw new Error("the fixture has a replay");
  engine.seek(1.04);
  expect(states.at(-1)).toEqual({ t: 1.04, playing: false, readouts: readoutsAt(replay, 1.04) });
  engine.seek(99);
  expect(states.at(-1)?.t).toBe(1.9);

  engine.seek(0);
  engine.setSpeed(2);
  engine.play();
  expect(states.at(-1)?.playing).toBe(true);
  runFrames(1000, 1050);                         // 50 ms at 2x
  expect(states.at(-1)?.t).toBeCloseTo(0.1, 6);
  runFrames(6050);                               // a 5 s gap (a background tab) counts as MAX_FRAME_DT_S
  expect(states.at(-1)?.t).toBeCloseTo(0.1 + 2 * MAX_FRAME_DT_S, 6);
  for (let time = 6100; time < 9000; time += 50) loop()?.(time);
  expect(states.at(-1)).toMatchObject({ t: 1.9, playing: false });
  const count = states.length;
  runFrames(9100, 9200);
  expect(states.length).toBe(count);

  engine.play();                                 // at the end, play starts again from the beginning
  expect(states.at(-1)).toMatchObject({ t: 0, playing: true });
  engine.pause();
  expect(states.at(-1)).toMatchObject({ t: 0, playing: false });
});

test("the aircraft and trail follow the replay pose", () => {
  const engine = start();
  engine.seek(1.9);
  const { scene } = runFrames(0);
  const aircraft = byName(scene, "aircraft");
  expect(aircraft.position.x).toBeCloseTo(-19, 4);   // east -19 m
  expect(aircraft.position.y).toBeCloseTo(29, 4);    // 29 m above ground
  expect(aircraft.position.z).toBeCloseTo(-19, 4);   // north 19 m
  const trail = byName(scene, "replay-trail") as Line;
  expect(trail.geometry.drawRange.count).toBe(20);
});

test("nothing plays or rotates until asked", () => {
  const update = vi.spyOn(OrbitControls.prototype, "update");
  const states: ReplayState[] = [];
  start(SCENE, { onReplay: (state) => states.push(state) });
  const first = runFrames(0);
  const before = byName(first.scene, "aircraft").position.clone();
  const cameraBefore = first.camera.position.clone();
  for (let i = 1; i <= 100; i++) loop()?.(i * FRAME_MS);
  const { scene, camera } = runFrames(101 * FRAME_MS);
  expect(states.every((state) => !state.playing)).toBe(true);
  expect(byName(scene, "aircraft").position.equals(before)).toBe(true);
  expect(camera.position.distanceTo(cameraBefore)).toBeLessThan(1e-9);
  expect(update.mock.contexts.length).toBeGreaterThan(0);
  expect(update.mock.contexts.every((controls) => (controls as OrbitControls).autoRotate === false)).toBe(true);
});

test("reduced motion snaps presets; otherwise they ease", () => {
  const snapping = start(SCENE, { reducedMotion: true });
  snapping.setPreset("top");
  let frame = runFrames(0);
  expect(polarDeg(frame.scene, frame.camera)).toBeCloseTo(5, 3);
  snapping.dispose();

  fake = new FakeRenderer();
  const easing = start();
  frame = runFrames(0);
  const from = polarDeg(frame.scene, frame.camera);
  expect(from).toBeCloseTo(60, 3);
  easing.setPreset("top");
  frame = runFrames(1000);
  expect(polarDeg(frame.scene, frame.camera)).toBeCloseTo(from, 3);     // the ease starts on the next frame
  frame = runFrames(1000 + PRESET_EASE_MS / 2);
  const middle = polarDeg(frame.scene, frame.camera);
  expect(middle).toBeLessThan(from - 1);
  expect(middle).toBeGreaterThan(6);
  frame = runFrames(1000 + PRESET_EASE_MS);
  expect(polarDeg(frame.scene, frame.camera)).toBeCloseTo(5, 3);
});

test("keyboard orbit steps the camera and reset returns to three-quarter", () => {
  const engine = start(SCENE, { reducedMotion: true });
  let frame = runFrames(0);
  const startPosition = frame.camera.position.clone();
  const distance = (f: typeof frame) => f.camera.position.distanceTo(byName(f.scene, "aircraft").position);
  const startDistance = distance(frame);
  engine.orbit("up");
  frame = runFrames(FRAME_MS);
  expect(polarDeg(frame.scene, frame.camera)).toBeCloseTo(45, 3);
  engine.orbit("zoomIn");
  frame = runFrames(2 * FRAME_MS);
  expect(distance(frame)).toBeCloseTo(startDistance / 1.25, 3);
  engine.orbit("left");
  engine.orbit("reset");
  frame = runFrames(3 * FRAME_MS);
  expect(frame.camera.position.distanceTo(startPosition)).toBeLessThan(1e-6);
});

test("chase sits behind the aircraft along its heading and disables the mouse orbit", () => {
  const enabled: boolean[] = [];
  vi.spyOn(OrbitControls.prototype, "update").mockImplementation(function (this: OrbitControls) {
    enabled.push(this.enabled);
    return false;
  });
  const engine = start(SCENE, { reducedMotion: true });
  engine.seek(0);                                // heading 350°
  engine.setCameraMode("chase");
  const { scene, camera } = runFrames(0);
  const aircraft = byName(scene, "aircraft");
  const behind = camera.position.clone().sub(aircraft.position).setY(0).normalize();
  const forward = new Vector3(Math.sin((350 * Math.PI) / 180), 0, -Math.cos((350 * Math.PI) / 180));
  expect(behind.dot(forward)).toBeCloseTo(-1, 3);
  expect(camera.position.y).toBeGreaterThan(aircraft.position.y);
  expect(enabled.at(-1)).toBe(false);
  engine.setCameraMode("orbit");
  runFrames(FRAME_MS);
  expect(enabled.at(-1)).toBe(true);
});

test("setColors repaints the background and grids", () => {
  const geometryDispose = vi.spyOn(BufferGeometry.prototype, "dispose");
  const engine = start();
  let { scene } = runFrames(0);
  expect((scene.background as Color).equals(new Color(COLORS.background))).toBe(true);
  const oldGrids = byName(scene, "ground").children.slice();
  engine.setColors(DARK);
  ({ scene } = runFrames(FRAME_MS));
  expect((scene.background as Color).equals(new Color(DARK.background))).toBe(true);
  const grids = byName(scene, "ground").children.filter((child): child is GridHelper => child instanceof GridHelper);
  expect(grids.length).toBe(2);
  const fine = new Color(DARK.gridFine);
  const colours = grids.map((grid) => grid.geometry.getAttribute("color").getX(0));
  expect(colours).toContain(Math.fround(fine.r));   // the colour attribute is float32
  expect(oldGrids.every((grid) => grid.parent === null)).toBe(true);
  expect(geometryDispose.mock.calls.length).toBeGreaterThanOrEqual(2);
  expect(standardMaterial(byName(scene, SKIN_NAME)).color.equals(new Color(DARK.skin))).toBe(true);
  const trail = byName(scene, "replay-trail") as Line;
  expect((trail.material as Material & { color: Color }).color.equals(new Color(DARK.trail))).toBe(true);
});

test("a model without a replay has no replay range and ignores play", () => {
  const onReplay = vi.fn();
  const engine = start({ ...SCENE, replay: null }, { onReplay });
  expect(engine.replayRange).toBeNull();
  engine.play(); engine.seek(1); engine.pause(); engine.setCameraMode("chase");
  const { scene } = runFrames(0, 1000);
  expect(onReplay).not.toHaveBeenCalled();
  expect(scene.getObjectByName("replay-trail")).toBeUndefined();
  expect(byName(scene, "aircraft").position.x).toBe(0);
});

test("a lost WebGL context stops the loop and says so in words", () => {
  const onError = vi.fn();
  const states: ReplayState[] = [];
  const engine = start(SCENE, { onError, onReplay: (state) => states.push(state) });
  engine.play();
  const event = new Event("webglcontextlost", { cancelable: true });
  fake.domElement.dispatchEvent(event);
  expect(onError).toHaveBeenCalledWith(CONTEXT_LOST_TEXT);
  expect(fake.setAnimationLoop).toHaveBeenLastCalledWith(null);
  expect(states.at(-1)?.playing).toBe(false);
  engine.play();
  expect(fake.setAnimationLoop).toHaveBeenLastCalledWith(null);
  engine.dispose();
  expect(fake.dispose).toHaveBeenCalledTimes(1);
});

test("a huge part count builds once and each frame stays constant work", () => {
  const part = SCENE.parts[0];
  if (!part) throw new Error("the fixture has parts");
  const parts = Array.from({ length: 2000 }, (_, i) => ({ ...part, name: `part ${i}`, group: "component" as const }));
  const engine = start({ ...SCENE, parts });
  const { scene } = runFrames(0);
  let count = 0;
  scene.traverse(() => { count += 1; });
  expect(count).toBeGreaterThan(2000);
  const traverse = vi.spyOn(Object3D.prototype, "traverse");
  engine.play();
  for (let i = 1; i <= 100; i++) loop()?.(i * FRAME_MS);
  expect(traverse).not.toHaveBeenCalled();
  traverse.mockRestore();
  let after = 0;
  scene.traverse(() => { after += 1; });
  expect(after).toBe(count);
});

test("resize sets the drawing size and the camera aspect", () => {
  const engine = start();
  engine.resize(800, 400);
  expect(fake.setSize).toHaveBeenLastCalledWith(800, 400);
  const { camera } = runFrames(0);
  expect(camera.aspect).toBe(2);
  engine.resize(0, 0);
  expect(camera.aspect).toBe(1);
});

test("speed and time must be finite numbers", () => {
  const engine = start();
  expect(() => engine.setSpeed(0)).toThrow(RangeError);
  expect(() => engine.setSpeed(Number.NaN)).toThrow(RangeError);
  expect(() => engine.seek(Number.NaN)).toThrow(RangeError);
});

test("structure parts take the kit colour by name, else the theme's, and components the palette in order", () => {
  const part = SCENE.parts[0];
  if (!part) throw new Error("the fixture has parts");
  const parts = [
    { ...part, name: "structure (carbon)", group: "structure" as const },
    { ...part, name: "Wing ribs", group: "structure" as const },
    { ...part, name: "Battery", group: "component" as const },
    { ...part, name: "Servo", group: "component" as const },
  ];
  const engine = start({ ...SCENE, parts });
  let { scene } = runFrames(0);
  const colour = (name: string) => `#${standardMaterial(byName(scene, name)).color.getHexString()}`;
  expect(colour("structure (carbon)")).toBe(KIT_STRUCTURE_COLORS["structure (carbon)"]);
  expect(colour("Wing ribs")).toBe(COLORS.structure);
  expect([colour("Battery"), colour("Servo")]).toEqual(COMPONENT_PALETTE.slice(0, 2));
  engine.setColors(DARK);
  ({ scene } = runFrames(FRAME_MS));
  expect(colour("Wing ribs")).toBe(DARK.structure);
  expect(colour("structure (carbon)")).toBe(KIT_STRUCTURE_COLORS["structure (carbon)"]);
});

test("while playing, onReplay reports only when the recorded sample changes", () => {
  const states: ReplayState[] = [];
  const engine = start(SCENE, { onReplay: (state) => states.push(state) });
  engine.seek(0);
  engine.play();
  const afterPlay = states.length;
  runFrames(1000, 1010, 1020, 1030, 1040);       // t = 0.04 s: still the first sample (samples are 0.1 s apart)
  expect(states.length).toBe(afterPlay);
  runFrames(1100);                               // t = 0.1 s: the second sample
  expect(states.length).toBe(afterPlay + 1);
  expect(states.at(-1)).toMatchObject({ t: 0.1, playing: true });
});

test("dispose from inside onReplay stops the frame at once", () => {
  const update = vi.spyOn(OrbitControls.prototype, "update");
  let disposeOnReport = false;
  const engine: ReturnType<typeof start> = start(SCENE, {
    onReplay: () => { if (disposeOnReport) engine.dispose(); },
  });
  engine.play();
  runFrames(1000);
  disposeOnReport = true;
  fake.render.mockClear();
  update.mockClear();
  loop()?.(1100);                                // crosses a sample, reports, and the listener disposes
  expect(fake.dispose).toHaveBeenCalledTimes(1);
  expect(fake.render).not.toHaveBeenCalled();
  expect(update).not.toHaveBeenCalled();
});

test("a replay that fails to prepare frees the renderer and the controls and leaves the container empty", () => {
  const controlsDispose = vi.spyOn(OrbitControls.prototype, "dispose");
  const replay = SCENE.replay;
  if (!replay) throw new Error("the fixture has a replay");
  const broken = { ...SCENE, replay: { ...replay, samples: null } } as unknown as SceneData;
  expect(() => start(broken)).toThrow();
  expect(controlsDispose).toHaveBeenCalledTimes(1);
  expect(fake.dispose).toHaveBeenCalledTimes(1);
  expect(host.childElementCount).toBe(0);
});

test("dispose releases the WebGL context before freeing the renderer, without reporting a loss", () => {
  const onError = vi.fn();
  const engine = start(SCENE, { onError });
  engine.dispose();
  expect(fake.forceContextLoss).toHaveBeenCalledTimes(1);
  const [lossOrder] = fake.forceContextLoss.mock.invocationCallOrder;
  const [disposeOrder] = fake.dispose.mock.invocationCallOrder;
  expect(lossOrder).toBeLessThan(disposeOrder ?? 0);
  expect(onError).not.toHaveBeenCalled();
});

test("the scale bar takes the theme's colour and follows setColors", () => {
  const engine = start();
  let { scene } = runFrames(0);
  const colour = () => {
    const bar = byName(scene, "scale-bar") as Mesh<BufferGeometry, Material & { color: Color }>;
    return `#${bar.material.color.getHexString()}`;
  };
  expect(colour()).toBe(COLORS.scaleBar);
  engine.setColors(DARK);
  ({ scene } = runFrames(FRAME_MS));
  expect(colour()).toBe(DARK.scaleBar);
});

test("the mouse orbit glides only without reduced motion", () => {
  const update = vi.spyOn(OrbitControls.prototype, "update");
  start(SCENE, { reducedMotion: true });
  runFrames(0);
  expect((update.mock.contexts.at(-1) as OrbitControls).enableDamping).toBe(false);
  fake = new FakeRenderer();
  start(SCENE, { reducedMotion: false });
  runFrames(0);
  expect((update.mock.contexts.at(-1) as OrbitControls).enableDamping).toBe(true);
});

// ---- the aircraft fits the panel ---
type Points = [number, number, number][];
/** A model of one skin with these corners (CAD frame: x aft, y right, z up). */
function shaped(points: Points, cg: [number, number, number]): SceneData {
  const part = { ...SCENE.parts[0]!, positions: new Float32Array(points.flat()),
    indices: new Uint32Array(points.map((_, i) => i)) };
  return { ...SCENE, parts: [part], cg_m: cg, replay: null };
}
const WIDE = shaped([[0.3, -2, 0], [0.3, 2, 0], [1.2, 0, 0.2]], [0.35, 0, 0]);
const NARROW = shaped([[0, 0, 0], [3, -0.2, 0], [3, 0.2, 0.3]], [0.8, 0, 0]);

/** The farthest any corner of the aircraft is from the middle of the picture: over 1 is out of sight. */
function farthestOnScreen({ scene, camera }: ReturnType<typeof runFrames>): number {
  scene.updateMatrixWorld(true);
  camera.updateMatrixWorld(true);
  const mesh = byName(scene, SKIN_NAME) as Mesh;
  const corners = mesh.geometry.getAttribute("position");
  return Math.max(...Array.from({ length: corners.count }, (_, i) => {
    const seen = new Vector3().fromBufferAttribute(corners, i).applyMatrix4(mesh.matrixWorld).project(camera);
    return Math.max(Math.abs(seen.x), Math.abs(seen.y));
  }));
}

describe.each([["wide", WIDE], ["narrow", NARROW]])("a %s aircraft is whole", (_name, data) => {
  // The Overview beside the chat at 1280 px, a very narrow panel, a wide one, and the 3D tab.
  test.each([[276, 418], [160, 418], [596, 418], [1200, 640]])("in a panel of %i x %i, from every side", (w, h) => {
    const engine = start(data, { reducedMotion: true });
    engine.resize(w, h);
    expect(farthestOnScreen(runFrames(0))).toBeLessThan(1);
    for (const preset of ["front", "side", "top", "three_quarter"] as const) {
      engine.setPreset(preset);
      expect(farthestOnScreen(runFrames(0)), preset).toBeLessThan(1);
    }
  });
});

test("the view fits the panel it opens in, and again when the panel gets narrower", () => {
  Object.defineProperties(host, { clientWidth: { value: 276 }, clientHeight: { value: 418 } });
  const engine = start(WIDE);
  expect(farthestOnScreen(runFrames(0))).toBeLessThan(1);
  engine.resize(160, 418);
  expect(farthestOnScreen(runFrames(FRAME_MS))).toBeLessThan(1);
});

test("a distance the user chose stays when the panel changes, until the view is reset", () => {
  const engine = start(WIDE, { reducedMotion: true });
  engine.resize(276, 418);
  engine.orbit("zoomIn");
  const zoomed = runFrames(0).camera.position.clone();
  engine.resize(160, 418);
  expect(runFrames(FRAME_MS).camera.position.distanceTo(zoomed)).toBeLessThan(1e-9);
  engine.orbit("reset");
  expect(farthestOnScreen(runFrames(2 * FRAME_MS))).toBeLessThan(1);
});

test("dragging or the wheel is the user's own view too", () => {
  const engine = start(WIDE, { reducedMotion: true });
  engine.resize(596, 418);
  fake.domElement.dispatchEvent(new WheelEvent("wheel", { deltaY: 100 }));
  const own = runFrames(0).camera.position.clone();
  engine.resize(160, 418);
  expect(runFrames(FRAME_MS).camera.position.distanceTo(own)).toBeLessThan(0.5);
});

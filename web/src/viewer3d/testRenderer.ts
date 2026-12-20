/** Test support: a renderer that draws nothing, because jsdom has no WebGL. Used by the engine and view tests. */
import type { PerspectiveCamera, Scene } from "three";
import { vi } from "vitest";
import type { RendererLike } from "./sceneEngine";

/** Its canvas is real, so the engine can append it and listen on it (e.g. for `webglcontextlost`). */
export class FakeRenderer implements RendererLike {
  domElement = document.createElement("canvas");
  setPixelRatio = vi.fn();
  setSize = vi.fn();
  setAnimationLoop = vi.fn<(cb: ((t: number) => void) | null) => void>();
  render = vi.fn<(scene: Scene, camera: PerspectiveCamera) => void>();
  dispose = vi.fn();
  forceContextLoss = vi.fn();
}

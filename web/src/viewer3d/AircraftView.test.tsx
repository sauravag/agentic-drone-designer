import { StrictMode } from "react";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { NETWORK_ERROR_MESSAGE } from "../api/client";
import tokensCss from "../styles/tokens.css?raw";
import { fakeFetch, type FakeRoute } from "../test/fakeFetch";
import sceneJson from "../test/fixtures/scene.json";
import AircraftView from "./AircraftView";
import type { SceneColors, SceneEngine, SceneEngineOptions } from "./sceneEngine";
import { MAX_SCENE_TRIANGLES } from "./sceneGuards";
import type { FakeRenderer } from "./testRenderer";
import {
  CONTEXT_LOST_TEXT, KEY_HELP, LOADING_3D_TEXT, MORE_VIEW_CONTROLS, NO_WEBGL_TEXT, OPEN_FILES_LABEL, SCENE_FAILED_PREFIX, SITL_FAILED_BADGE,
} from "./viewerCopy";

/**
 * The real engine runs behind a fake renderer (jsdom has no WebGL). The mock wraps `createSceneEngine` so each test can
 * see the options it got and spy on the engine it made; `rendererFails` makes the renderer refuse to start.
 */
const harness = vi.hoisted(() => ({
  engine: null as SceneEngine | null,
  options: null as SceneEngineOptions | null,
  renderer: null as FakeRenderer | null,
  rendererFails: false,
}));

vi.mock("./sceneEngine", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./sceneEngine")>();
  const { FakeRenderer: Fake } = await import("./testRenderer");
  const METHODS = ["setMode", "setColors", "setPreset", "orbit", "setCameraMode", "seek", "play", "pause", "setSpeed",
    "resize", "dispose"] as const;
  return {
    ...actual,
    createSceneEngine: vi.fn((container: HTMLElement, data: Parameters<typeof actual.createSceneEngine>[1],
      options: SceneEngineOptions) => {
      harness.options = options;
      const createRenderer = () => {
        if (harness.rendererFails) throw new Error("no WebGL context");
        harness.renderer = new Fake();
        return harness.renderer;
      };
      const engine = actual.createSceneEngine(container, data, { ...options, createRenderer });
      for (const method of METHODS) vi.spyOn(engine, method);
      harness.engine = engine;
      return engine;
    }),
  };
});

const SCENE_PATH = "/api/runs/r/scene";
const SCENE_ROUTE = `GET ${SCENE_PATH}`;
const HOSTILE = "<img src=x onerror=alert(1)>";
const DARK_COLORS: SceneColors = {
  background: "#14181d", gridFine: "#4b5563", gridCoarse: "#2b323b", skin: "#6b7f94", structure: "#9aa0a8",
  trail: "#fbbf24", cg: "#eeeeee", scaleBar: "#f97316",
};

type SceneJson = typeof sceneJson;

function engine(): SceneEngine {
  if (!harness.engine) throw new Error("no engine was made");
  return harness.engine;
}

function routeScene(route: FakeRoute = { status: 200, json: sceneJson }) {
  return fakeFetch({ [SCENE_ROUTE]: route });
}

function view(onOpenFiles = vi.fn(), size: "compact" | "tall" = "tall") {
  return render(<AircraftView sceneUrl={SCENE_PATH} missionName="M" size={size} onOpenFiles={onOpenFiles} />);
}

function withScene(change: (scene: SceneJson) => unknown): FakeRoute {
  return { status: 200, json: change(structuredClone(sceneJson)) };
}

/** The page's tokens, as main.tsx loads them (Vitest blanks CSS imports, so inject the raw text: ruling L7). */
function injectTokens(): void {
  const style = document.createElement("style");
  style.dataset.testTokens = "";
  style.textContent = tokensCss;
  document.head.append(style);
}

beforeEach(() => {
  injectTokens();
  harness.engine = null;
  harness.options = null;
  harness.renderer = null;
  harness.rendererFails = false;
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  delete document.documentElement.dataset.theme;
  document.head.querySelectorAll("style[data-test-tokens]").forEach((style) => style.remove());
});

test("loads the scene and wires every control to the engine", async () => {
  routeScene();
  const user = userEvent.setup();
  view();
  await user.click(await screen.findByRole("button", { name: "X-ray" }));
  expect(engine().setMode).toHaveBeenCalledWith("xray");
  expect(screen.getByRole("button", { name: "X-ray" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: "Shape" })).toHaveAttribute("aria-pressed", "false");
  await user.click(screen.getByRole("button", { name: "Top" }));
  expect(engine().setPreset).toHaveBeenCalledWith("top");
  await user.click(screen.getByRole("button", { name: "Three-quarter" }));
  expect(engine().setPreset).toHaveBeenLastCalledWith("three_quarter");
  await user.click(screen.getByRole("button", { name: "Rotate left" }));
  await user.click(screen.getByRole("button", { name: "Zoom out" }));
  await user.click(screen.getByRole("button", { name: "Reset view" }));
  expect(vi.mocked(engine().orbit).mock.calls.map((c) => c[0])).toEqual(["left", "zoomOut", "reset"]);
  await user.click(screen.getByRole("button", { name: "Play" }));
  expect(engine().play).toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Play" })).toHaveAttribute("aria-pressed", "true");
  await user.click(screen.getByRole("button", { name: "Play" }));
  expect(engine().pause).toHaveBeenCalled();
  await user.selectOptions(screen.getByRole("combobox", { name: "Speed" }), "2");
  expect(engine().setSpeed).toHaveBeenCalledWith(2);
  await user.selectOptions(screen.getByRole("combobox", { name: "Camera" }), "chase");
  expect(engine().setCameraMode).toHaveBeenCalledWith("chase");
  await user.click(screen.getByRole("button", { name: "Shape" }));
  expect(engine().setMode).toHaveBeenLastCalledWith("shape");
});

test("keyboard on the 3D view rotates, zooms and resets", async () => {
  routeScene();
  const user = userEvent.setup();
  view();
  const stage = await screen.findByRole("application", { name: "3D model: M" });
  expect(stage).toHaveAttribute("tabindex", "0");
  expect(stage).toHaveAttribute("aria-roledescription", "3D view");
  stage.focus();
  await user.keyboard("{ArrowLeft}{+}{PageDown}{Home}x");
  expect(vi.mocked(engine().orbit).mock.calls.map((c) => c[0])).toEqual(["left", "zoomIn", "zoomOut", "reset"]);
});

test("a key with Ctrl or Meta is left to the browser", async () => {
  routeScene();
  const user = userEvent.setup();
  view();
  const stage = await screen.findByRole("application", { name: "3D model: M" });
  stage.focus();
  await user.keyboard("{Control>}{+}{/Control}{Meta>}{ArrowLeft}{/Meta}");
  expect(engine().orbit).not.toHaveBeenCalled();
});

test("every control is a native button, select or range with a name", async () => {
  routeScene();
  const { container } = view();
  await screen.findByRole("application");
  const controls = Array.from(container.querySelectorAll<HTMLElement>("button, select, input, [role='button'], [tabindex]"))
    .filter((element) => element.getAttribute("role") !== "application");
  expect(controls.length).toBeGreaterThan(10);
  for (const control of controls) {
    const native = control instanceof HTMLButtonElement || control instanceof HTMLSelectElement
      || (control instanceof HTMLInputElement && control.type === "range");
    expect(native, control.outerHTML).toBe(true);
  }
  const named = [...screen.getAllByRole("button"), ...screen.getAllByRole("combobox"), ...screen.getAllByRole("slider")];
  expect(named).toHaveLength(controls.length);
  for (const control of named) expect(control).toHaveAccessibleName();
  expect(screen.getByRole("group", { name: "View" })).toBeInTheDocument();
  expect(await screen.findByRole("group", { name: "Replay" })).toBeInTheDocument();
});

test("the text alternative describes the aircraft from server strings", async () => {
  const note = "No simulated flight was run, so there is no replay.";
  routeScene(withScene((scene) => ({ ...scene, notes: [note] })));
  view();
  const stage = await screen.findByRole("application", { name: "3D model: M" });
  const description = document.getElementById(stage.getAttribute("aria-describedby") ?? "");
  expect(description?.tagName).toBe("P");
  const text = description?.textContent ?? "";
  const order = [sceneJson.description, sceneJson.cg_text, "Static margin 12.0%", note, KEY_HELP]
    .map((part) => text.indexOf(part));
  expect(order.every((index) => index >= 0)).toBe(true);
  expect([...order].sort((a, b) => a - b)).toEqual(order);
});

test("a blank mission name is labelled Untitled mission", async () => {
  routeScene();
  render(<AircraftView sceneUrl={SCENE_PATH} missionName="  " size="compact" onOpenFiles={vi.fn()} />);
  const stage = await screen.findByRole("application", { name: "3D model: Untitled mission" });
  expect(stage).toHaveClass("viewer-stage", "viewer-compact");
});

test("part names in the legend render as text", async () => {
  routeScene();
  const user = userEvent.setup();
  const { container } = view();
  await user.click(await screen.findByRole("button", { name: "X-ray" }));
  const legend = screen.getByRole("list", { name: "Components" });
  const items = within(legend).getAllByRole("listitem");
  expect(items.map((item) => item.textContent)).toEqual([`${HOSTILE} 0.12 kg`]);
  expect(container.querySelector("img, script")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Shape" }));
  expect(screen.queryByRole("list", { name: "Components" })).toBeNull();
});

test("the legend keeps each part's name and mass apart as text", async () => {
  routeScene(withScene((scene) => ({
    ...scene,
    parts: scene.parts.map((part) => (part.group === "component" ? { ...part, name: "Motor 2", mass_text: "0.05 kg" } : part)),
  })));
  const user = userEvent.setup();
  view();
  await user.click(await screen.findByRole("button", { name: "X-ray" }));
  const [item] = within(screen.getByRole("list", { name: "Components" })).getAllByRole("listitem");
  expect(item?.textContent).toBe("Motor 2 0.05 kg");
});

test("the replay shows recorded readouts, the time as text and moves sample by sample", async () => {
  routeScene();
  const user = userEvent.setup();
  const { container } = view();
  const slider = await screen.findByRole("slider", { name: "Flight time" });
  expect(slider).toHaveAttribute("min", "0");
  expect(slider).toHaveAttribute("max", "1.9");
  expect(slider).toHaveAttribute("step", "any");
  expect(slider).toHaveAttribute("aria-valuetext", "0.0 s");
  const readouts = container.querySelector("dl");
  expect(readouts).toHaveAttribute("aria-label", "Flight readouts");
  expect(readouts).not.toHaveAttribute("aria-live");
  expect(readouts?.textContent).toContain("Altitude10.0 m");
  expect(readouts?.textContent).toContain("Heading350.0°");
  slider.focus();
  await user.keyboard("{ArrowRight}{ArrowRight}{ArrowLeft}");
  expect(vi.mocked(engine().seek).mock.calls.map((c) => c[0])).toEqual([0.1, 0.2, 0.1]);
  expect(slider).toHaveAttribute("aria-valuetext", "0.1 s");
  expect(readouts?.textContent).toContain("Altitude11.0 m");
});

test("dragging the time slider seeks", async () => {
  routeScene();
  view();
  const slider = await screen.findByRole("slider", { name: "Flight time" });
  act(() => {
    // React tracks the value; set it through the native setter so the input event carries it.
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(slider, "1.5");
    slider.dispatchEvent(new Event("input", { bubbles: true }));
  });
  expect(engine().seek).toHaveBeenCalledWith(1.5);
});

test("the replay's notes and a failed flight show in words", async () => {
  routeScene(withScene((scene) => ({
    ...scene, replay: { ...scene.replay, sitl_passed: false, notes: ["The flight log was thinned for display."] },
  })));
  view();
  expect(await screen.findByText(SITL_FAILED_BADGE)).toBeInTheDocument();
  expect(screen.getByText("The flight log was thinned for display.")).toBeInTheDocument();
});

test("without a replay there is no replay group and no chase camera", async () => {
  routeScene(withScene((scene) => ({ ...scene, replay: null })));
  view();
  await screen.findByRole("application");
  expect(screen.queryByRole("group", { name: "Replay" })).toBeNull();
  expect(screen.queryByRole("combobox", { name: "Camera" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Play" })).toBeNull();
  expect(screen.queryByText(SITL_FAILED_BADGE)).toBeNull();
});

test("shows Loading the 3D view in a busy box of the final size", async () => {
  routeScene();
  view(vi.fn(), "compact");
  const loading = screen.getByText(LOADING_3D_TEXT).closest("[aria-busy='true']");
  expect(loading).toHaveClass("viewer-stage", "viewer-compact");
  await screen.findByRole("application");
  expect(screen.queryByText(LOADING_3D_TEXT)).toBeNull();
});

test("no WebGL says so in words and offers the Files tab", async () => {
  harness.rendererFails = true;
  routeScene();
  const onOpenFiles = vi.fn();
  const user = userEvent.setup();
  view(onOpenFiles);
  expect(await screen.findByRole("status")).toHaveTextContent(NO_WEBGL_TEXT);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByRole("application")).toBeNull();
  expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  await user.click(screen.getByRole("button", { name: OPEN_FILES_LABEL }));
  expect(onOpenFiles).toHaveBeenCalledTimes(1);
});

test("a model too large to draw says why and offers the Files tab", async () => {
  const message = "This model is too large to draw here. viewer.html and the STEP files are in the Files tab.";
  routeScene({ status: 409, json: { error: "too_large", message } });
  const onOpenFiles = vi.fn();
  const user = userEvent.setup();
  view(onOpenFiles);
  expect(await screen.findByRole("status")).toHaveTextContent(message);
  expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  await user.click(screen.getByRole("button", { name: OPEN_FILES_LABEL }));
  expect(onOpenFiles).toHaveBeenCalledTimes(1);
});

test("a scene over the triangle cap in the browser says why and offers the Files tab", async () => {
  routeScene(withScene((scene) => ({
    ...scene, parts: scene.parts.map((part) => ({ ...part, triangles: MAX_SCENE_TRIANGLES })),
  })));
  view();
  expect(await screen.findByRole("status")).toHaveTextContent(/more triangles than the page draws/);
  expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  expect(screen.getByRole("button", { name: OPEN_FILES_LABEL })).toBeInTheDocument();
});

test("a missing model or a load failure says why, with Try again", async () => {
  routeScene({ status: 404, json: { error: "not_found", message: "This run has no 3D model." } });
  const user = userEvent.setup();
  const { unmount } = view();
  expect(await screen.findByRole("status")).toHaveTextContent("This run has no 3D model.");
  expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  expect(screen.getByRole("button", { name: OPEN_FILES_LABEL })).toBeInTheDocument();
  unmount();

  const routes: Record<string, FakeRoute> = {};
  const { calls } = fakeFetch(routes);
  view();
  expect(await screen.findByRole("status")).toHaveTextContent(`${SCENE_FAILED_PREFIX} ${NETWORK_ERROR_MESSAGE}`);
  expect(screen.getByRole("button", { name: OPEN_FILES_LABEL })).toBeInTheDocument();
  routes[SCENE_ROUTE] = { status: 200, json: sceneJson };
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("application")).toBeInTheDocument();
  expect(calls).toHaveLength(2);
});

test("a busy run says the server's words and offers Try again", async () => {
  routeScene({ status: 409, json: { error: "busy", message: "The run is still being written." } });
  view();
  expect(await screen.findByRole("status")).toHaveTextContent(`${SCENE_FAILED_PREFIX} The run is still being written.`);
  expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
});

test("unmount disposes the engine and aborts the load", async () => {
  const { calls } = routeScene();
  const { unmount } = view();
  unmount();
  expect(calls[0]?.init.signal?.aborted).toBe(true);

  routeScene();
  const loaded = view();
  await screen.findByRole("application");
  const made = engine();
  loaded.unmount();
  expect(made.dispose).toHaveBeenCalledTimes(1);
  expect(harness.renderer?.dispose).toHaveBeenCalledTimes(1);
});

interface ObserverRecord {
  callback: ResizeObserverCallback;
  disconnect: ReturnType<typeof vi.fn<() => void>>;
  target?: Element;
}

test("the view resizes the engine with its box and stops observing on unmount", async () => {
  const observers: ObserverRecord[] = [];
  vi.stubGlobal("ResizeObserver", class {
    record: ObserverRecord;
    constructor(callback: ResizeObserverCallback) {
      this.record = { callback, disconnect: vi.fn<() => void>() };
      observers.push(this.record);
    }
    observe(target: Element) { this.record.target = target; }
    disconnect() { this.record.disconnect(); }
  });
  routeScene();
  const { unmount } = view();
  const stage = await screen.findByRole("application");
  const [observer] = observers;
  expect(observer?.target).toBe(stage);
  act(() => {
    observer?.callback([{ contentRect: { width: 800, height: 640 } } as ResizeObserverEntry], {} as ResizeObserver);
  });
  expect(engine().resize).toHaveBeenCalledWith(800, 640);
  unmount();
  expect(observer?.disconnect).toHaveBeenCalled();
});

test("a lost graphics context stops the view with words and offers the Files tab", async () => {
  routeScene();
  view();
  await screen.findByRole("application");
  act(() => {
    harness.renderer?.domElement.dispatchEvent(new Event("webglcontextlost"));
  });
  expect(screen.getByRole("status")).toHaveTextContent(CONTEXT_LOST_TEXT);
  expect(screen.getByRole("button", { name: OPEN_FILES_LABEL })).toBeInTheDocument();
  expect(screen.queryByRole("application")).toBeNull();
});

test("follows the page theme", async () => {
  document.documentElement.dataset.theme = "light";
  routeScene();
  view();
  await screen.findByRole("application");
  expect(harness.options?.colors).toEqual({
    background: "#f4f5f7", gridFine: "#9ca3af", gridCoarse: "#d1d5db", skin: "#9fb3c8", structure: "#8a8f96",
    trail: "#b45309", cg: "#111111", scaleBar: "#c2410c",
  });
  expect(engine().setColors).not.toHaveBeenCalled();
  await act(async () => {
    document.documentElement.dataset.theme = "dark";
    await Promise.resolve();
  });
  expect(engine().setColors).toHaveBeenLastCalledWith(DARK_COLORS);
});

test("reduced motion is passed to the engine", async () => {
  vi.stubGlobal("matchMedia", vi.fn((query: string) => ({ matches: query === "(prefers-reduced-motion: reduce)" })));
  routeScene();
  view();
  await screen.findByRole("application");
  expect(harness.options?.reducedMotion).toBe(true);
  expect(engine().play).not.toHaveBeenCalled();
});

test("without matchMedia motion is not reduced", async () => {
  vi.stubGlobal("matchMedia", undefined);
  routeScene();
  view();
  await screen.findByRole("application");
  expect(harness.options?.reducedMotion).toBe(false);
});

test("a failure is said politely and once, never as an interrupting alert", async () => {
  routeScene({ status: 404, json: { error: "not_found", message: "This run has no 3D model." } });
  const { unmount } = view();
  const failure = await screen.findByText("This run has no 3D model.");
  expect(failure).toHaveAttribute("role", "status");
  expect(failure).not.toHaveAttribute("aria-live", "assertive");
  expect(screen.queryByRole("alert")).toBeNull();
  unmount();
});

test("without WebGL the description, CG, chips and parts are still there in words, under the failure", async () => {
  harness.rendererFails = true;
  routeScene();
  const { container } = view();
  const failure = await screen.findByText(NO_WEBGL_TEXT);
  const description = screen.getByText(sceneJson.description);
  expect(failure.compareDocumentPosition(description) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.getByText(sceneJson.cg_text)).toBeInTheDocument();
  expect(screen.getByText("Static margin 12.0%")).toBeInTheDocument();
  const parts = screen.getByRole("list", { name: "Components" });
  expect(within(parts).getByText(HOSTILE)).toBeInTheDocument();
  expect(container.querySelector("img")).toBeNull();
  expect(screen.queryByText(KEY_HELP)).toBeNull();
});

test("the compact view shows Shape/X-ray and the presets; camera moves and replay fold into More view controls", async () => {
  routeScene();
  const user = userEvent.setup();
  view(vi.fn(), "compact");
  const stage = await screen.findByRole("application", { name: "3D model: M" });
  expect(screen.getByRole("button", { name: "X-ray" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Front" })).toBeVisible();
  const details = screen.getByText(MORE_VIEW_CONTROLS).closest("details") as HTMLDetailsElement;
  expect(details.open).toBe(false);
  expect(within(details).getByRole("button", { name: "Rotate left", hidden: true })).toBeInTheDocument();
  expect(await within(details).findByRole("group", { name: "Replay", hidden: true })).toBeInTheDocument();
  // jsdom does not hide a closed <details> from the accessibility tree, so the check is that the moves live only there.
  expect(screen.getAllByRole("button", { name: "Rotate left" })).toHaveLength(1);
  expect(within(screen.getByRole("group", { name: "View" })).queryByRole("button", { name: "Rotate left" })).toBeNull();
  stage.focus();
  await user.keyboard("{ArrowLeft}");
  expect(engine().orbit).toHaveBeenLastCalledWith("left");
  await user.click(screen.getByText(MORE_VIEW_CONTROLS));
  expect(details.open).toBe(true);
  await user.click(screen.getByRole("button", { name: "Zoom in" }));
  expect(engine().orbit).toHaveBeenLastCalledWith("zoomIn");
});

test("the tall 3D tab keeps every control out, with nothing folded", async () => {
  routeScene();
  view(vi.fn(), "tall");
  await screen.findByRole("application");
  expect(screen.queryByText(MORE_VIEW_CONTROLS)).toBeNull();
  expect(screen.getByRole("button", { name: "Rotate left" })).toBeInTheDocument();
  expect(await screen.findByRole("group", { name: "Replay" })).toBeInTheDocument();
});

test("without WebGL the scene's words survive StrictMode's second engine start", async () => {
  harness.rendererFails = true;
  routeScene();
  render(
    <StrictMode>
      <AircraftView sceneUrl={SCENE_PATH} missionName="M" size="compact" onOpenFiles={vi.fn()} />
    </StrictMode>,
  );
  await screen.findByText(NO_WEBGL_TEXT);
  expect(screen.getByText(sceneJson.description)).toBeInTheDocument();
  expect(screen.getByRole("list", { name: "Components" })).toBeInTheDocument();
});

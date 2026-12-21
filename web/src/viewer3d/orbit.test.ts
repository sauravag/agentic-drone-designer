import { expect, test } from "vitest";
import {
  MAX_DISTANCE_RADII, MAX_POLAR_DEG, MIN_POLAR_DEG, ORBIT_STEP_DEG, VIEW_PRESETS, ZOOM_FACTOR, applyOrbit,
  orbitKeyAction,
} from "./orbit";

test("orbit keys map to actions; other keys do nothing", () => {
  const map: [string, string][] = [["ArrowLeft", "left"], ["ArrowRight", "right"], ["ArrowUp", "up"],
    ["ArrowDown", "down"], ["+", "zoomIn"], ["=", "zoomIn"], ["PageUp", "zoomIn"], ["-", "zoomOut"],
    ["PageDown", "zoomOut"], ["Home", "reset"]];
  for (const [key, action] of map) expect(orbitKeyAction(key), key).toBe(action);
  for (const key of ["a", "Enter", " ", "End", "Tab", "Escape", "toString"]) {
    expect(orbitKeyAction(key), key).toBeNull();
  }
});

test("applyOrbit steps 15°, wraps azimuth, clamps polar and distance", () => {
  expect(applyOrbit({ distance: 5, azimuthDeg: 350, polarDeg: 60 }, "right", 1))
    .toEqual({ distance: 5, azimuthDeg: 5, polarDeg: 60 });
  expect(applyOrbit({ distance: 5, azimuthDeg: 0, polarDeg: 10 }, "up", 1).polarDeg).toBe(5);
  expect(applyOrbit({ distance: 1.3, azimuthDeg: 0, polarDeg: 90 }, "zoomIn", 1).distance).toBe(1.2);
});

test("left wraps below zero; down clamps at the bottom; zoom out clamps at the far limit", () => {
  expect(applyOrbit({ distance: 5, azimuthDeg: 5, polarDeg: 60 }, "left", 1).azimuthDeg).toBe(350);
  expect(applyOrbit({ distance: 5, azimuthDeg: 0, polarDeg: 170 }, "down", 1).polarDeg).toBe(MAX_POLAR_DEG);
  expect(applyOrbit({ distance: 50, azimuthDeg: 0, polarDeg: 90 }, "zoomOut", 1).distance).toBe(MAX_DISTANCE_RADII);
  expect(applyOrbit({ distance: 4, azimuthDeg: 0, polarDeg: 90 }, "zoomOut", 2).distance).toBe(4 * ZOOM_FACTOR);
  expect(applyOrbit({ distance: 5, azimuthDeg: 0, polarDeg: 90 }, "zoomIn", 1).distance).toBe(5 / ZOOM_FACTOR);
  expect(applyOrbit({ distance: 5, azimuthDeg: 0, polarDeg: 90 }, "down", 1).polarDeg).toBe(90 + ORBIT_STEP_DEG);
});

test("applyOrbit returns a new view and leaves the old one alone", () => {
  const view = { distance: 5, azimuthDeg: 0, polarDeg: 60 };
  const next = applyOrbit(view, "right", 1);
  expect(next).not.toBe(view);
  expect(view).toEqual({ distance: 5, azimuthDeg: 0, polarDeg: 60 });
});

test("the four view presets", () => {
  expect(VIEW_PRESETS).toEqual({
    three_quarter: { azimuthDeg: 140, polarDeg: 60 },
    front: { azimuthDeg: 0, polarDeg: 90 },
    side: { azimuthDeg: 90, polarDeg: 90 },
    top: { azimuthDeg: 0, polarDeg: MIN_POLAR_DEG },
  });
});

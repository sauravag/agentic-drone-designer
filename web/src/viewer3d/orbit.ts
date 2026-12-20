/** Keyboard orbit for the 3D view: arrow keys orbit, +/- zoom, Home resets. Camera maths only (N4: drawing). */

export const ORBIT_STEP_DEG = 15;
export const ZOOM_FACTOR = 1.25;
export const MIN_POLAR_DEG = 5;
export const MAX_POLAR_DEG = 175;
/** Camera distance limits, in the aircraft's bounding radii. */
export const MIN_DISTANCE_RADII = 1.2;
export const MAX_DISTANCE_RADII = 60;

const FULL_TURN_DEG = 360;

export type OrbitAction = "left" | "right" | "up" | "down" | "zoomIn" | "zoomOut" | "reset";

/** Where the camera sits about its target: distance in metres; azimuth 0 is ahead of the nose; polar 0 is overhead. */
export interface OrbitView {
  distance: number;
  azimuthDeg: number;
  polarDeg: number;
}

export type ViewPreset = "three_quarter" | "front" | "side" | "top";

export const VIEW_PRESETS: Readonly<Record<ViewPreset, { azimuthDeg: number; polarDeg: number }>> = {
  three_quarter: { azimuthDeg: 140, polarDeg: 60 },
  front: { azimuthDeg: 0, polarDeg: 90 },
  side: { azimuthDeg: 90, polarDeg: 90 },
  top: { azimuthDeg: 0, polarDeg: MIN_POLAR_DEG },
};

const KEY_ACTIONS: ReadonlyMap<string, OrbitAction> = new Map<string, OrbitAction>([
  ["ArrowLeft", "left"], ["ArrowRight", "right"], ["ArrowUp", "up"], ["ArrowDown", "down"],
  ["+", "zoomIn"], ["=", "zoomIn"], ["PageUp", "zoomIn"],
  ["-", "zoomOut"], ["PageDown", "zoomOut"],
  ["Home", "reset"],
]);

/** The orbit action for a `KeyboardEvent.key`, or null for any other key. */
export function orbitKeyAction(key: string): OrbitAction | null {
  return KEY_ACTIONS.get(key) ?? null;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}

function wrapDeg(value: number): number {
  return ((value % FULL_TURN_DEG) + FULL_TURN_DEG) % FULL_TURN_DEG;
}

/** One step of `action` from `view`, as a new view: azimuth wrapped to [0, 360), polar and distance clamped. */
export function applyOrbit(
  view: Readonly<OrbitView>, action: Exclude<OrbitAction, "reset">, radius: number,
): OrbitView {
  const { distance, azimuthDeg, polarDeg } = view;
  const minDistance = MIN_DISTANCE_RADII * radius;
  const maxDistance = MAX_DISTANCE_RADII * radius;
  switch (action) {
    case "left":
      return { distance, azimuthDeg: wrapDeg(azimuthDeg - ORBIT_STEP_DEG), polarDeg };
    case "right":
      return { distance, azimuthDeg: wrapDeg(azimuthDeg + ORBIT_STEP_DEG), polarDeg };
    case "up":
      return { distance, azimuthDeg, polarDeg: clamp(polarDeg - ORBIT_STEP_DEG, MIN_POLAR_DEG, MAX_POLAR_DEG) };
    case "down":
      return { distance, azimuthDeg, polarDeg: clamp(polarDeg + ORBIT_STEP_DEG, MIN_POLAR_DEG, MAX_POLAR_DEG) };
    case "zoomIn":
      return { distance: clamp(distance / ZOOM_FACTOR, minDistance, maxDistance), azimuthDeg, polarDeg };
    case "zoomOut":
      return { distance: clamp(distance * ZOOM_FACTOR, minDistance, maxDistance), azimuthDeg, polarDeg };
  }
}

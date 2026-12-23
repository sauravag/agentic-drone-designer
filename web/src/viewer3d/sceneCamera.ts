/**
 * Camera placement about the aircraft from an `OrbitView` (orbit.ts): drawing only (N4). The view's azimuth is
 * measured from the aircraft's nose (its heading), clockwise seen from above; polar 0 is straight overhead.
 * Placement writes into the camera's own vectors, so a frame allocates nothing here.
 */
import type { PerspectiveCamera, Vector3 } from "three";
import type { OrbitView } from "./orbit";

const DEG = Math.PI / 180;
const FULL_TURN_DEG = 360;
const HALF_TURN_DEG = 180;
const CHASE_BEHIND_RADII = 3.5;
const CHASE_ABOVE_RADII = 1.0;
/** The nearest starting distance, in bounding radii (viewer.js's start view: |(1.6, 1.0, -2.0)|). */
const DEFAULT_DISTANCE_RADII = Math.hypot(1.6, 1.0, 2.0);

/** Room between the aircraft and the edge of the picture. */
const FIT_MARGIN = 1.05;

/**
 * The starting and reset distance: DEFAULT_DISTANCE_RADII, or farther where the panel is so narrow, or the CG so far
 * from the middle, that a wing tip or the tail would be cut off. A sphere of `reach` about the target fits the
 * picture both ways, so the aircraft is whole from every side and in any attitude.
 */
export function fittingDistance(camera: PerspectiveCamera, radius: number, reach: number): number {
  const halfHeight = Math.tan((camera.fov / 2) * DEG);
  const halfAngle = Math.atan(halfHeight * Math.min(camera.aspect, 1));
  return Math.max(DEFAULT_DISTANCE_RADII * radius, (FIT_MARGIN * reach) / Math.sin(halfAngle));
}

function wrapDeg(value: number): number {
  return ((value % FULL_TURN_DEG) + FULL_TURN_DEG) % FULL_TURN_DEG;
}

/** Puts the camera at `view` about `target`, relative to `headingDeg`, looking at the target. */
export function placeCamera(camera: PerspectiveCamera, target: Vector3, view: OrbitView, headingDeg: number): void {
  const azimuth = (headingDeg + view.azimuthDeg) * DEG;
  const polar = view.polarDeg * DEG;
  const horizontal = Math.sin(polar) * view.distance;
  // headingForward (frames.ts) is (sin ψ, 0, -cos ψ) in the scene; up is +Y.
  camera.position.set(
    target.x + Math.sin(azimuth) * horizontal,
    target.y + Math.cos(polar) * view.distance,
    target.z - Math.cos(azimuth) * horizontal,
  );
  camera.lookAt(target);
}

/** The camera's current view about `target`, relative to `headingDeg`. */
export function viewOf(camera: PerspectiveCamera, target: Vector3, headingDeg: number): OrbitView {
  const dx = camera.position.x - target.x;
  const dy = camera.position.y - target.y;
  const dz = camera.position.z - target.z;
  const distance = Math.hypot(dx, dy, dz);
  if (distance === 0) return { distance, azimuthDeg: 0, polarDeg: 0 };
  const polarDeg = Math.acos(Math.min(Math.max(dy / distance, -1), 1)) / DEG;
  const worldAzimuthDeg = Math.atan2(dx, -dz) / DEG;
  return { distance, azimuthDeg: wrapDeg(worldAzimuthDeg - headingDeg), polarDeg };
}

/** A view between `from` (f = 0) and `to` (f = 1); azimuth goes the short way round. */
export function lerpView(from: OrbitView, to: OrbitView, f: number): OrbitView {
  const azimuthStep = ((to.azimuthDeg - from.azimuthDeg + FULL_TURN_DEG + HALF_TURN_DEG) % FULL_TURN_DEG)
    - HALF_TURN_DEG;
  return {
    distance: from.distance + (to.distance - from.distance) * f,
    azimuthDeg: wrapDeg(from.azimuthDeg + azimuthStep * f),
    polarDeg: from.polarDeg + (to.polarDeg - from.polarDeg) * f,
  };
}

/** Smoothstep: slow out, slow in. */
export function easeInOut(f: number): number {
  const x = Math.min(Math.max(f, 0), 1);
  return x * x * (3 - 2 * x);
}

/** The chase view: behind the tail and a little above (viewer.js's chase offset), in metres for `radius`. */
export function chaseView(radius: number): OrbitView {
  return {
    distance: Math.hypot(CHASE_BEHIND_RADII, CHASE_ABOVE_RADII) * radius,
    azimuthDeg: HALF_TURN_DEG,
    polarDeg: Math.atan2(CHASE_BEHIND_RADII, CHASE_ABOVE_RADII) / DEG,
  };
}

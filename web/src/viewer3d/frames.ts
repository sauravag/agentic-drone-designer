// ---------------------------------------------------------------------------------------------------------
// Frames. Every conversion between conventions lives here (ported unchanged from src/viewer/viewer.js; N4: drawing).
//
//   CAD   (viewer_model.json): metres, x aft from the nose, y right, z up; origin at the nose.
//   Body  (aircraft):          x forward, y right, z down; origin at the CG (the JSBSim aero reference point).
//           x_b = -(x - x_cg),  y_b = y - y_cg,  z_b = -(z - z_cg)   (a 180° turn about y: winding kept)
//   NED   (trace):             x north, y east, z down. Attitude is Z-Y-X Euler: v_ned = Rz(ψ)·Ry(θ)·Rx(φ)·v_body
//           with φ = roll_deg (right wing down > 0), θ = pitch_deg (nose up > 0), ψ = heading_deg (0 = north,
//           90 = east). Position: north_m, east_m; altitude = agl_m.
//   Scene (Three.js):          right-handed, y up:  X = east,  Y = -down (= altitude),  Z = -north.
// The aircraft's geometry is stored in body coordinates; its Object3D carries (NED→scene)·(body→NED).
// ---------------------------------------------------------------------------------------------------------
import { Euler, Matrix4, Quaternion, Vector3 } from "three";

const DEG = Math.PI / 180;

/** CAD-frame vertex positions (flat xyz) -> body-frame positions about the CG, as a new array. */
export function cadToBody(cadPositions: Float32Array, cg: readonly number[]): Float32Array {
  const [cgX = 0, cgY = 0, cgZ = 0] = cg;
  const body = new Float32Array(cadPositions.length);
  for (let i = 0; i < cadPositions.length; i += 3) {
    body[i] = -((cadPositions[i] ?? 0) - cgX);
    body[i + 1] = (cadPositions[i + 1] ?? 0) - cgY;
    body[i + 2] = -((cadPositions[i + 2] ?? 0) - cgZ);
  }
  return body;
}

// Rows of the matrix are scene X, Y, Z in NED components: X = east, Y = -down, Z = -north.
const NED_TO_SCENE = new Matrix4().set(
  0, 1, 0, 0,
  0, 0, -1, 0,
  -1, 0, 0, 0,
  0, 0, 0, 1);
const NED_TO_SCENE_Q = new Quaternion().setFromRotationMatrix(NED_TO_SCENE);

/** Body -> NED rotation. Three.js Euler order 'ZYX' is the matrix Rz(z)·Ry(y)·Rx(x), i.e. Z-Y-X Euler. */
function bodyToNed(rollDeg: number, pitchDeg: number, headingDeg: number): Quaternion {
  return new Quaternion().setFromEuler(new Euler(rollDeg * DEG, pitchDeg * DEG, headingDeg * DEG, "ZYX"));
}

/** Body -> scene rotation for an attitude: (NED -> scene)·(body -> NED). */
export function attitudeToScene(rollDeg: number, pitchDeg: number, headingDeg: number): Quaternion {
  return NED_TO_SCENE_Q.clone().multiply(bodyToNed(rollDeg, pitchDeg, headingDeg));
}

/** NED position (north, east) and altitude above ground -> scene position. */
export function nedToScene(northM: number, eastM: number, altitudeM: number): Vector3 {
  return new Vector3(eastM, altitudeM, -northM);
}

/** Horizontal forward direction in the scene for a heading (NED (cos ψ, sin ψ, 0) -> scene). */
export function headingForward(headingDeg: number): Vector3 {
  return new Vector3(Math.sin(headingDeg * DEG), 0, -Math.cos(headingDeg * DEG));
}

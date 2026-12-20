import { Vector3 } from "three";
import { expect, test } from "vitest";
import { attitudeToScene, cadToBody, headingForward, nedToScene } from "./frames";

/** M1: compare each component with toBeCloseTo, since a correct port gives -0 where toEqual wants 0. */
function expectClose(actual: readonly number[], expected: readonly number[]): void {
  expect(actual).toHaveLength(expected.length);
  expected.forEach((value, i) => expect(actual[i]).toBeCloseTo(value, 6));
}

test("cadToBody turns the CAD frame into body axes about the CG", () => {
  expect(Array.from(cadToBody(new Float32Array([1, 2, 3]), [0.5, 0, 1]))).toEqual([-0.5, 2, -2]);
});

test("cadToBody returns a new array and leaves the input alone", () => {
  const cad = new Float32Array([1, 2, 3, 4, 5, 6]);
  const body = cadToBody(cad, [0, 0, 0]);
  expect(body).not.toBe(cad);
  expect(Array.from(cad)).toEqual([1, 2, 3, 4, 5, 6]);
  expect(Array.from(body)).toEqual([-1, 2, -3, -4, 5, -6]);
});

test("level flight heading north points the nose along scene -Z; heading east along +X", () => {
  const nose = new Vector3(1, 0, 0);
  expectClose(nose.clone().applyQuaternion(attitudeToScene(0, 0, 0)).toArray(), [0, 0, -1]);
  expectClose(nose.clone().applyQuaternion(attitudeToScene(0, 0, 90)).toArray(), [1, 0, 0]);
});

test("nose up pitches the nose toward scene +Y; right wing down drops the right wing", () => {
  const nose = new Vector3(1, 0, 0);
  const rightWing = new Vector3(0, 1, 0);
  expectClose(nose.clone().applyQuaternion(attitudeToScene(0, 90, 0)).toArray(), [0, 1, 0]);
  expectClose(rightWing.clone().applyQuaternion(attitudeToScene(90, 0, 0)).toArray(), [0, -1, 0]);
});

test("a compound pose (heading 90, pitch 30) points the nose east and up: Z-Y-X order", () => {
  // NED nose = (cos θ cos ψ, cos θ sin ψ, -sin θ) = (0, 0.866, -0.5) -> scene (east, up, -north) = (0.866, 0.5, 0)
  const nose = new Vector3(1, 0, 0).applyQuaternion(attitudeToScene(0, 30, 90));
  expectClose(nose.toArray(), [Math.cos(Math.PI / 6), 0.5, 0]);
});

test("NED position and altitude map to scene X east, Y up, Z south", () => {
  expect(nedToScene(3, 4, 5).toArray()).toEqual([4, 5, -3]);
});

test("headingForward is the horizontal nose direction in the scene", () => {
  expectClose(headingForward(0).toArray(), [0, 0, -1]);
  expectClose(headingForward(90).toArray(), [1, 0, 0]);
  expectClose(headingForward(180).toArray(), [0, 0, 1]);
});

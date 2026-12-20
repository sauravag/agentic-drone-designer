import { expect, test } from "vitest";
import type { TraceSample } from "../api/types";
import { MAX_TRACE_POINTS, barPercent, decimateTrace, linearScale } from "./chartScale";

function trace(count: number, spike?: { at: number; roll: number }): TraceSample[] {
  return Array.from({ length: count }, (_, i) => ({
    t_s: i / 100, roll_deg: spike && i === spike.at ? spike.roll : Math.sin(i / 50), pitch_deg: 0,
  }));
}

test("linearScale maps the domain onto the range; a flat domain maps to the middle", () => {
  expect(linearScale(0, 10, 0, 100)(2.5)).toBe(25);
  expect(linearScale(5, 5, 0, 100)(5)).toBe(50);
});

test("decimateTrace keeps the ends and every extreme within the point budget", () => {
  const points = decimateTrace(trace(20_000, { at: 12_345, roll: 40 }), "roll_deg");
  expect(points.length).toBeLessThanOrEqual(1000);
  expect([points[0]!.t, points.at(-1)!.t]).toEqual([0, 199.99]);
  expect(Math.max(...points.map((p) => p.v))).toBe(40);
});

test("decimateTrace keeps a deep trough as well as a peak", () => {
  const points = decimateTrace(trace(5_000, { at: 777, roll: -9 }), "roll_deg");
  expect(Math.min(...points.map((p) => p.v))).toBe(-9);
});

test("decimateTrace returns short traces unchanged, at exactly the limit too", () => {
  const exact = trace(MAX_TRACE_POINTS);
  const points = decimateTrace(exact, "roll_deg");
  expect(points).toHaveLength(MAX_TRACE_POINTS);
  expect(points.map((p) => p.v)).toEqual(exact.map((s) => s.roll_deg));
  expect(decimateTrace(trace(3), "pitch_deg")).toEqual([{ t: 0, v: 0 }, { t: 0.01, v: 0 }, { t: 0.02, v: 0 }]);
});

test("decimateTrace never returns more than the limit, one sample over included (not 1,002)", () => {
  expect(decimateTrace(trace(MAX_TRACE_POINTS + 1), "roll_deg").length).toBeLessThanOrEqual(MAX_TRACE_POINTS);
  const worst = Array.from({ length: 10_000 }, (_, i) => ({ t_s: i, roll_deg: i % 2 ? 1 : -1, pitch_deg: 0 }));
  const points = decimateTrace(worst, "roll_deg");
  expect(points.length).toBeLessThanOrEqual(MAX_TRACE_POINTS);
  expect(points.length).toBeGreaterThan(MAX_TRACE_POINTS - 10);
  expect(points.map((p) => p.t)).toEqual([...points.map((p) => p.t)].sort((a, b) => a - b));
});

test("decimateTrace has no duplicate when a bucket's minimum and maximum are one sample", () => {
  const flat = Array.from({ length: 5_000 }, (_, i) => ({ t_s: i, roll_deg: 2, pitch_deg: 0 }));
  const points = decimateTrace(flat, "roll_deg");
  expect(new Set(points.map((p) => p.t)).size).toBe(points.length);
  expect(points.length).toBeLessThan(MAX_TRACE_POINTS);
});

test("decimateTrace honours a small maxPoints and skips non-finite samples", () => {
  expect(decimateTrace(trace(100), "roll_deg", 2).map((p) => p.t)).toEqual([0, 0.99]);
  expect(decimateTrace(trace(100), "roll_deg", 10).length).toBeLessThanOrEqual(10);
  const bad = [{ t_s: 0, roll_deg: 1, pitch_deg: 0 }, { t_s: 1, roll_deg: Number.NaN, pitch_deg: 0 },
    { t_s: Number.POSITIVE_INFINITY, roll_deg: 1, pitch_deg: 0 }, { t_s: 2, roll_deg: 3, pitch_deg: 0 }];
  expect(decimateTrace(bad, "roll_deg")).toEqual([{ t: 0, v: 1 }, { t: 2, v: 3 }]);
  expect(decimateTrace([], "roll_deg")).toEqual([]);
});

test("barPercent is null without a value or a positive maximum", () => {
  expect(barPercent(50, 200)).toBe(25);
  expect(barPercent(null, 200)).toBeNull();
  expect(barPercent(5, 0)).toBeNull();
  expect(barPercent(5, -1)).toBeNull();
  expect(barPercent(5, Number.NaN)).toBeNull();
});

test("decimateTrace clamps a tiny or bad maxPoints and never exceeds it", () => {
  const long = trace(50);
  expect(decimateTrace(long, "roll_deg", 0)).toEqual([]);
  expect(decimateTrace(long, "roll_deg", 1)).toHaveLength(1);
  expect(decimateTrace(long, "roll_deg", 2).map((p) => p.t)).toEqual([0, 0.49]);
  expect(decimateTrace(long, "roll_deg", 3)).toHaveLength(2);
  expect(decimateTrace(long, "roll_deg", 4).length).toBeLessThanOrEqual(4);
  expect(decimateTrace(long, "roll_deg", Number.NaN)).toEqual([]);
  expect(decimateTrace(long, "roll_deg", -5)).toEqual([]);
  expect(decimateTrace(long, "roll_deg", Number.POSITIVE_INFINITY)).toHaveLength(50);
  expect(decimateTrace(trace(3), "roll_deg", 10)).toHaveLength(3);
});

test("barPercent never returns a negative width", () => {
  expect(barPercent(-5, 100)).toBeNull();
});

/** Pure drawing helpers for the charts: scaling to pixels and thinning a long trace. No engineering numbers are made here. */
import type { TraceSample } from "../api/types";

export const MAX_TRACE_POINTS = 1000;

export interface TracePoint {
  t: number;
  v: number;
}

/** Maps a domain onto a range. A flat (or non-finite) domain maps to the middle of the range. */
export function linearScale(dMin: number, dMax: number, rMin: number, rMax: number): (v: number) => number {
  const span = dMax - dMin;
  if (!Number.isFinite(span) || span === 0) return () => (rMin + rMax) / 2;
  return (v) => rMin + ((v - dMin) / span) * (rMax - rMin);
}

/** value / max as a percentage, or null when there is no value or no positive maximum. */
export function barPercent(value: number | null, max: number): number | null {
  if (value === null || !Number.isFinite(value) || value < 0 || !Number.isFinite(max) || max <= 0) return null;
  return (value / max) * 100;
}

/**
 * A trace thinned to at most `maxPoints` points with its peaks kept. The interior is cut into (maxPoints - 2) / 2
 * buckets and each bucket keeps its minimum and maximum (one point when they are the same sample), in time order;
 * the first and last samples are always kept. For maxPoints below 4 there is no room for extremes, so they may be lost.
 * Samples with a non-finite time or value are skipped.
 */
export function decimateTrace(samples: TraceSample[], key: "roll_deg" | "pitch_deg",
  maxPoints: number = MAX_TRACE_POINTS): TracePoint[] {
  const points = samples.flatMap((s) => {
    const t = s.t_s;
    const v = s[key];
    return Number.isFinite(t) && Number.isFinite(v) ? [{ t, v }] : [];
  });
  if (points.length <= maxPoints) return points;
  // A bad or tiny limit still bounds the result: NaN and negatives give nothing, 1 gives the first point.
  if (!Number.isFinite(maxPoints) || maxPoints < 2) return points.slice(0, Math.max(0, Math.floor(maxPoints) || 0));
  const first = points[0]!;
  const last = points[points.length - 1]!;
  const bucketCount = Math.floor((maxPoints - 2) / 2);
  if (bucketCount < 1) return [first, last];
  const interior = points.slice(1, -1);
  const kept: TracePoint[] = [first];
  for (let b = 0; b < bucketCount; b += 1) {
    const bucket = interior.slice(Math.floor((b * interior.length) / bucketCount),
      Math.floor(((b + 1) * interior.length) / bucketCount));
    if (bucket.length === 0) continue;
    const low = bucket.reduce((m, p) => (p.v < m.v ? p : m));
    const high = bucket.reduce((m, p) => (p.v > m.v ? p : m));
    kept.push(...(low === high ? [low] : low.t <= high.t ? [low, high] : [high, low]));
  }
  kept.push(last);
  return kept;
}

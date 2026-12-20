import { useId } from "react";
import type { TraceSample } from "../api/types";
import { decimateTrace, linearScale } from "./chartScale";
import "./Results.css";

export const FLIGHT_CHART_NOTE =
  "Drawn from the simulated flight's telemetry; the measured values are in the flight test table.";

const WIDTH = 320;
const HEIGHT = 120;
const PAD = 4;

interface FlightTraceChartProps {
  samples: TraceSample[];
  series: "roll_deg" | "pitch_deg";
  /** The chart's name, from the caller's text; it is the caption and the image's label. */
  title: string;
}

/** One trace as a line, thinned to 1,000 points with the peaks kept. No numbers are drawn; the table has them. */
export function FlightTraceChart({ samples, series, title }: FlightTraceChartProps) {
  const captionId = useId();
  const points = decimateTrace(samples, series);
  const times = points.map((p) => p.t);
  const values = points.map((p) => p.v);
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const x = linearScale(Math.min(...times), Math.max(...times), PAD, WIDTH - PAD);
  const y = linearScale(lo, hi, HEIGHT - PAD, PAD);
  const hasZero = points.length > 0 && lo <= 0 && hi >= 0 && lo !== hi;
  const line = points.map((p) => `${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join(" ");
  return (
    <figure className="chart" aria-labelledby={captionId}>
      <figcaption id={captionId} className="chart-title">{title}</figcaption>
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={title} className="chart-svg">
        {hasZero && <line className="chart-zero" x1={PAD} x2={WIDTH - PAD} y1={y(0)} y2={y(0)} />}
        {points.length > 0 && <polyline className={`chart-line chart-line-${series}`} points={line} />}
      </svg>
      <p className="chart-note">{FLIGHT_CHART_NOTE}</p>
    </figure>
  );
}

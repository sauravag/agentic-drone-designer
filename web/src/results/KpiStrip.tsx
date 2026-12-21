import type { KpiTile } from "../api/types";
import "./Overview.css";

/**
 * A value longer than this many characters (e.g. the air-vehicle cost, "$X – $Y + N lines not priced") gets a tile two
 * columns wide, so the six tiles keep one row and the value wraps to about two lines. The text itself is never changed.
 */
export const WIDE_VALUE_CHARS = 24;

/** The server's key numbers as label / value / detail. Nothing when there are none. */
export function KpiStrip({ tiles }: { tiles: KpiTile[] }) {
  if (tiles.length === 0) return null;
  return (
    <dl className="kpi-strip" aria-label="Key numbers">
      {tiles.map((tile, i) => (
        <div key={i} className={tile.value.length > WIDE_VALUE_CHARS ? "kpi-tile kpi-tile-wide" : "kpi-tile"}>
          <dt>{tile.label}</dt>
          <dd className="kpi-value">{tile.value}</dd>
          {tile.detail !== null && <dd className="kpi-detail">{tile.detail}</dd>}
        </div>
      ))}
    </dl>
  );
}

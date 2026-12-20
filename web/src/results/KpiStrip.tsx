import type { KpiTile } from "../api/types";
import "./Overview.css";

/** The server's key numbers as label / value / detail. Nothing when there are none. */
export function KpiStrip({ tiles }: { tiles: KpiTile[] }) {
  if (tiles.length === 0) return null;
  return (
    <dl className="kpi-strip" aria-label="Key numbers">
      {tiles.map((tile, i) => (
        <div key={i} className="kpi-tile">
          <dt>{tile.label}</dt>
          <dd className="kpi-value">{tile.value}</dd>
          {tile.detail !== null && <dd className="kpi-detail">{tile.detail}</dd>}
        </div>
      ))}
    </dl>
  );
}

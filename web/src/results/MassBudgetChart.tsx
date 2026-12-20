import type { MassItem } from "../api/types";
import "./Results.css";

const CHART_COLOURS = 8;

function swatch(index: number): string {
  return `var(--chart-${(index % CHART_COLOURS) + 1})`;
}

/** A stacked bar sized by CSS flex-grow, with the item list (the server's text) beside matching swatches. */
export function MassBudgetChart({ items }: { items: MassItem[] }) {
  return (
    <figure className="chart">
      <div className="mass-bar" aria-hidden="true">
        {items.map((item, i) => Number.isFinite(item.mass_kg) && item.mass_kg > 0
          ? <span key={item.item} style={{ flexGrow: item.mass_kg, background: swatch(i) }} /> : null)}
      </div>
      <dl className="mass-list" aria-label="Mass budget">
        {items.map((item, i) => (
          <div key={item.item} className="mass-row">
            <dt><span className="swatch" style={{ background: swatch(i) }} aria-hidden="true" />{item.label}</dt>
            <dd>{item.mass_text}</dd>
          </div>
        ))}
      </dl>
    </figure>
  );
}

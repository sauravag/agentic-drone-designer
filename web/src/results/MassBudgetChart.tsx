import type { MassItem } from "../api/types";
import "./Results.css";

const CHART_COLOURS = 8;

/** Colour and pattern both come from the item's position, so a segment and its list swatch always match. */
function swatch(index: number): { colour: string; pattern: string } {
  const slot = index % CHART_COLOURS;
  return { colour: `var(--chart-${slot + 1})`, pattern: `chart-pattern-${slot}` };
}

/** A stacked bar sized by CSS flex-grow, with the item list (the server's text) beside matching swatches. */
export function MassBudgetChart({ items, title }: { items: MassItem[]; title: string }) {
  return (
    <figure className="chart">
      <figcaption className="chart-title">{title}</figcaption>
      <div className="mass-bar" aria-hidden="true">
        {items.map((item, i) => Number.isFinite(item.mass_kg) && item.mass_kg > 0
          ? <span key={item.item} className={swatch(i).pattern}
              style={{ flexGrow: item.mass_kg, backgroundColor: swatch(i).colour }} /> : null)}
      </div>
      <div role="group" aria-label={title}>
        <dl className="mass-list">
          {items.map((item, i) => (
            <div key={item.item} className="mass-row">
              <dt>
                <span className={`swatch ${swatch(i).pattern}`} style={{ backgroundColor: swatch(i).colour }}
                  aria-hidden="true" />
                {item.label}
              </dt>
              <dd>{item.mass_text}</dd>
            </div>
          ))}
        </dl>
      </div>
    </figure>
  );
}

import type { CostGroupBar } from "../api/types";
import { barPercent } from "./chartScale";
import "./Results.css";

/** One row per group: the server's label and cost text, and a bar relative to the largest priced group. */
export function CostByGroupChart({ groups, title }: { groups: CostGroupBar[]; title: string }) {
  const max = Math.max(0, ...groups.flatMap((g) => g.priced_high_usd !== null && Number.isFinite(g.priced_high_usd)
    ? [g.priced_high_usd] : []));
  return (
    <figure className="chart">
      <figcaption className="chart-title">{title}</figcaption>
      <ul className="cost-list" role="list" aria-label={title}>
      {groups.map((group) => {
        const width = barPercent(group.priced_high_usd, max);
        return (
          <li key={group.group} className="cost-row">
            <span className="cost-label">{group.label}</span>
            <span className="cost-text">{group.cost_text}</span>
            {width !== null && <span className="cost-bar" style={{ width: `${width}%` }} aria-hidden="true" />}
          </li>
        );
      })}
      </ul>
    </figure>
  );
}

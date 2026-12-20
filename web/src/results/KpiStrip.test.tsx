import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import type { KpiTile } from "../api/types";
import overviewCss from "./Overview.css?raw";
import { KpiStrip, WIDE_VALUE_CHARS } from "./KpiStrip";

// The real full-depth run's cost tile (cost_presenters.py's air-vehicle total), as the server sends it.
const LONG_COST = "$12,037 – $19,466 + 5 lines not priced";
const tile = (label: string, value: string, detail: string | null = null): KpiTile => ({ label, value, detail });
const SIX: KpiTile[] = [
  tile("Take-off mass", "4.86 kg", "as built 4.87 kg"), tile("Wingspan", "2.16 m", "AR 12.0 · 0.390 m²"),
  tile("On station", "2.0 h + 22% reserve"), tile("Loiter speed", "16.8 m/s", "stall 13.0 m/s"),
  tile("Cruise L/D", "16.55", "sized 17.9"), tile("Parts cost", LONG_COST),
];

function tileOf(label: string): HTMLElement {
  return screen.getByText(label).closest(".kpi-tile") as HTMLElement;
}

test("a tile with a long server value spans two columns and keeps the value exactly as sent", () => {
  render(<KpiStrip tiles={SIX} />);
  expect(LONG_COST.length).toBeGreaterThan(WIDE_VALUE_CHARS);
  expect(tileOf("Parts cost")).toHaveClass("kpi-tile-wide");
  expect(screen.getByText(LONG_COST).textContent).toBe(LONG_COST);
  for (const label of ["Take-off mass", "Wingspan", "On station", "Loiter speed", "Cruise L/D"]) {
    expect(tileOf(label)).not.toHaveClass("kpi-tile-wide");
  }
});

test("the strip's columns let six tiles and one wide tile share a row at the Overview's width", () => {
  // Seven column units (six tiles, one of them wide) must fit the ~784 px Overview column at 1440 px:
  // 7 × minimum + 6 × gap ≤ 784.
  const minimum = Number(/\.kpi-strip\s*{[^}]*minmax\((\d+)px/.exec(overviewCss)?.[1]);
  const gap = Number(/\.kpi-strip\s*{[^}]*gap:\s*(\d+)px/.exec(overviewCss)?.[1]);
  expect(7 * minimum + 6 * gap).toBeLessThanOrEqual(784);
  expect(overviewCss).toMatch(/\.kpi-tile-wide\s*{[^}]*grid-column:\s*span 2/);
});

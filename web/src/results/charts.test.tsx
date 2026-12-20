import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { CostGroupBar, MassItem, TraceSample } from "../api/types";
import { RUN_DETAIL } from "../test/fixtures";
import { CostByGroupChart } from "./CostByGroupChart";
import { FLIGHT_CHART_NOTE, FlightTraceChart } from "./FlightTraceChart";
import { MassBudgetChart } from "./MassBudgetChart";

const MASS: MassItem[] = [
  { item: "battery", label: "Battery", mass_kg: 0.6, mass_text: "600 g" },
  { item: "frame", label: "Frame", mass_kg: 0.3, mass_text: "300 g" },
];
const COSTS: CostGroupBar[] = [
  { group: "motors", label: "Motors", cost_text: "$120 to $150", priced_high_usd: 150 },
  { group: "frame", label: "Frame", cost_text: "$60 to $75", priced_high_usd: 75 },
  { group: "misc", label: "Misc", cost_text: "not priced", priced_high_usd: null },
];

test("the flight chart draws one line with no numbers on it", () => {
  const { container } = render(
    <FlightTraceChart samples={RUN_DETAIL.charts.flight_trace!} series="roll_deg" title="Roll" />);
  expect(container.querySelectorAll("polyline")).toHaveLength(1);
  expect(container.querySelector("svg")!.textContent).toBe("");
  expect(screen.getByText(FLIGHT_CHART_NOTE)).toBeInTheDocument();
});

test("the flight chart's caption names it and the drawing is hidden from assistive tech", () => {
  const { container } = render(
    <FlightTraceChart samples={RUN_DETAIL.charts.flight_trace!} series="pitch_deg" title="Pitch" />);
  expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  expect(container.querySelector("figure")).not.toHaveAttribute("aria-labelledby");
  expect(within(screen.getByRole("figure")).getByText("Pitch").tagName).toBe("FIGCAPTION");
});

test("the flight chart draws a zero line only when zero is in the range", () => {
  const crossing = render(<FlightTraceChart samples={RUN_DETAIL.charts.flight_trace!} series="roll_deg" title="Roll" />);
  expect(crossing.container.querySelectorAll("line")).toHaveLength(1);
  crossing.unmount();
  const above: TraceSample[] = [{ t_s: 0, roll_deg: 2, pitch_deg: 0 }, { t_s: 1, roll_deg: 5, pitch_deg: 0 }];
  const { container } = render(<FlightTraceChart samples={above} series="roll_deg" title="Roll" />);
  expect(container.querySelectorAll("line")).toHaveLength(0);
});

test("the flight chart survives empty, single, flat and non-finite samples", () => {
  const cases: TraceSample[][] = [
    [],
    [{ t_s: 1, roll_deg: 2, pitch_deg: 0 }],
    [{ t_s: 0, roll_deg: 0, pitch_deg: 0 }, { t_s: 1, roll_deg: 0, pitch_deg: 0 }],
    [{ t_s: 0, roll_deg: Number.NaN, pitch_deg: 0 }, { t_s: 1, roll_deg: 1, pitch_deg: 0 },
      { t_s: 2, roll_deg: Number.POSITIVE_INFINITY, pitch_deg: 0 }],
  ];
  for (const samples of cases) {
    const { container, unmount } = render(<FlightTraceChart samples={samples} series="roll_deg" title="Roll" />);
    expect(container.innerHTML).not.toMatch(/NaN|Infinity/);
    unmount();
  }
});

test("a 20,000-sample trace is drawn with at most 1,000 points", () => {
  const samples = Array.from({ length: 20_000 }, (_, i) => ({ t_s: i, roll_deg: Math.sin(i / 9), pitch_deg: 0 }));
  const { container } = render(<FlightTraceChart samples={samples} series="roll_deg" title="Roll" />);
  const points = container.querySelector("polyline")!.getAttribute("points")!.trim().split(/\s+/);
  expect(points.length).toBeLessThanOrEqual(1000);
});

test("the mass budget lists every item with the server's text and sizes the bar by flex-grow", () => {
  const { container } = render(<MassBudgetChart items={MASS} title="Mass budget" />);
  const list = screen.getByRole("group", { name: "Mass budget" });
  expect(list.querySelector("dl")).not.toBeNull();
  expect(within(screen.getByRole("figure")).getByText("Mass budget").tagName).toBe("FIGCAPTION");
  expect(within(list).getByText("Battery")).toBeInTheDocument();
  expect(within(list).getByText("600 g")).toBeInTheDocument();
  expect(within(list).getByText("300 g")).toBeInTheDocument();
  const segments = container.querySelectorAll<HTMLElement>(".mass-bar > span");
  expect(segments).toHaveLength(2);
  expect(segments[0]!.style.flexGrow).toBe("0.6");
  expect(segments[0]!.style.backgroundColor).toContain("var(--chart-1)");
  expect(segments[1]!.style.backgroundColor).toContain("var(--chart-2)");
  expect(container.querySelector(".mass-bar")).toHaveAttribute("aria-hidden", "true");
  expect(container.querySelector(".mass-bar")!.textContent).toBe("");
});

test("mass colours cycle after eight items and a bad mass draws no segment", () => {
  const many: MassItem[] = Array.from({ length: 9 }, (_, i) => ({ item: `i${i}`, label: `L${i}`, mass_kg: 1, mass_text: `${i}` }));
  const { container } = render(<MassBudgetChart title="Mass budget" items={[...many, { item: "x", label: "X", mass_kg: Number.NaN, mass_text: "?" }]} />);
  const segments = container.querySelectorAll<HTMLElement>(".mass-bar > span");
  expect(segments).toHaveLength(9);
  expect(segments[8]!.style.backgroundColor).toContain("var(--chart-1)");
  expect(screen.getByText("?")).toBeInTheDocument();
});

test("segments differ by pattern as well as colour, and each list swatch repeats its segment's pattern", () => {
  const many: MassItem[] = Array.from({ length: 8 }, (_, i) => ({ item: `i${i}`, label: `L${i}`, mass_kg: 1, mass_text: `${i}` }));
  const { container } = render(<MassBudgetChart items={many} title="Mass budget" />);
  const segments = [...container.querySelectorAll(".mass-bar > span")].map((e) => e.className);
  const swatches = [...container.querySelectorAll(".swatch")].map((e) => e.className);
  expect(new Set(segments).size).toBe(8);
  expect(swatches.map((c) => c.replace("swatch ", ""))).toEqual(segments);
});

test("an empty mass budget renders without throwing", () => {
  const { container } = render(<MassBudgetChart items={[]} title="Mass budget" />);
  expect(container.querySelectorAll(".mass-bar > span")).toHaveLength(0);
});

test("cost bars are relative to the largest group; an unpriced group has no bar", () => {
  const { container } = render(<CostByGroupChart groups={COSTS} title="Cost by group" />);
  expect(within(screen.getByRole("figure")).getByText("Cost by group").tagName).toBe("FIGCAPTION");
  const items = within(screen.getByRole("list", { name: "Cost by group" })).getAllByRole("listitem");
  expect(items).toHaveLength(3);
  expect(within(items[0]!).getByText("$120 to $150")).toBeInTheDocument();
  const bars = container.querySelectorAll<HTMLElement>(".cost-bar");
  expect(bars).toHaveLength(2);
  expect(bars[0]!.style.width).toBe("100%");
  expect(bars[1]!.style.width).toBe("50%");
  expect(items[2]!.querySelector(".cost-bar")).toBeNull();
  expect(within(items[2]!).getByText("not priced")).toBeInTheDocument();
});

test("cost groups with nothing priced, or none at all, render without bars", () => {
  const unpriced = COSTS.map((g) => ({ ...g, priced_high_usd: null }));
  const first = render(<CostByGroupChart groups={unpriced} title="Cost by group" />);
  expect(first.container.querySelectorAll(".cost-bar")).toHaveLength(0);
  first.unmount();
  const { container } = render(<CostByGroupChart groups={[]} title="Cost by group" />);
  expect(container.querySelectorAll(".cost-bar")).toHaveLength(0);
});

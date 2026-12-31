import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { expect, test, vi } from "vitest";
import { asRunDetail } from "../api/runDetailGuards";
import { RUN_DETAIL, rawRunDetail } from "../test/fixtures";
import { GATE_STATUS_WORDS, gateStatusWord } from "./GatesPanel";
import { OverviewPanel } from "./OverviewPanel";
import {
  NO_COST_TEXT, NO_GATES_TEXT, NO_MASS_TEXT,
  FLIGHT_NOT_RUN_TEXT, MORE_RESULTS, NO_VIEWER_TEXT, SIZING_NOT_RUN_TEXT, TECHNICAL_DETAIL,
} from "./resultsCopy";
import { stagesSummaryText } from "./StagesList";
import { VERDICT_TONES } from "./VerdictBlock";

const unmounted = vi.fn();

vi.mock("./LazyAircraftView", async () => {
  const { useEffect } = await import("react");
  return {
    LazyAircraftView: ({ sceneUrl }: { sceneUrl: string }) => {
      useEffect(() => () => { unmounted(sceneUrl); }, [sceneUrl]);
      return <p data-testid="three-d">{sceneUrl}</p>;
    },
  };
});

function show(detail = RUN_DETAIL) {
  return render(<OverviewPanel detail={detail} missionName="Demo" onOpenFiles={vi.fn()} />);
}

test("the verdict, its tone in words, bullets, fixes and technical detail", async () => {
  const raw = rawRunDetail();
  raw.summary.verdict = { ...raw.summary.verdict, kind: "does_not_close", label: "Does not close",
    fixes: ["Lengthen the wing"], technical: ["Static margin 8 %"] };
  raw.texts.experimental_banner = "Experimental result";
  raw.texts.warnings = ["Payload draws 25 W"];
  show(asRunDetail(raw));
  expect(screen.getByText("Experimental result")).toBeInTheDocument();
  expect(screen.getByText("Does not close")).toHaveClass("tone-bad");
  expect(screen.getByText(raw.summary.verdict.sentence)).toBeInTheDocument();
  expect(screen.getByText("Endurance 2.1 h against 2.0 h asked")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Closest fixes" })).toBeInTheDocument();
  expect(screen.getByText("Lengthen the wing")).toBeInTheDocument();
  const detail = screen.getByText(TECHNICAL_DETAIL).closest("details");
  expect(detail).not.toHaveAttribute("open");
  expect(screen.getByRole("heading", { name: "Warnings" })).toBeInTheDocument();
  expect(screen.getByText("Payload draws 25 W")).toBeInTheDocument();
});

test("fixes_note stands in when there are no fixes", () => {
  const raw = rawRunDetail();
  raw.summary.verdict = { ...raw.summary.verdict, fixes: [], fixes_note: "No single change closes it." };
  show(asRunDetail(raw));
  expect(screen.getByText("No single change closes it.")).toBeInTheDocument();
});

test("an unknown verdict kind reads neutral with its label", () => {
  const raw = rawRunDetail();
  raw.summary.verdict = { ...raw.summary.verdict, kind: "brand_new_kind", label: "Brand new" };
  show(asRunDetail(raw));
  expect(screen.getByText("Brand new")).toHaveClass("tone-neutral");
  expect(VERDICT_TONES.works).toBe("good");
  expect(VERDICT_TONES.flight_test_failed).toBe("warn");
  expect(VERDICT_TONES.kit_not_ready).toBe("warn");
  expect(VERDICT_TONES.error).toBe("bad");
  expect(VERDICT_TONES.needs_info).toBe("neutral");
});

test("KPI tiles show the server's strings in order", () => {
  show();
  const strip = screen.getByLabelText("Key numbers");
  const terms = within(strip).getAllByRole("term").map((t) => t.textContent);
  expect(terms).toEqual(RUN_DETAIL.summary?.kpis.map((k) => k.label));
  expect(within(strip).getByText("4.55 kg")).toBeInTheDocument();
  expect(within(strip).getByText("as built 4.60 kg")).toBeInTheDocument();
});

test("each gate shows its status in words, its title and its plain sentence", () => {
  show();
  const panel = screen.getByRole("heading", { name: "Design checks" }).parentElement as HTMLElement;
  expect(within(panel).getByText("Static margin")).toBeInTheDocument();
  expect(within(panel).getByText("The aircraft is stable in pitch.")).toBeInTheDocument();
  expect(within(panel).getAllByText("Passed").length).toBe(5);
  expect(within(panel).getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  expect(panel.querySelector("img")).toBeNull();
  expect(GATE_STATUS_WORDS).toEqual({ pass: "Passed", fail: "Failed", "not gated": "Not applicable" });
  expect(gateStatusWord("fail")).toBe("Failed");
  expect(gateStatusWord("odd")).toBe("odd");
});

test("the 3D view is the built-in one, given the scene URL", () => {
  const { container } = show();
  expect(screen.getByTestId("three-d")).toHaveTextContent("/api/runs/20261219T101500Z-g1-demo/scene");
  expect(container.querySelector("iframe")).toBeNull();
});

test("the flight, mass and cost panels draw from the run and the figures are named", () => {
  show();
  // The folded stage list has a card with the same title, so the panel is found as a region.
  const flight = screen.getByRole("region", { name: "Simulated flight test" });
  expect(within(flight).getByText("Passed on attempt 2 of 2")).toBeInTheDocument();
  expect(screen.getByText("Roll")).toBeInTheDocument();
  expect(screen.getByText("Pitch")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Mass budget" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Cost by group" })).toBeInTheDocument();
  expect(screen.getByText("One aircraft, retail USD, excluding shipping and tax.")).toBeInTheDocument();
});

test("asked and got, the checks line and the assumptions", () => {
  show();
  expect(screen.getByRole("heading", { name: "What you asked for and what you got" })).toBeInTheDocument();
  expect(screen.getByText("Range")).toBeInTheDocument();
  expect(screen.getAllByText("Checks: 5 passed · simulated flight: passed")).toHaveLength(1);
  expect(screen.getByText("Custom payload (1 kg, 15 W)")).toBeInTheDocument();
  expect(screen.getByText("Assumptions used: defaults")).toBeInTheDocument();
  const folded = screen.getByText("Assumptions made while reading the request").closest("details");
  expect(folded).not.toHaveAttribute("open");
  expect(within(folded as HTMLElement).getByText("Cruise altitude 120 m")).toBeInTheDocument();
});

test("a quick run's overview has no 3D, flight or cost panels and says why", () => {
  const raw = rawRunDetail();
  raw.scene_url = null; raw.charts.flight_trace = null; raw.charts.cost_by_group = null; delete raw.tables.fcs;
  raw.stages = raw.stages.filter((card: { stage: string }) => card.stage !== "flight");
  render(<OverviewPanel detail={asRunDetail(raw)} missionName="Demo" onOpenFiles={vi.fn()} />);
  expect(screen.getByText(NO_VIEWER_TEXT)).toBeInTheDocument();
  expect(screen.getByText(FLIGHT_NOT_RUN_TEXT)).toBeInTheDocument();
  expect(screen.getByText(NO_COST_TEXT)).toBeInTheDocument();
  expect(screen.queryByTestId("three-d")).toBeNull();
});

test("a run with no summary says sizing did not produce a design", () => {
  const raw = rawRunDetail();
  raw.summary = null;
  show(asRunDetail(raw));
  expect(screen.getByText(SIZING_NOT_RUN_TEXT)).toBeInTheDocument();
});

test("stages fold away and list every critic pass, failures in words", async () => {
  show();
  const summary = screen.getByText(stagesSummaryText(RUN_DETAIL.stages.length));
  const folded = summary.closest("details") as HTMLElement;
  expect(folded).not.toHaveAttribute("open");
  expect(within(folded).getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(
    RUN_DETAIL.stages.map((s) => s.title));
  expect(within(folded).getByText("Did not pass")).toBeInTheDocument();
  expect(stagesSummaryText(7)).toBe("How the design was reached (7 stages)");
});

test("unknown tables appear under More results; known ones do not", () => {
  const raw = rawRunDetail();
  raw.tables.rotor_wash = { columns: ["Item", "Value"], rows: [["Downwash", "4 m/s"]] };
  show(asRunDetail(raw));
  const more = screen.getByRole("heading", { name: MORE_RESULTS }).parentElement as HTMLElement;
  expect(within(more).getByRole("region", { name: "rotor wash" })).toBeInTheDocument();
  expect(within(more).getAllByRole("region")).toHaveLength(1);
});

test("with no unknown tables there is no More results heading", () => {
  show();
  expect(screen.queryByRole("heading", { name: MORE_RESULTS })).toBeNull();
});

test("the gust branch's structure and gust_flight tables are placed by Task 14, not listed as extra", () => {
  const raw = rawRunDetail();
  raw.tables.structure = { columns: ["A"], rows: [["1"]] };
  raw.tables.gust_flight = { columns: ["A"], rows: [["1"]] };
  show(asRunDetail(raw));
  expect(screen.queryByRole("heading", { name: MORE_RESULTS })).toBeNull();
});

test("hiding the overview unmounts the 3D view", async () => {
  unmounted.mockClear();
  function Host() {
    const [isOpen, setIsOpen] = useState(true);
    return (
      <>
        <button type="button" onClick={() => setIsOpen(false)}>New design</button>
        {isOpen && <OverviewPanel detail={RUN_DETAIL} missionName="Demo" onOpenFiles={vi.fn()} />}
      </>
    );
  }
  render(<Host />);
  expect(screen.getByTestId("three-d")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "New design" }));
  expect(screen.queryByTestId("three-d")).toBeNull();
  expect(unmounted).toHaveBeenCalledWith("/api/runs/20261219T101500Z-g1-demo/scene");
});

test("a run with no tiles and no stages draws neither", () => {
  const raw = rawRunDetail();
  raw.summary.kpis = []; raw.stages = [];
  show(asRunDetail(raw));
  expect(screen.queryByLabelText("Key numbers")).toBeNull();
  expect(screen.queryByText(/How the design was reached/)).toBeNull();
});

test("a new scene URL unmounts the old view first", () => {
  unmounted.mockClear();
  const { rerender } = show();
  const raw = rawRunDetail();
  raw.scene_url = "/api/runs/other/scene";
  rerender(<OverviewPanel detail={asRunDetail(raw)} missionName="Demo" onOpenFiles={vi.fn()} />);
  expect(unmounted).toHaveBeenCalledWith("/api/runs/20261219T101500Z-g1-demo/scene");
  expect(screen.getByTestId("three-d")).toHaveTextContent("/api/runs/other/scene");
});

test("a failed run with no summary still shows its banner, warnings, stages and extra tables", () => {
  const raw = rawRunDetail();
  raw.summary = null;
  raw.texts.experimental_banner = "Experimental result";
  raw.texts.warnings = ["Sizing stopped early"];
  raw.tables.rotor_wash = { columns: ["Item"], rows: [["x"]] };
  show(asRunDetail(raw));
  expect(screen.getByText(SIZING_NOT_RUN_TEXT)).toBeInTheDocument();
  expect(screen.getByText("Experimental result")).toBeInTheDocument();
  expect(screen.getByText("Sizing stopped early")).toBeInTheDocument();
  expect(screen.getByText(stagesSummaryText(RUN_DETAIL.stages.length))).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "rotor wash" })).toBeInTheDocument();
});

test("empty mass and cost data say so in words", () => {
  const raw = rawRunDetail();
  raw.charts.mass_budget = null; raw.charts.cost_by_group = [];
  show(asRunDetail(raw));
  expect(screen.getByText(NO_MASS_TEXT)).toBeInTheDocument();
  expect(screen.getByText(NO_COST_TEXT)).toBeInTheDocument();
});

test("a flight card without a trace or table still counts as a run and shows its headline", () => {
  const raw = rawRunDetail();
  raw.charts.flight_trace = null; delete raw.tables.fcs;
  show(asRunDetail(raw));
  const flight = screen.getByRole("region", { name: "Simulated flight test" });
  expect(within(flight).getByText("Passed on attempt 2 of 2")).toBeInTheDocument();
  expect(screen.queryByText(FLIGHT_NOT_RUN_TEXT)).toBeNull();
});

test("an empty gates list says no detail was recorded", () => {
  const raw = rawRunDetail();
  raw.summary.gates = [];
  show(asRunDetail(raw));
  expect(screen.getByText(NO_GATES_TEXT)).toBeInTheDocument();
});

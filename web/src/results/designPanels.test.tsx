import { render, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { asRunDetail } from "../api/runDetailGuards";
import type { RunDetail } from "../api/types";
import { RUN_DETAIL, rawRunDetail } from "../test/fixtures";
import {
  AeroCadPanel, ComponentsPanel, CriticPanel, FlightTestPanel, SizingPanel, ViewerPanel, type PanelProps,
} from "./designPanels";
import {
  AERO_NOT_RUN_TEXT, BOM_CAPTION, NO_CRITIC_GATES_TEXT, NO_CRITIC_ITERATIONS_TEXT, PARTS_NOT_PRICED_TEXT, COST_DETAIL_SUMMARY, FLIGHT_NOT_RUN_TEXT, NO_VIEWER_TEXT, PARTS_NOT_RUN_TEXT,
  SIZING_NOT_RUN_TEXT, VIEWER_CAPTION, VIEWER_DOWNLOAD_LABEL,
} from "./resultsCopy";

const unmounted = vi.fn();

vi.mock("./LazyAircraftView", async () => {
  const { useEffect } = await import("react");
  return {
    LazyAircraftView: ({ sceneUrl, size }: { sceneUrl: string; size: string }) => {
      useEffect(() => () => { unmounted(sceneUrl); }, [sceneUrl]);
      return <p data-testid="three-d">{`${sceneUrl} ${size}`}</p>;
    },
  };
});

function bare(mutate: (raw: ReturnType<typeof rawRunDetail>) => void): RunDetail {
  const raw = rawRunDetail();
  mutate(raw);
  return asRunDetail(raw);
}

function emptyDetail(): RunDetail {
  return bare((raw) => {
    raw.tables = {};
    raw.charts = { flight_trace: null, mass_budget: null, cost_by_group: null };
    raw.stages = [];
    raw.summary.gates = [];
    raw.scene_url = null;
    raw.viewer_download_url = null;
    raw.texts = { ...raw.texts, kit_summary: null, cost_footnote: null, rc_loss: null, critic_note: null,
      cost_warnings: [], avionics_notes: null };
  });
}

function show(Panel: (props: PanelProps) => React.JSX.Element, detail: RunDetail = RUN_DETAIL) {
  return render(<Panel detail={detail} missionName="Demo" onOpenFiles={vi.fn()} />);
}

function headings(): string[] {
  return screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent ?? "");
}

test("each design tab shows the server tables under their headings", () => {
  const { unmount } = show(SizingPanel);
  expect(headings()).toEqual(expect.arrayContaining(["Mission phases", "Propulsion match"]));
  expect(screen.getAllByRole("table").length).toBe(3);
  unmount();
  const parts = show(ComponentsPanel);
  expect(headings()).toEqual(expect.arrayContaining(
    ["Parts", "Cost estimate", "Avionics and electrical", "Avionics notes", "Link budget", "Power budget", "Wiring and pod"]));
  expect(screen.getByText(BOM_CAPTION)).toBeInTheDocument();
  expect(screen.getByText("On loss of the radio link the aircraft returns to launch.")).toBeInTheDocument();
  expect(screen.getByText(COST_DETAIL_SUMMARY).closest("details")).not.toHaveAttribute("open");
  expect(screen.getByText("One aircraft, retail USD, excluding shipping and tax.")).toBeInTheDocument();
  parts.unmount();
  show(AeroCadPanel);
  expect(headings()).toEqual(expect.arrayContaining(["Aerodynamics (VSPAERO)", "CAD, mass properties and packaging"]));
  expect(screen.getByText("42 parts, 4.3 kg, 5 sheets")).toBeInTheDocument();
});

test.each<[string, (p: PanelProps) => React.JSX.Element, string]>([
  ["sizing", SizingPanel, SIZING_NOT_RUN_TEXT], ["bom", ComponentsPanel, PARTS_NOT_RUN_TEXT],
  ["aero+cad", AeroCadPanel, AERO_NOT_RUN_TEXT], ["scene", ViewerPanel, NO_VIEWER_TEXT],
  ["fcs", FlightTestPanel, FLIGHT_NOT_RUN_TEXT],
])("a tab whose stage did not run says why (%s)", (_name, Panel, text) => {
  show(Panel, emptyDetail());
  expect(screen.getByText(text)).toBeInTheDocument();
});

test("the 3D tab offers viewer.html for download beside the built-in view", () => {
  show(ViewerPanel);
  expect(screen.getByTestId("three-d")).toHaveTextContent("tall");
  expect(screen.getByRole("button", { name: VIEWER_DOWNLOAD_LABEL })).toBeInTheDocument();
  expect(screen.getByText(VIEWER_CAPTION)).toBeInTheDocument();
});

test("no download button while the run is active, and leaving the tab unmounts the view", () => {
  const detail = bare((raw) => { raw.viewer_download_url = null; });
  const { unmount } = show(ViewerPanel, detail);
  expect(screen.queryByRole("button", { name: VIEWER_DOWNLOAD_LABEL })).toBeNull();
  unmount();
  expect(unmounted).toHaveBeenCalledWith(detail.scene_url);
});

test("the gust keys render by name when present and are absent otherwise", () => {
  const gust = bare((raw) => {
    raw.tables = { ...raw.tables, structure: { columns: ["Item", "Value"], rows: [["Wing bending", "1.2 g"]] },
      gust_flight: { columns: ["Case", "Peak"], rows: [["Crosswind 5 m/s", "12 deg"]] } };
    raw.texts = { ...raw.texts, structure_estimates: ["Spar estimate is a characterisation"],
      gust_characterisation: "Characterisation, not a limit." };
  });
  const aero = show(AeroCadPanel, gust);
  expect(screen.getByRole("heading", { name: "Gust loads and flutter" })).toBeInTheDocument();
  expect(screen.getByText("Wing bending")).toBeInTheDocument();
  expect(screen.getByText("Spar estimate is a characterisation")).toBeInTheDocument();
  aero.unmount();
  show(FlightTestPanel, gust);
  expect(screen.getByRole("heading", { name: "Gust and crosswind cases (AUTO leg)" })).toBeInTheDocument();
  expect(screen.getByText("Crosswind 5 m/s")).toBeInTheDocument();
  expect(screen.getByText("Characterisation, not a limit.")).toBeInTheDocument();
});

test("without the gust keys there is no gust heading", () => {
  show(AeroCadPanel);
  expect(screen.queryByRole("heading", { name: "Gust loads and flutter" })).toBeNull();
});

test("the aero tab renders aero alone when there is no CAD", () => {
  const detail = bare((raw) => { delete raw.tables.cad; raw.texts.kit_summary = null; });
  show(AeroCadPanel, detail);
  expect(screen.getByRole("heading", { name: "Aerodynamics (VSPAERO)" })).toBeInTheDocument();
  expect(screen.queryByText(AERO_NOT_RUN_TEXT)).toBeNull();
});

test("without a cost estimate the parts cost line says it was not priced", () => {
  const detail = bare((raw) => {
    delete raw.tables.cost_summary;
    delete raw.tables.cost_detail;
    raw.summary.parts_cost = "$412";
  });
  show(ComponentsPanel, detail);
  expect(screen.getByText(PARTS_NOT_PRICED_TEXT)).toBeInTheDocument();
  expect(screen.getByText(/\$412/)).toBeInTheDocument();
});

test("the flight tab shows the charts, the card headline, and the caption", () => {
  show(FlightTestPanel);
  expect(screen.getByText("Roll")).toBeInTheDocument();
  expect(screen.getByText("Pitch")).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Flight control settings" })).toBeInTheDocument();
});

test("the critic tab lists every gate sentence and every critic pass", () => {
  show(CriticPanel);
  for (const gate of RUN_DETAIL.summary?.gates ?? []) {
    expect(screen.getByText(gate.sentence)).toBeInTheDocument();
  }
  expect(screen.getByRole("heading", { name: "Critic iterations" })).toBeInTheDocument();
  const passes = RUN_DETAIL.tables.critic_iterations ?? { rows: [] };
  const region = screen.getByRole("region", { name: "Critic iterations table" });
  expect(within(region).getAllByRole("row")).toHaveLength(passes.rows.length + 1);
  expect(screen.getByText("Critic: bounded rule-table steps are applied.")).toBeInTheDocument();
});

test("the critic tab says why it is empty", () => {
  show(CriticPanel, emptyDetail());
  expect(screen.getByRole("heading", { name: "Final critic gates" })).toBeInTheDocument();
  expect(screen.getByText(NO_CRITIC_GATES_TEXT)).toBeInTheDocument();
  expect(screen.getByText(NO_CRITIC_ITERATIONS_TEXT)).toBeInTheDocument();
});

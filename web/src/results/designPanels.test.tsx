import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, expect, test, vi } from "vitest";
import { ResultsTabs, type ResultsTabId } from "./ResultsTabs";
import { asRunDetail } from "../api/runDetailGuards";
import type { RunDetail } from "../api/types";
import { fakeFetch } from "../test/fakeFetch";
import { RUN_DETAIL, rawRunDetail } from "../test/fixtures";
import {
  AeroCadPanel, ComponentsPanel, CriticPanel, FlightTestPanel, SizingPanel, ViewerPanel, type PanelProps,
} from "./designPanels";
import { WithDownloads } from "../test/withDownloads";
import {
  AERO_NOT_RUN_TEXT, BOM_CAPTION, CHARACTERISATION_TEXT, NO_AERO_TEXT, NO_CAD_TEXT, NO_FCS_TEXT, NO_PHASES_TEXT,
  NO_PROPULSION_TEXT, NO_TRACES_TEXT, FLIGHT_CAPTION, NO_CRITIC_GATES_TEXT, NO_CRITIC_ITERATIONS_TEXT, PARTS_NOT_PRICED_TEXT, COST_DETAIL_SUMMARY, FLIGHT_NOT_RUN_TEXT, NO_VIEWER_TEXT, PARTS_NOT_RUN_TEXT,
  SIZING_NOT_RUN_TEXT, VIEWER_CAPTION, VIEWER_DOWNLOAD_LABEL,
} from "./resultsCopy";

const unmounted = vi.fn();

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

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
      cost_warnings: [], avionics_notes: null, structure_estimates: null, gust_characterisation: null };
  });
}

function show(Panel: (props: PanelProps) => React.JSX.Element, detail: RunDetail = RUN_DETAIL) {
  return render(<WithDownloads>{(downloads) => <Panel detail={detail} missionName="Demo" onOpenFiles={vi.fn()} downloads={downloads} />}</WithDownloads>);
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
    ["Parts", "Cost estimate", "Avionics and electrical"]));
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

test("the viewer.html button saves the file, and a failure is said in words", async () => {
  const user = userEvent.setup();
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:fake", revokeObjectURL: vi.fn() }));
  const url = RUN_DETAIL.viewer_download_url!;
  fakeFetch({ [`GET ${url}`]: { response: () => new Response("<html>") } });
  const first = show(ViewerPanel);
  await user.click(screen.getByRole("button", { name: VIEWER_DOWNLOAD_LABEL }));
  await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
  first.unmount();
  fakeFetch({ [`GET ${url}`]: { status: 404, json: { error: "not_found", message: "No viewer.", field_errors: [] } } });
  show(ViewerPanel);
  await user.click(screen.getByRole("button", { name: VIEWER_DOWNLOAD_LABEL }));
  expect(await screen.findByText("Could not download viewer.html: No viewer.", { selector: ".download-failed" })).toBeInTheDocument();
  expect(click).toHaveBeenCalledTimes(1);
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
  const detail = bare((raw) => {
    delete raw.tables.structure;
    delete raw.tables.gust_flight;
    raw.texts.structure_estimates = null;
    raw.texts.gust_characterisation = null;
  });
  show(AeroCadPanel, detail);
  expect(screen.queryByRole("heading", { name: "Gust loads and flutter" })).toBeNull();
});

test("the fixture run's gust tables show on the aero tab (the server's own rows, gust-flutter merge)", () => {
  show(AeroCadPanel);
  expect(screen.getByRole("heading", { name: "Gust loads and flutter" })).toBeInTheDocument();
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
  expect(screen.getByRole("region", { name: "Flight control settings table" })).toBeInTheDocument();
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

test("the critic tab treats the server's empty tables (zero rows) as absent and says why", () => {
  const detail = bare((raw) => {
    raw.summary.gates = [];
    raw.tables.gates = { columns: [], rows: [] };
    raw.tables.critic_iterations = { columns: ["Pass", "Failed gates", "Changes"], rows: [] };
  });
  show(CriticPanel, detail);
  expect(screen.getByText(NO_CRITIC_GATES_TEXT)).toBeInTheDocument();
  expect(screen.getByText(NO_CRITIC_ITERATIONS_TEXT)).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Critic gates table" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Critic iterations table" })).toBeNull();
});

test("a missing expected section gets a one-line note (cad, aero, phases, propulsion, traces, fcs)", () => {
  const noAero = show(AeroCadPanel, bare((raw) => { delete raw.tables.aero; }));
  expect(screen.getByText(NO_AERO_TEXT)).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "CAD, mass properties and packaging" })).toBeInTheDocument();
  noAero.unmount();
  const noCad = show(AeroCadPanel, bare((raw) => { delete raw.tables.cad; raw.texts.kit_summary = null; }));
  expect(screen.getByText(NO_CAD_TEXT)).toBeInTheDocument();
  noCad.unmount();
  const noSizing = show(SizingPanel, bare((raw) => { delete raw.tables.phases; delete raw.tables.propulsion; }));
  expect(screen.getByText(NO_PHASES_TEXT)).toBeInTheDocument();
  expect(screen.getByText(NO_PROPULSION_TEXT)).toBeInTheDocument();
  noSizing.unmount();
  const noTraces = show(FlightTestPanel, bare((raw) => { raw.charts.flight_trace = null; }));
  expect(screen.getByText(NO_TRACES_TEXT)).toBeInTheDocument();
  noTraces.unmount();
  show(FlightTestPanel, bare((raw) => { delete raw.tables.fcs; }));
  expect(screen.getByText(NO_FCS_TEXT)).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Flight control" })).toBeNull();
  expect(screen.queryByText(FLIGHT_CAPTION)).toBeNull();
});

test.each<[string, (p: PanelProps) => React.JSX.Element]>([
  ["sizing", SizingPanel], ["components", ComponentsPanel], ["aero", AeroCadPanel],
  ["flight", FlightTestPanel], ["critic", CriticPanel],
])("no two named regions or lists share a name on the %s tab", (_name, Panel) => {
  const detail = bare((raw) => {
    raw.tables = { ...raw.tables, structure: { columns: ["A"], rows: [["x"]] }, gust_flight: { columns: ["A"], rows: [["y"]] } };
    raw.texts = { ...raw.texts, structure_estimates: ["e"], gust_characterisation: "g" };
  });
  show(Panel, detail);
  const names = [...screen.queryAllByRole("region"), ...screen.queryAllByRole("list")]
    .map((el) => el.getAttribute("aria-label") ?? el.getAttribute("aria-labelledby") ?? "")
    .filter((n) => n !== "");
  const labelled = [...screen.queryAllByRole("region"), ...screen.queryAllByRole("list")]
    .map((el) => el.getAttribute("aria-label") ?? document.getElementById(el.getAttribute("aria-labelledby") ?? "")?.textContent ?? "")
    .filter((n) => n !== "");
  expect(names.length).toBeGreaterThan(0);
  expect(new Set(labelled).size).toBe(labelled.length);
});

test("avionics sub-sections are h4 under the h3", () => {
  show(ComponentsPanel);
  expect(screen.getByRole("heading", { level: 3, name: "Avionics and electrical" })).toBeInTheDocument();
  for (const name of ["Avionics notes", "Link budget", "Power budget", "Wiring and pod"]) {
    expect(screen.getByRole("heading", { level: 4, name })).toBeInTheDocument();
  }
});

test("the critic tab lists the checks under Final critic gates alone, each gate once", () => {
  show(CriticPanel);
  const section = screen.getByRole("region", { name: "Final critic gates" });
  expect(within(section).queryByRole("heading", { name: "Design checks" })).toBeNull();
  expect(within(section).getAllByRole("heading")).toHaveLength(1);
  expect(within(section).getByText(RUN_DETAIL.summary?.checks ?? "missing")).toBeInTheDocument();
  for (const gate of RUN_DETAIL.summary?.gates ?? []) {
    expect(screen.getAllByText(gate.sentence)).toHaveLength(1);
  }
});

test("gust tables carry the characterisation label, even without the server text", () => {
  show(AeroCadPanel, bare((raw) => {
    raw.tables = { ...raw.tables, structure: { columns: ["A"], rows: [["x"]] } };
  }));
  expect(screen.getByText(CHARACTERISATION_TEXT)).toBeInTheDocument();
});

test("the viewer.html button shows even when there is no scene", () => {
  show(ViewerPanel, bare((raw) => { raw.scene_url = null; }));
  expect(screen.getByText(NO_VIEWER_TEXT)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: VIEWER_DOWNLOAD_LABEL })).toBeInTheDocument();
});

test("switching tabs through ResultsTabs disposes the 3D view", async () => {
  unmounted.mockClear();
  const user = userEvent.setup();
  function Harness() {
    const [active, setActive] = useState<ResultsTabId>("viewer");
    return (
      <ResultsTabs active={active} onSelect={setActive}
        renderPanel={(id) => (id === "viewer"
          ? <WithDownloads>{(downloads) => <ViewerPanel detail={RUN_DETAIL} missionName="Demo" onOpenFiles={vi.fn()} downloads={downloads} />}</WithDownloads> : <p>sizing</p>)} />
    );
  }
  render(<Harness />);
  expect(screen.getByTestId("three-d")).toBeInTheDocument();
  await user.click(screen.getByRole("tab", { name: "Sizing" }));
  expect(screen.queryByTestId("three-d")).toBeNull();
  expect(unmounted).toHaveBeenCalledWith(RUN_DETAIL.scene_url);
});

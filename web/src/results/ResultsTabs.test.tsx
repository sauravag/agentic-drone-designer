import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { expect, test } from "vitest";
import { RESULTS_TABS, ResultsTabs, type ResultsTabId } from "./ResultsTabs";

function Harness() {
  const [active, setActive] = useState<ResultsTabId>("overview");
  return <ResultsTabs active={active} onSelect={setActive} renderPanel={(id) => <p>{`Panel ${id}`}</p>} />;
}

test("the tabs are the nine, in order, in a labelled tablist", () => {
  render(<Harness />);
  expect(screen.getByRole("tablist", { name: "Results" })).toBeInTheDocument();
  expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(
    ["Overview", "Sizing", "Components", "Aero & CAD", "3D", "Flight test", "Critic", "Report", "Files"]);
  expect(RESULTS_TABS).toHaveLength(9);
});

test("tabs follow the WAI-ARIA pattern with manual activation", async () => {
  const user = userEvent.setup();
  render(<Harness />);
  const overview = screen.getByRole("tab", { name: "Overview" });
  overview.focus();
  await user.keyboard("{ArrowRight}");
  expect(screen.getByRole("tab", { name: "Sizing" })).toHaveFocus();
  expect(overview).toHaveAttribute("aria-selected", "true");
  expect(screen.getByText("Panel overview")).toBeInTheDocument();
  await user.keyboard("{Enter}");
  expect(screen.getAllByRole("tabpanel")).toHaveLength(1);
  expect(screen.getByText("Panel sizing")).toBeInTheDocument();
  expect(screen.queryByText("Panel overview")).toBeNull();
  await user.keyboard("{End}{ArrowRight}");
  expect(overview).toHaveFocus();
  await user.keyboard("{ArrowLeft}");
  expect(screen.getByRole("tab", { name: "Files" })).toHaveFocus();
  await user.keyboard("{Home}");
  expect(overview).toHaveFocus();
  expect(screen.getByText("Panel sizing")).toBeInTheDocument();
});

test("Space selects, and only the focused tab is in the tab order", async () => {
  const user = userEvent.setup();
  render(<Harness />);
  screen.getByRole("tab", { name: "Overview" }).focus();
  await user.keyboard("{ArrowRight}{ArrowRight}");
  expect(screen.getByRole("tab", { name: "Components" })).toHaveAttribute("tabindex", "0");
  expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("tabindex", "-1");
  await user.keyboard(" ");
  expect(screen.getByRole("tab", { name: "Components" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByText("Panel components")).toBeInTheDocument();
});

test("the panel is labelled by its tab, focusable, and the tab controls it", async () => {
  const user = userEvent.setup();
  render(<Harness />);
  await user.click(screen.getByRole("tab", { name: "Critic" }));
  const tab = screen.getByRole("tab", { name: "Critic" });
  const panel = screen.getByRole("tabpanel", { name: "Critic" });
  expect(panel).toHaveAttribute("tabindex", "0");
  expect(panel.id).toBe(tab.getAttribute("aria-controls"));
  expect(panel.getAttribute("aria-labelledby")).toBe(tab.id);
  // Only the selected tab names a panel: the others' panels are not in the DOM, so they must not point at nothing.
  const others = screen.getAllByRole("tab").filter((t) => t !== tab);
  for (const other of others) expect(other).not.toHaveAttribute("aria-controls");
});

test("an external change of the active tab moves the tab stop with it", () => {
  const { rerender } = render(<ResultsTabs active="overview" onSelect={() => undefined} renderPanel={() => null} />);
  rerender(<ResultsTabs active="critic" onSelect={() => undefined} renderPanel={() => null} />);
  expect(screen.getByRole("tab", { name: "Critic" })).toHaveAttribute("tabindex", "0");
  expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("tabindex", "-1");
});

test("leaving the tablist puts the tab stop back on the selected tab", async () => {
  const user = userEvent.setup();
  render(<><Harness /><button type="button">After</button></>);
  screen.getByRole("tab", { name: "Overview" }).focus();
  await user.keyboard("{ArrowRight}{ArrowRight}");
  await user.tab();
  await user.tab({ shift: true });
  expect(screen.getByRole("tab", { name: "Overview" })).toHaveFocus();
});

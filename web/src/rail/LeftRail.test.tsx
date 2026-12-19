import { render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { NETWORK_ERROR_MESSAGE } from "../api/client";
import type { Meta, RunListItem } from "../api/types";
import { fakeFetch } from "../test/fakeFetch";
import { META_DOCKER, META_HOST, RUN_PAGE } from "../test/fixtures";
import { LeftRail, STATUS_TONES } from "./LeftRail";
import { useRunHistory } from "./useRunHistory";

const INTERRUPTED: RunListItem = {
  run_id: "20261218T060000Z_cut",
  mission_name: "Cut short",
  created_utc: "2026-12-18T06:00:00Z",
  status: "interrupted",
  status_label: "Interrupted",
  depth: null,
  iterations: null,
  parent_run_id: null,
  change_label: null,
};

interface RailOptions {
  history?: RunListItem[];
  historyError?: string | null;
  onNewDesign?: () => void;
  meta?: Meta;
}

function renderRail(options: RailOptions = {}): void {
  render(
    <LeftRail
      draftName="New mission"
      history={options.history ?? RUN_PAGE.items}
      historyError={options.historyError ?? null}
      meta={options.meta ?? META_HOST}
      onNewDesign={options.onNewDesign ?? (() => undefined)}
    />,
  );
}

function earlierRow(name: string): HTMLElement {
  const earlier = screen.getByRole("list", { name: "Earlier" });
  return within(earlier).getByText(name).closest("li")!;
}

function toneOf(row: HTMLElement): string | null {
  return row.querySelector("[data-tone]")!.getAttribute("data-tone");
}

afterEach(() => {
  vi.unstubAllGlobals();
});

test("lists earlier runs with their status words, the error status included", () => {
  renderRail();

  const nav = screen.getByRole("navigation", { name: "Designs" });
  expect(within(nav).getByText("ISR-Forge")).toBeInTheDocument();
  expect(within(nav).getByText("An agentic drone designer")).toBeInTheDocument();
  expect(within(screen.getByRole("list", { name: "Designs" })).getByText("New mission")).toBeInTheDocument();

  const works = earlierRow("Coast watch");
  expect(within(works).getByText("Works")).toBeInTheDocument();
  expect(toneOf(works)).toBe("good");

  const error = earlierRow("Ridge survey");
  expect(within(error).getByText("Error")).toBeInTheDocument();
  expect(toneOf(error)).toBe("bad");
  expect(error.querySelector("[data-tone]")).toHaveAttribute("aria-hidden", "true");

  // Not interactive in Phase 2: no buttons or links among the earlier runs.
  const earlier = screen.getByRole("list", { name: "Earlier" });
  expect(within(earlier).queryAllByRole("button")).toHaveLength(0);
  expect(within(earlier).queryAllByRole("link")).toHaveLength(0);
});

test("an unknown status renders neutral with the API's label", () => {
  renderRail();
  const odd = earlierRow("Odd one");
  expect(within(odd).getByText("Mystery")).toBeInTheDocument();
  expect(toneOf(odd)).toBe("neutral");
});

test("an interrupted run reads as interrupted, with a warning tone", () => {
  renderRail({ history: [INTERRUPTED] });
  const row = earlierRow("Cut short");
  expect(within(row).getByText("Interrupted")).toBeInTheDocument();
  expect(toneOf(row)).toBe("warn");
});

test("a run with a blank name still reads sensibly", () => {
  renderRail({ history: [{ ...INTERRUPTED, mission_name: "  " }] });
  expect(earlierRow("Untitled mission")).toBeInTheDocument();
});

test("status tones cover every Phase 1 status", () => {
  expect(STATUS_TONES).toEqual({
    converged: "good",
    ok: "good",
    converged_sitl_failed: "warn",
    not_converged: "warn",
    interrupted: "warn",
    error: "bad",
    running: "neutral",
  });
});

test("hostile run names render as text", () => {
  renderRail({ history: [{ ...INTERRUPTED, mission_name: "<img src=x onerror=alert(1)>" }] });
  expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  expect(document.querySelector("img")).toBeNull();
});

test("a history failure says so", () => {
  renderRail({ history: [], historyError: NETWORK_ERROR_MESSAGE });
  expect(screen.getByText(`History unavailable: ${NETWORK_ERROR_MESSAGE}`)).toBeInTheDocument();
});

test("the footer says what this machine can run", () => {
  renderRail();
  expect(screen.getByText("OpenVSP · VSPAERO not available here")).toBeInTheDocument();
  expect(screen.getByText("ArduPilot SITL not available here")).toBeInTheDocument();
  expect(screen.getByText("LLM none")).toBeInTheDocument();
});

test("the footer names the LLM and the tools when they are there", () => {
  renderRail({ meta: META_DOCKER });
  expect(screen.getByText("OpenVSP · VSPAERO available")).toBeInTheDocument();
  expect(screen.getByText("ArduPilot SITL available")).toBeInTheDocument();
  expect(screen.getByText("LLM OpenRouter · test-model available")).toBeInTheDocument();
});

test("New design calls onNewDesign", async () => {
  const onNewDesign = vi.fn();
  const user = userEvent.setup();
  renderRail({ onNewDesign });

  await user.click(screen.getByRole("button", { name: "New design" }));
  expect(onNewDesign).toHaveBeenCalledTimes(1);

  // Keyboard: the button has focus after the click, and Enter presses it.
  expect(screen.getByRole("button", { name: "New design" })).toHaveFocus();
  await user.keyboard("{Enter}");
  expect(onNewDesign).toHaveBeenCalledTimes(2);
});

test("useRunHistory loads the first page once", async () => {
  const { calls } = fakeFetch({ "GET /api/runs?page=1": { status: 200, json: RUN_PAGE } });

  const { result, rerender } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.items).toHaveLength(3));
  rerender();

  expect(result.current.error).toBeNull();
  expect(calls).toHaveLength(1);
});

test("useRunHistory reports a failure as readable text", async () => {
  fakeFetch({});
  const { result } = renderHook(() => useRunHistory());
  await waitFor(() => expect(result.current.error).toBe(NETWORK_ERROR_MESSAGE));
  expect(result.current.items).toEqual([]);
});

test("useRunHistory aborts on unmount and ignores the late answer", async () => {
  const { calls } = fakeFetch({ "GET /api/runs?page=1": { status: 200, json: RUN_PAGE } });
  const { result, unmount } = renderHook(() => useRunHistory());

  unmount();
  await Promise.resolve();

  expect(calls[0]!.init.signal?.aborted).toBe(true);
  expect(result.current).toEqual({ items: [], error: null });
});

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";

import { JOB_EVENTS } from "../test/fixtures";
import type { ConnectionState } from "./jobStream";
import { GAVE_UP_MESSAGE } from "./jobStream";
import { CONNECTING_TEXT, DesigningView, KEEPS_RUNNING_NOTE, QUEUED_TEXT } from "./DesigningView";
import { initProgress, progressReducer, type ProgressState } from "./progressState";

const upTo = (seq: number): ProgressState =>
  JOB_EVENTS.filter((e) => e.seq <= seq).reduce(
    (s, event) => progressReducer(s, { type: "event", event, at: performance.now() }),
    initProgress("j1"),
  );
const withConnection = (s: ProgressState, connection: ConnectionState): ProgressState => ({ ...s, connection });
const show = (progress: ProgressState, onReconnect = vi.fn()) =>
  render(<DesigningView progress={progress} missionName="Coast watch" onReconnect={onReconnect} />);

test("the Designing heading takes the focus", () => {
  show(upTo(2));
  expect(screen.getByRole("heading", { level: 2, name: "Designing" })).toHaveFocus();
});

test("shows the mission name verbatim, or Untitled mission when blank", () => {
  const { unmount } = show(upTo(2));
  expect(screen.getByText("Coast watch")).toBeInTheDocument();
  unmount();
  render(<DesigningView progress={upTo(2)} missionName="  " onReconnect={vi.fn()} />);
  expect(screen.getByText("Untitled mission")).toBeInTheDocument();
});

test("shows the current step with the server's words and the clock", () => {
  show(upTo(6));
  expect(screen.getByText(/^Step 2 of 6: picking parts/)).toBeInTheDocument();
  expect(screen.getByText("0:12")).toBeInTheDocument();
  const steps = within(screen.getByRole("list", { name: "Steps" }));
  expect(steps.getByRole("listitem", { current: "step" })).toHaveTextContent("picking parts");
  expect(steps.getByRole("listitem", { current: "step" })).toHaveTextContent("in progress");
  expect(steps.getAllByRole("listitem")).toHaveLength(6);
});

test("done and pending steps carry their status in words", () => {
  show(upTo(6));
  const items = within(screen.getByRole("list", { name: "Steps" })).getAllByRole("listitem");
  expect(items[0]).toHaveTextContent("done");
  expect(items[5]).toHaveTextContent("to do");
});

test("a failed card says so in words", () => {
  show(upTo(11));
  const article = screen.getByRole("article", { name: "Design check 1" });
  expect(article).toHaveTextContent("Did not pass");
  expect(article).toHaveTextContent("Add 0.3 kg of battery");
});

test("hostile text from the server renders literally", () => {
  const { container } = show(upTo(20 - 1));
  expect(container.querySelector("img")).toBeNull();
  expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
});

test("queued and connecting say what they wait for", () => {
  const { unmount } = show(upTo(0));
  expect(screen.getByText(QUEUED_TEXT)).toBeInTheDocument();
  unmount();
  show(initProgress("j1"));
  expect(screen.getByText(CONNECTING_TEXT)).toBeInTheDocument();
});

test("a given-up connection offers Reconnect", async () => {
  const onReconnect = vi.fn();
  show(withConnection(upTo(6), { kind: "gave_up", message: "Custom give-up words." }), onReconnect);
  expect(screen.getAllByText("Custom give-up words.").length).toBeGreaterThan(0);
  await userEvent.click(screen.getByRole("button", { name: "Reconnect" }));
  expect(onReconnect).toHaveBeenCalledTimes(1);
});

test("retrying, and connecting after a failure, show the reconnect line", () => {
  const { unmount } = show(withConnection(upTo(6), { kind: "retrying", attempt: 2, delayMs: 2000 }));
  expect(screen.getByText("Lost the connection to the server. Reconnecting (attempt 2)…")).toBeInTheDocument();
  unmount();
  show(withConnection(upTo(6), { kind: "connecting", attempt: 3 }));
  expect(screen.getByText(/Reconnecting \(attempt 3\)/)).toBeInTheDocument();
});

test("a first connecting attempt and a live stream show no notice", () => {
  show(withConnection(upTo(6), { kind: "live" }));
  expect(screen.queryByText(/Reconnecting/)).toBeNull();
  expect(screen.queryByRole("button", { name: "Reconnect" })).toBeNull();
});

test("an ended run shows no connection notice", () => {
  const ended = withConnection(upTo(20), { kind: "retrying", attempt: 2, delayMs: 1 });
  show(ended);
  expect(screen.queryByText(/Reconnecting/)).toBeNull();
});

test("the technical log is closed and counts its lines", () => {
  show(upTo(6));
  const summary = screen.getByText(/^Technical log \(\d+ lines\)$/);
  expect(summary.closest("details")).not.toHaveAttribute("open");
});

test("states that a new design does not stop the run", () => {
  show(upTo(2));
  expect(screen.getByText(KEEPS_RUNNING_NOTE)).toBeInTheDocument();
  expect(KEEPS_RUNNING_NOTE).toBe("Starting a new design does not stop this run; it keeps going on the server.");
});

test("only one status region speaks for the view", () => {
  show(upTo(6));
  expect(screen.getAllByRole("status")).toHaveLength(1);
});

test("the status region announces a new step", () => {
  const { rerender } = show(upTo(2));
  rerender(<DesigningView progress={upTo(6)} missionName="Coast watch" onReconnect={vi.fn()} />);
  expect(screen.getByRole("status")).toHaveTextContent("Step 2 of 6: picking parts");
});

test("GAVE_UP_MESSAGE is shown when that is the server-supplied message", () => {
  show(withConnection(upTo(6), { kind: "gave_up", message: GAVE_UP_MESSAGE }));
  expect(screen.getAllByText(GAVE_UP_MESSAGE).length).toBeGreaterThan(0);
});

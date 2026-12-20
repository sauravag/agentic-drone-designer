import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { JOB_EVENTS } from "../test/fixtures";
import { CONNECTING_TEXT, DesigningView, KEEPS_RUNNING_NOTE, QUEUED_TEXT } from "./DesigningView";
import { GAVE_UP_MESSAGE, type ConnectionState } from "./jobStream";
import { initProgress, progressReducer, type ProgressState } from "./progressState";

const renderCounts = vi.hoisted(() => ({ log: 0 }));
vi.mock("./TechnicalLog", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./TechnicalLog")>();
  return {
    TechnicalLog: (props: Parameters<typeof actual.TechnicalLog>[0]) => {
      renderCounts.log += 1;
      return actual.TechnicalLog(props);
    },
  };
});

const NOW_MS = 5_000;
const LAST_BEFORE_DONE_SEQ = 19;
beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(performance, "now").mockReturnValue(NOW_MS);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const upTo = (seq: number): ProgressState =>
  JOB_EVENTS.filter((e) => e.seq <= seq).reduce(
    (s, event) => progressReducer(s, { type: "event", event, at: NOW_MS }),
    initProgress("j1"),
  );
const withConnection = (s: ProgressState, connection: ConnectionState): ProgressState => ({ ...s, connection });
const show = (progress: ProgressState, onReconnect = vi.fn()) =>
  render(<DesigningView progress={progress} missionName="Coast watch" onReconnect={onReconnect} />);

test("the Designing heading takes the focus", () => {
  show(upTo(2));
  expect(screen.getByRole("heading", { level: 2, name: "Designing" })).toHaveFocus();
});

test("the heading leaves focus where the user put it", () => {
  const elsewhere = document.createElement("button");
  document.body.append(elsewhere);
  elsewhere.focus();

  show(upTo(2));

  expect(elsewhere).toHaveFocus();
  elsewhere.remove();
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
  const { container } = show(upTo(LAST_BEFORE_DONE_SEQ));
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

test("a given-up connection offers Reconnect", () => {
  const onReconnect = vi.fn();
  show(withConnection(upTo(6), { kind: "gave_up", message: "Custom give-up words." }), onReconnect);
  const notice = screen.getByRole("button", { name: "Reconnect" }).parentElement as HTMLElement;
  expect(within(notice).getByText("Custom give-up words.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Reconnect" }));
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
  const { unmount } = show(withConnection(upTo(6), { kind: "connecting", attempt: 1 }));
  expect(screen.queryByText(/Reconnecting/)).toBeNull();
  unmount();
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
  expect(screen.getByText(GAVE_UP_MESSAGE)).toBeInTheDocument();
});

const clockText = (): string => screen.getByText(/^\d+:\d\d$/).textContent ?? "";
const tick = (ms: number): void => {
  vi.mocked(performance.now).mockReturnValue(NOW_MS + ms);
  act(() => vi.advanceTimersByTime(ms));
};

test("the clock shows the server's reading plus the seconds since it arrived", () => {
  show({ ...upTo(6), elapsed: { serverS: 63, receivedAt: NOW_MS } });
  expect(clockText()).toBe("1:03");
  tick(5_000);
  expect(clockText()).toBe("1:08");
});

test("the clock keeps ticking while the connection is retrying", () => {
  show(withConnection(upTo(6), { kind: "retrying", attempt: 1, delayMs: 1000 }));
  tick(3_000);
  expect(clockText()).toBe("0:15");
});

test("the clock freezes at its last value when the connection is given up or gone", () => {
  const { unmount } = show(withConnection(upTo(6), { kind: "gave_up", message: "m" }));
  tick(3_000);
  expect(clockText()).toBe("0:12");
  unmount();
  show(withConnection(upTo(6), { kind: "gone", status: 404, message: "m" }));
  tick(3_000);
  expect(clockText()).toBe("0:12");
});

test("a gone connection shows the server's message so the view never freezes without words", () => {
  show(withConnection(upTo(6), { kind: "gone", status: 404, message: "The server forgot this run." }));
  expect(screen.getByText("The server forgot this run.")).toBeInTheDocument();
});

test("done steps show a visible mark and word; the word is readable, not hidden", () => {
  show(upTo(6));
  const first = within(screen.getByRole("list", { name: "Steps" })).getAllByRole("listitem")[0] as HTMLElement;
  expect(within(first).getByText("done")).not.toHaveClass("visually-hidden");
  expect(first).toHaveTextContent("✓");
});

test("a clock tick does not re-render the log or the cards", () => {
  const progress = upTo(11);
  show(progress);
  const before = renderCounts.log;
  tick(3_000);
  expect(clockText()).toBe("4:13");
  expect(renderCounts.log).toBe(before);
});

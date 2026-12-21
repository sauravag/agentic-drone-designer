import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { JobEvent } from "../api/types";
import { JOB_EVENTS } from "../test/fixtures";
import { endedHeading, type RunOutcome } from "../run/runOutcome";
import {
  ANNOUNCE_MIN_GAP_MS,
  announcementFor,
  useThrottledAnnouncer,
  type Announcement,
} from "./announce";
import { CONNECTION_LOST_MESSAGE, GAVE_UP_MESSAGE, type ConnectionState } from "./jobStream";
import { initProgress, progressReducer, type ProgressState } from "./progressState";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

const upTo = (seq: number): ProgressState =>
  JOB_EVENTS.filter((e) => e.seq <= seq).reduce(
    (s, event: JobEvent) => progressReducer(s, { type: "event", event, at: event.seq }),
    initProgress("j1"),
  );
const withConnection = (state: ProgressState, connection: ConnectionState): ProgressState => ({ ...state, connection });
const RUNNING = upTo(2);

test("a new step is announced with its position", () => {
  expect(announcementFor(upTo(1), RUNNING)).toEqual({ text: "Step 1 of 6: sizing the aircraft", isUrgent: false });
});

test("information cards and log lines are never announced", () => {
  expect(announcementFor(upTo(3), upTo(4))).toBeNull(); // a log line
  expect(announcementFor(upTo(4), upTo(5))).toBeNull(); // the sizing card
  const noisy = Array.from({ length: 5 }, () => 0).reduce<ProgressState>(
    (s, _, i) => ({ ...s, log: [...s.log, { seq: 100 + i, text: "x", isStepLine: false }] }),
    upTo(5),
  );
  expect(announcementFor(upTo(5), noisy)).toBeNull();
});

test("a failed design check is announced with its headline", () => {
  expect(announcementFor(upTo(10), upTo(11))).toEqual({
    text: "Design check 1: 1 of 5 checks failed: Endurance",
    isUrgent: false,
  });
});

test("a queued phase newly entered is announced", () => {
  expect(announcementFor(initProgress("j1"), upTo(0))).toEqual({
    text: "Waiting for the current run to finish.",
    isUrgent: false,
  });
  expect(announcementFor(upTo(0), upTo(0))).toBeNull();
});

test("an outcome is announced urgently by its heading", () => {
  const done = upTo(20);
  expect(announcementFor(upTo(19), done)).toEqual({ text: `${endedHeading(done.outcome as RunOutcome)}.`, isUrgent: true });
});

test("a gave_up connection is announced with the server-side message, urgently", () => {
  const next = withConnection(RUNNING, { kind: "gave_up", message: "custom reason" });
  expect(announcementFor(RUNNING, next)).toEqual({ text: "custom reason", isUrgent: true });
  const unchanged = announcementFor(next, next);
  expect(unchanged).toBeNull();
  expect(GAVE_UP_MESSAGE).not.toBe("custom reason");
});

test("a late gave_up after a finished outcome is not a lost connection", () => {
  const done = upTo(20);
  const late = withConnection(done, { kind: "gave_up", message: GAVE_UP_MESSAGE });
  expect(announcementFor(done, late)).toBeNull();
  const lost = withConnection(done, { kind: "retrying", attempt: 1, delayMs: 1000 });
  expect(announcementFor(withConnection(done, { kind: "live" }), lost)).toBeNull();
});

test("losing the live connection is announced", () => {
  const live = withConnection(RUNNING, { kind: "live" });
  const retrying = withConnection(RUNNING, { kind: "retrying", attempt: 1, delayMs: 1000 });
  expect(announcementFor(live, retrying)).toEqual({ text: CONNECTION_LOST_MESSAGE, isUrgent: false });
});

test("a first connection that fails says Lost the connection once; later retries stay quiet", () => {
  const first = withConnection(RUNNING, { kind: "connecting", attempt: 1 });
  const failed = withConnection(RUNNING, { kind: "retrying", attempt: 1, delayMs: 1000 });
  expect(announcementFor(first, failed)).toEqual({ text: CONNECTION_LOST_MESSAGE, isUrgent: false });
  const again = withConnection(RUNNING, { kind: "connecting", attempt: 2 });
  expect(announcementFor(again, withConnection(RUNNING, { kind: "retrying", attempt: 2, delayMs: 2000 }))).toBeNull();
});

test("Reconnected is spoken from retrying and from connecting after the first attempt", () => {
  const live = withConnection(RUNNING, { kind: "live" });
  const retrying = withConnection(RUNNING, { kind: "retrying", attempt: 1, delayMs: 1000 });
  const reconnecting = withConnection(RUNNING, { kind: "connecting", attempt: 2 });
  expect(announcementFor(retrying, live)).toEqual({ text: "Reconnected.", isUrgent: false });
  expect(announcementFor(reconnecting, live)).toEqual({ text: "Reconnected.", isUrgent: false });
  expect(announcementFor(retrying, reconnecting)).toBeNull();
});

test("a lone state change with nothing new gives null", () => {
  expect(announcementFor(RUNNING, RUNNING)).toBeNull();
});

const calmText = (text: string): Announcement => ({ text, isUrgent: false });
const step = (n: number): Announcement => ({ text: `Step ${n} of 6: x`, isUrgent: false });

test("holds a burst and speaks only the latest after the gap", () => {
  const { result, rerender } = renderHook(({ a }) => useThrottledAnnouncer(a), { initialProps: { a: null as Announcement | null } });
  expect(result.current).toBe("");
  const heard: string[] = [result.current];
  rerender({ a: step(1) });
  heard.push(result.current);
  expect(result.current).toBe("Step 1 of 6: x");
  act(() => void vi.advanceTimersByTime(1_000));
  rerender({ a: step(2) });
  heard.push(result.current);
  act(() => void vi.advanceTimersByTime(1_000));
  rerender({ a: step(3) });
  heard.push(result.current);
  expect(result.current).toBe("Step 1 of 6: x");
  act(() => void vi.advanceTimersByTime(ANNOUNCE_MIN_GAP_MS - 2_000));
  expect(result.current).toBe("Step 3 of 6: x");
  expect(heard).not.toContain("Step 2 of 6: x");
  expect(new Set(heard)).toEqual(new Set(["", "Step 1 of 6: x"]));
});

test("an outcome is spoken at once even inside the gap", () => {
  const { result, rerender } = renderHook(({ a }) => useThrottledAnnouncer(a), { initialProps: { a: step(1) as Announcement | null } });
  act(() => void vi.advanceTimersByTime(1_000));
  rerender({ a: { text: "Design failed.", isUrgent: true } });
  expect(result.current).toBe("Design failed.");
  act(() => void vi.advanceTimersByTime(ANNOUNCE_MIN_GAP_MS * 2));
  expect(result.current).toBe("Design failed.");
});

test("an urgent announcement drops a held one", () => {
  const { result, rerender } = renderHook(({ a }) => useThrottledAnnouncer(a), { initialProps: { a: step(1) as Announcement | null } });
  rerender({ a: step(2) });
  rerender({ a: { text: "Design failed.", isUrgent: true } });
  act(() => void vi.advanceTimersByTime(ANNOUNCE_MIN_GAP_MS * 2));
  expect(result.current).toBe("Design failed.");
});

test("a text equal to the one showing is skipped, and cancels a held one", () => {
  const { result, rerender } = renderHook(({ a }) => useThrottledAnnouncer(a), { initialProps: { a: step(1) as Announcement | null } });
  rerender({ a: step(2) });
  rerender({ a: { ...step(1) } });
  act(() => void vi.advanceTimersByTime(ANNOUNCE_MIN_GAP_MS * 2));
  expect(result.current).toBe("Step 1 of 6: x");
});

test("a null announcement changes nothing and a later one after the gap shows at once", () => {
  const { result, rerender } = renderHook(({ a }) => useThrottledAnnouncer(a), { initialProps: { a: step(1) as Announcement | null } });
  rerender({ a: null });
  expect(result.current).toBe("Step 1 of 6: x");
  act(() => void vi.advanceTimersByTime(ANNOUNCE_MIN_GAP_MS));
  rerender({ a: step(2) });
  expect(result.current).toBe("Step 2 of 6: x");
});

test("a held Reconnected is dropped when the loss that follows is the text already showing", () => {
  const lost = calmText(CONNECTION_LOST_MESSAGE);
  const { result, rerender } = renderHook(({ a }) => useThrottledAnnouncer(a), { initialProps: { a: lost as Announcement | null } });
  act(() => void vi.advanceTimersByTime(1_000));
  rerender({ a: calmText("Reconnected.") });
  act(() => void vi.advanceTimersByTime(1_000));
  rerender({ a: { ...lost } });
  act(() => void vi.advanceTimersByTime(ANNOUNCE_MIN_GAP_MS * 2));
  expect(result.current).toBe(CONNECTION_LOST_MESSAGE);
});

test("a manual reconnect after giving up is announced once it is live", () => {
  const gaveUp = withConnection(upTo(5), { kind: "gave_up", message: GAVE_UP_MESSAGE });
  const connecting = withConnection(gaveUp, { kind: "connecting", attempt: 1 });
  const live = withConnection(gaveUp, { kind: "live" });
  expect(announcementFor(gaveUp, connecting)).toBeNull();
  expect(announcementFor(connecting, live)).toEqual({ text: "Reconnected.", isUrgent: false });
});

test("the very first connection going live says nothing", () => {
  const first = withConnection(initProgress("j1"), { kind: "connecting", attempt: 1 });
  expect(announcementFor(first, withConnection(first, { kind: "live" }))).toBeNull();
});

/**
 * What a screen reader hears while a run is designing. `announcementFor` picks at most one thing per state change;
 * `useThrottledAnnouncer` spaces them out. Information cards, log lines and clock ticks are never announced.
 */
import { useEffect, useRef, useState } from "react";

import { endedHeading } from "../run/runOutcome";
import { CONNECTION_LOST_MESSAGE } from "./jobStream";
import type { ProgressState } from "./progressState";

export const ANNOUNCE_MIN_GAP_MS = 10_000;
const RECONNECTED_TEXT = "Reconnected.";
export const QUEUED_TEXT = "Waiting for the current run to finish.";

export interface Announcement {
  text: string;
  isUrgent: boolean;
}

const calm = (text: string): Announcement => ({ text, isUrgent: false });
const urgent = (text: string): Announcement => ({ text, isUrgent: true });

/**
 * After a failure the machine goes retrying -> connecting(n > 1) -> live, so both mean "back again". A manual
 * reconnect after `gave_up` restarts at connecting(1), so there a stream that already delivered events
 * (`lastSeq >= 0`) tells it apart from the first connection.
 */
function isReconnected(prev: ProgressState, next: ProgressState): boolean {
  if (next.connection.kind !== "live") return false;
  const was = prev.connection;
  if (was.kind === "retrying") return true;
  return was.kind === "connecting" && (was.attempt > 1 || prev.lastSeq >= 0);
}

function connectionAnnouncement(prev: ProgressState, next: ProgressState): Announcement | null {
  const was = prev.connection;
  const now = next.connection;
  if (now.kind === "gave_up" && was.kind !== "gave_up") return urgent(now.message);
  // Said once per loss: from live, or when a first connection (attempt 1) fails; later retries stay quiet.
  const isFirstFailure = was.kind === "live" || (was.kind === "connecting" && was.attempt === 1);
  if (isFirstFailure && now.kind === "retrying") return calm(CONNECTION_LOST_MESSAGE);
  return isReconnected(prev, next) ? calm(RECONNECTED_TEXT) : null;
}

function progressAnnouncement(prev: ProgressState, next: ProgressState): Announcement | null {
  const added = next.cards.slice(prev.cards.length);
  const failed = added.find((card) => card.tone === "fail");
  if (failed) return calm(`${failed.title}: ${failed.headline}`);
  const { current } = next;
  const before = prev.current;
  if (current && (before?.index !== current.index || before.total !== current.total || before.text !== current.text)) {
    return calm(`Step ${current.index} of ${current.total}: ${current.text}`);
  }
  return prev.phase !== "queued" && next.phase === "queued" ? calm(QUEUED_TEXT) : null;
}

/** The one thing to say for this change, or null. Once the run has ended only the outcome counts, never the connection. */
export function announcementFor(prev: ProgressState, next: ProgressState): Announcement | null {
  if (next.outcome !== null && prev.outcome === null) return urgent(`${endedHeading(next.outcome)}.`);
  if (next.phase === "ended") return null;
  return connectionAnnouncement(prev, next) ?? progressAnnouncement(prev, next);
}

/**
 * The live region's text. Urgent text shows at once; other text shows at once if the gap has passed since the last
 * one shown, else it is held and, when the gap ends, only the latest held text shows. The same text twice is skipped,
 * and that also cancels a held text: if "Reconnected." is held and a new loss repeats the text on screen, the latest
 * state is "lost", so the stale "Reconnected." must not be spoken afterwards.
 */
export function useThrottledAnnouncer(next: Announcement | null, now: () => number = () => performance.now()): string {
  const [shown, setShown] = useState("");
  const shownRef = useRef("");
  const lastShownAt = useRef(Number.NEGATIVE_INFINITY);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const nowRef = useRef(now);
  nowRef.current = now;

  useEffect(() => {
    const clearHeld = (): void => {
      if (timer.current !== null) clearTimeout(timer.current);
      timer.current = null;
    };
    const show = (text: string): void => {
      clearHeld();
      shownRef.current = text;
      lastShownAt.current = nowRef.current();
      setShown(text);
    };
    if (next === null) return;
    if (next.text === shownRef.current) return clearHeld();
    const wait = ANNOUNCE_MIN_GAP_MS - (nowRef.current() - lastShownAt.current);
    if (next.isUrgent || wait <= 0) return show(next.text);
    clearHeld();
    timer.current = setTimeout(() => show(next.text), wait);
  }, [next]);

  useEffect(
    () => () => {
      if (timer.current !== null) clearTimeout(timer.current);
    },
    [],
  );
  return shown;
}

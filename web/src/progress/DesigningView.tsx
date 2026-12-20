import { useEffect, useId, useMemo, useRef } from "react";

import { formatElapsed } from "../format/time";
import { nameOrUntitled } from "../format/text";
import { announcementFor, QUEUED_TEXT, useThrottledAnnouncer } from "./announce";
import { ConnectionNotice } from "./ConnectionNotice";
import { ProgressDetails } from "./ProgressDetails";
import type { ProgressState } from "./progressState";
import { useElapsedSeconds } from "./useElapsed";
import "./Progress.css";

export { QUEUED_TEXT };
export const CONNECTING_TEXT = "Connecting to the run…";
export const KEEPS_RUNNING_NOTE = "Starting a new design does not stop this run; it keeps going on the server.";

interface DesigningViewProps {
  progress: ProgressState;
  missionName: string;
  onReconnect: () => void;
}

/** The Announcement for this state change, derived once per change from the previous state. */
function useAnnouncement(progress: ProgressState) {
  const previous = useRef(progress);
  const announcement = useMemo(() => announcementFor(previous.current, progress), [progress]);
  useEffect(() => {
    previous.current = progress;
  }, [progress]);
  return announcement;
}

/** The run goes on server-side while the page retries, so the clock keeps ticking; it freezes once the page has no stream. */
function isClockRunning(progress: ProgressState): boolean {
  const { kind } = progress.connection;
  return progress.phase === "running" && kind !== "gave_up" && kind !== "gone";
}

export function DesigningView({ progress, missionName, onReconnect }: DesigningViewProps) {
  const headingId = useId();
  const headingRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    // Takes the focus only when nothing holds it (the Design button that had it is gone); never from the user.
    const active = document.activeElement;
    if (active === null || active === document.body) headingRef.current?.focus();
  }, []);

  const elapsed = useElapsedSeconds(progress.elapsed, isClockRunning(progress));
  const spoken = useThrottledAnnouncer(useAnnouncement(progress));
  const { current, phase } = progress;
  // Once the run has ended the connection no longer matters, so it is not read.
  const connection = phase === "ended" ? null : progress.connection;

  return (
    <section aria-labelledby={headingId} className="designing">
      <h2 id={headingId} ref={headingRef} tabIndex={-1}>
        Designing
      </h2>
      <p className="designing-mission">{nameOrUntitled(missionName)}</p>
      {phase === "queued" && <p>{QUEUED_TEXT}</p>}
      {phase === "waiting" && <p>{CONNECTING_TEXT}</p>}
      {current !== null && (
        <p className="designing-current">
          {`Step ${current.index} of ${current.total}: ${current.text}`}{" "}
          {elapsed !== null && <span className="mono">{formatElapsed(elapsed)}</span>}
        </p>
      )}
      {connection !== null && <ConnectionNotice state={connection} onReconnect={onReconnect} />}
      <ProgressDetails progress={progress} />
      <p>{KEEPS_RUNNING_NOTE}</p>
      <p className="visually-hidden" role="status">
        {spoken}
      </p>
    </section>
  );
}

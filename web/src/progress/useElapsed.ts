/**
 * The live elapsed clock: the server's last reading plus the wall-clock seconds since this page received it.
 * It is computed from timestamps, never from tick counts, so a throttled background tab is right on return.
 */
import { useEffect, useState } from "react";

import type { ElapsedAnchor } from "./progressState";

export const TICK_MS = 1_000;
const MS_PER_SECOND = 1_000;

/** Seconds elapsed, or null before the server's first reading. When not ticking it holds the server's reading. */
export function useElapsedSeconds(
  anchor: ElapsedAnchor | null,
  isTicking: boolean,
  now: () => number = () => performance.now(),
): number | null {
  const [, setTick] = useState(0);
  const hasAnchor = anchor !== null;
  // Depends on whether there is a reading, not on the reading, so a new clock event keeps the same interval.
  useEffect(() => {
    if (!hasAnchor || !isTicking) return;
    const rerender = (): void => setTick((n) => n + 1);
    const timer = setInterval(rerender, TICK_MS);
    document.addEventListener("visibilitychange", rerender);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", rerender);
    };
  }, [hasAnchor, isTicking]);
  if (anchor === null) return null;
  return isTicking ? anchor.serverS + (now() - anchor.receivedAt) / MS_PER_SECOND : anchor.serverS;
}

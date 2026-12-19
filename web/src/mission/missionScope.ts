/**
 * The one owner of a mission's async work. Parse, preview and run start each take the current signal and check it
 * before they apply a result; New design and a run start renew the scope, which aborts whatever is still in flight.
 */
import { useCallback, useEffect, useMemo, useRef } from "react";

export interface MissionScope {
  /** The current mission's signal: aborted once the mission is renewed or the shell unmounts. */
  signal: () => AbortSignal;
  /** Aborts the current mission's async work and returns the fresh mission's signal. */
  renew: () => AbortSignal;
}

export function useMissionScope(): MissionScope {
  const controller = useRef<AbortController>(new AbortController());

  useEffect(() => {
    // StrictMode unmounts and mounts again: the second mount needs a live controller.
    if (controller.current.signal.aborted) controller.current = new AbortController();
    return () => controller.current.abort();
  }, []);

  const signal = useCallback((): AbortSignal => controller.current.signal, []);
  const renew = useCallback((): AbortSignal => {
    controller.current.abort();
    controller.current = new AbortController();
    return controller.current.signal;
  }, []);

  return useMemo(() => ({ signal, renew }), [signal, renew]);
}

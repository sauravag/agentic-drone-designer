/**
 * One request at a time, for a button that asks the server for one thing: a press while one is in flight sends nothing,
 * and cancelling or unmounting aborts it and drops its answer. The last failure stays until the next request starts, so
 * the same failure twice in a row is a change that a status region announces.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { type ReadableFailure, readableFailure } from "./client";

export interface RequestEnds {
  onFailed?: (failure: ReadableFailure) => void;
  /** Once a cancelled request has settled; the server may have done what it asked. Called after an unmount too. */
  onCancelled?: () => void;
}

export interface OneRequest {
  pending: boolean;
  failure: ReadableFailure | null;
  /** Sends unless one is in flight. `onDone` gets the answer; a failure goes to `failure` instead. */
  run: <T>(send: (signal: AbortSignal) => Promise<T>, onDone: (answer: T) => void, ends?: RequestEnds) => void;
  /** Aborts the request in flight, if any; another can be sent at once. */
  cancel: () => void;
}

/** A failure in one line: the message, then the server's field errors. */
export function failureText({ message, details }: ReadableFailure): string {
  return details.length === 0 ? message : `${message} ${details.join("; ")}`;
}

export function useOneRequest(): OneRequest {
  const [state, setState] = useState<Pick<OneRequest, "pending" | "failure">>({ pending: false, failure: null });
  // The state drives the UI; the ref closes the gap before React re-renders, so a double press sends once.
  const inFlight = useRef<AbortController | null>(null);

  useEffect(() => () => {
    inFlight.current?.abort();
    inFlight.current = null;
  }, []);

  const run = useCallback<OneRequest["run"]>((send, onDone, { onFailed, onCancelled } = {}) => {
    if (inFlight.current !== null) return;
    const controller = new AbortController();
    inFlight.current = controller;
    setState({ pending: true, failure: null });
    const end = (failure: ReadableFailure | null): void => {
      inFlight.current = null;
      setState({ pending: false, failure });
    };
    send(controller.signal).then(
      (answer) => {
        if (controller.signal.aborted) {
          onCancelled?.();
          return;
        }
        end(null);
        onDone(answer);
      },
      (error: unknown) => {
        if (controller.signal.aborted) {
          onCancelled?.();
          return;
        }
        const failure = readableFailure(error);
        end(failure);
        onFailed?.(failure);
      },
    );
  }, []);

  const cancel = useCallback((): void => {
    if (inFlight.current === null) return;
    inFlight.current.abort();
    inFlight.current = null;
    setState({ pending: false, failure: null });
  }, []);

  return { ...state, run, cancel };
}

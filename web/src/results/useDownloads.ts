import { useCallback, useEffect, useRef, useState } from "react";
import { readableMessage } from "../api/client";
import { downloadFile, type DownloadState } from "./download";

const IDLE: DownloadState = { kind: "idle" };

export interface Downloads {
  stateOf: (url: string) => DownloadState;
  start: (url: string, fileName: string) => void;
  /** The latest failure, for a polite live region. Empty otherwise. */
  spoken: string;
}

/** Download state by URL. In-flight downloads are aborted when the component unmounts. */
export function useDownloads(): Downloads {
  const [states, setStates] = useState<Readonly<Record<string, DownloadState>>>({});
  const [spoken, setSpoken] = useState("");
  const controller = useRef<AbortController | null>(null);
  const running = useRef<Set<string>>(new Set());

  useEffect(() => {
    const own = new AbortController();
    controller.current = own;
    const inFlight = running.current;
    return () => { own.abort(); inFlight.clear(); };
  }, []);

  const setState = useCallback((url: string, state: DownloadState) => {
    setStates((previous) => ({ ...previous, [url]: state }));
  }, []);

  const start = useCallback((url: string, fileName: string) => {
    const signal = controller.current?.signal;
    if (running.current.has(url) || signal?.aborted === true) return;
    running.current.add(url);
    setSpoken("");
    setState(url, { kind: "downloading" });
    downloadFile(url, fileName, signal).then(
      () => { running.current.delete(url); setState(url, IDLE); },
      (error: unknown) => {
        running.current.delete(url);
        if (signal?.aborted === true) return; // the page moved on: nothing to say
        const message = `Could not download ${fileName}: ${readableMessage(error)}`;
        setState(url, { kind: "failed", message });
        setSpoken(message);
      },
    );
  }, [setState]);

  const stateOf = useCallback((url: string): DownloadState => states[url] ?? IDLE, [states]);
  return { stateOf, start, spoken };
}

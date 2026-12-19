/** Loads what the app needs before it can show anything: `/api/meta`, `/api/schema` and `/api/references`. */
import { useCallback, useEffect, useState } from "react";

import { getJson, readableMessage } from "../api/client";
import { asMeta, asReferences, asSchema } from "../api/guards";
import type { Meta, Reference, Schema } from "../api/types";

export type Bootstrap =
  | { state: "loading" }
  | { state: "error"; message: string; retry: () => void }
  | { state: "ready"; meta: Meta; schema: Schema; references: Reference[] };

/** What the hook holds; `retry` is added on the way out so the stored state stays plain data. */
type LoadState =
  | { state: "loading" }
  | { state: "error"; message: string }
  | { state: "ready"; meta: Meta; schema: Schema; references: Reference[] };

const LOADING: LoadState = { state: "loading" };

async function loadAll(signal: AbortSignal): Promise<LoadState> {
  const [meta, schema, references] = await Promise.all([
    getJson("/api/meta", asMeta, signal),
    getJson("/api/schema", asSchema, signal),
    getJson("/api/references", asReferences, signal),
  ]);
  return { state: "ready", meta, schema, references };
}

export function useBootstrap(): Bootstrap {
  const [loaded, setLoaded] = useState<LoadState>(LOADING);
  // Bumping the attempt re-runs the effect: that is how retry starts a fresh load.
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    // One controller for all three requests, aborted on unmount or when a retry supersedes this load.
    const controller = new AbortController();
    loadAll(controller.signal).then(
      (next) => {
        if (!controller.signal.aborted) setLoaded(next);
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setLoaded({ state: "error", message: readableMessage(error) });
      },
    );
    return () => controller.abort();
  }, [attempt]);

  const retry = useCallback(() => {
    setLoaded(LOADING);
    setAttempt((count) => count + 1);
  }, []);

  return loaded.state === "error" ? { ...loaded, retry } : loaded;
}

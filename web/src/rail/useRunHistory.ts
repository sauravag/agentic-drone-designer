/** Earlier runs for the left rail: the first page of `GET /api/runs`, loaded once. Read-only until Phase 5. */
import { useEffect, useState } from "react";

import { getJson, readableMessage } from "../api/client";
import { asRunPage } from "../api/guards";
import type { RunListItem } from "../api/types";

const FIRST_PAGE_PATH = "/api/runs?page=1";

export interface RunHistory {
  items: RunListItem[];
  error: string | null;
}

const EMPTY: RunHistory = { items: [], error: null };

export function useRunHistory(): RunHistory {
  const [history, setHistory] = useState<RunHistory>(EMPTY);

  useEffect(() => {
    const controller = new AbortController();
    getJson(FIRST_PAGE_PATH, asRunPage, controller.signal).then(
      (page) => {
        if (!controller.signal.aborted) setHistory({ items: page.items, error: null });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setHistory({ items: [], error: readableMessage(error) });
      },
    );
    return () => controller.abort();
  }, []);

  return history;
}

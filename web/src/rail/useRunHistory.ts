/** Earlier runs for the left rail: the first page of `GET /api/runs`, loaded once. Read-only until Phase 5. */
import { useEffect, useState } from "react";

import { getJson, readableMessage } from "../api/client";
import { asRunPage } from "../api/guards";
import type { RunListItem } from "../api/types";

const FIRST_PAGE_PATH = "/api/runs?page=1";

export interface RunHistory {
  items: RunListItem[];
  error: string | null;
  /** The server holds more runs than this first page; the rail says so (paging arrives in Phase 5). */
  hasMore: boolean;
}

const EMPTY: RunHistory = { items: [], error: null, hasMore: false };

export function useRunHistory(): RunHistory {
  const [history, setHistory] = useState<RunHistory>(EMPTY);

  useEffect(() => {
    const controller = new AbortController();
    getJson(FIRST_PAGE_PATH, asRunPage, controller.signal).then(
      (page) => {
        if (!controller.signal.aborted) setHistory({ items: page.items, error: null, hasMore: page.has_more });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setHistory({ ...EMPTY, error: readableMessage(error) });
      },
    );
    return () => controller.abort();
  }, []);

  return history;
}

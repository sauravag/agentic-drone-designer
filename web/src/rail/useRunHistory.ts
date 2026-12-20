/** Earlier runs for the left rail: the first page of `GET /api/runs`, loaded on mount and on refresh. Read-only until Phase 5. */
import { useCallback, useEffect, useState } from "react";

import { getJson, readableMessage } from "../api/client";
import { asRunPage } from "../api/guards";
import type { RunListItem } from "../api/types";

const FIRST_PAGE_PATH = "/api/runs?page=1";

export interface RunHistory {
  items: RunListItem[];
  error: string | null;
  /** The server holds more runs than this first page; the rail says so (paging arrives in Phase 5). */
  hasMore: boolean;
  /** Fetch page 1 again, aborting any request still in flight. */
  refresh: () => void;
}

type Page = Omit<RunHistory, "refresh">;

// A failed refresh keeps the runs already shown and only sets the error.
const EMPTY: Page = { items: [], error: null, hasMore: false };

export function useRunHistory(): RunHistory {
  const [history, setHistory] = useState<Page>(EMPTY);
  const [round, setRound] = useState(0);
  const refresh = useCallback(() => setRound((current) => current + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    getJson(FIRST_PAGE_PATH, asRunPage, controller.signal).then(
      (page) => {
        if (!controller.signal.aborted) setHistory({ items: page.items, error: null, hasMore: page.has_more });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setHistory((previous) => ({ ...previous, error: readableMessage(error) }));
      },
    );
    return () => controller.abort();
  }, [round]);

  return { ...history, refresh };
}

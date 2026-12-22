/**
 * Earlier runs for the left rail: page 1 of `GET /api/runs` on mount and on refresh, and "Show more designs" for the
 * pages after it. A refresh keeps the later rows already loaded; a failed show more keeps the list and says so.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { getJson, readableMessage } from "../api/client";
import { asRunPage } from "../api/guards";
import type { RunListItem, RunPage } from "../api/types";

const FIRST_PAGE_PATH = "/api/runs?page=1";
const DEFAULT_PAGE_SIZE = 50;

export interface RunHistory {
  items: RunListItem[];
  error: string | null;
  /** The server holds more runs than `items` lists. */
  hasMore: boolean;
  /** How many runs the server holds; null until the first page has answered. */
  total: number | null;
  isLoadingMore: boolean;
  /** Why the last show more failed; the rows already listed stay. */
  loadMoreError: string | null;
  /** Fetch page 1 again, aborting any request still in flight. */
  refresh: () => void;
  /** Fetch the page after the rows already listed; does nothing while one is in flight. */
  loadMore: () => void;
}

interface Listing {
  items: RunListItem[];
  total: number | null;
  error: string | null;
  loadMoreError: string | null;
  isLoadingMore: boolean;
  /** The last show more brought nothing new (the server's pages shifted): stop offering it until a refresh. */
  isCaughtUp: boolean;
}

// A failed refresh keeps the runs already shown and only sets the error.
const EMPTY: Listing = { items: [], total: null, error: null, loadMoreError: null, isLoadingMore: false, isCaughtUp: false };

/** `later` rows whose run is not already among `kept`, in order. */
function newRows(kept: readonly RunListItem[], later: readonly RunListItem[]): RunListItem[] {
  const known = new Set(kept.map((run) => run.run_id));
  return later.filter((run) => !known.has(run.run_id));
}

/** Page 1 first, then the earlier rows it does not repeat: a refresh never drops the pages shown after it. */
function withFirstPage(previous: readonly RunListItem[], page: RunPage): RunListItem[] {
  return [...page.items, ...newRows(page.items, previous)];
}

function withNextPage(previous: readonly RunListItem[], page: RunPage): RunListItem[] {
  return [...previous, ...newRows(previous, page.items)];
}

function nextPagePath(shown: number, pageSize: number): string {
  return `/api/runs?page=${Math.floor(shown / pageSize) + 1}`;
}

export function useRunHistory(): RunHistory {
  const [listing, setListing] = useState<Listing>(EMPTY);
  const [round, setRound] = useState(0);
  const refresh = useCallback(() => setRound((current) => current + 1), []);
  // Read by loadMore at press time, so it always asks for the page after what is on screen.
  const shownCount = useRef(0);
  shownCount.current = listing.items.length;
  const isCaughtUpRef = useRef(false);
  isCaughtUpRef.current = listing.isCaughtUp;
  const pageSize = useRef(DEFAULT_PAGE_SIZE);
  const moreController = useRef<AbortController | null>(null);

  useEffect(() => {
    // A refresh supersedes a show more: the page it fetched may no longer follow what the list holds.
    moreController.current?.abort();
    moreController.current = null;
    setListing((previous) => ({ ...previous, isLoadingMore: false, loadMoreError: null, isCaughtUp: false }));
    const controller = new AbortController();
    getJson(FIRST_PAGE_PATH, asRunPage, controller.signal).then(
      (page) => {
        if (controller.signal.aborted) return;
        pageSize.current = page.page_size > 0 ? page.page_size : DEFAULT_PAGE_SIZE;
        setListing((previous) => ({ ...previous, items: withFirstPage(previous.items, page), total: page.total, error: null }));
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setListing((previous) => ({ ...previous, error: readableMessage(error) }));
      },
    );
    return () => controller.abort();
  }, [round]);

  useEffect(() => () => moreController.current?.abort(), []);

  const loadMore = useCallback((): void => {
    if (moreController.current !== null || isCaughtUpRef.current) return;
    const controller = new AbortController();
    moreController.current = controller;
    setListing((previous) => ({ ...previous, isLoadingMore: true, loadMoreError: null }));
    getJson(nextPagePath(shownCount.current, pageSize.current), asRunPage, controller.signal).then(
      (page) => {
        if (controller.signal.aborted) return;
        moreController.current = null;
        setListing((previous) => {
          const items = withNextPage(previous.items, page);
          // A page of rows all already listed would be fetched again by the next press, forever: treat it as the end.
          return { ...previous, items, total: page.total, isLoadingMore: false, isCaughtUp: items.length === previous.items.length };
        });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        moreController.current = null;
        setListing((previous) => ({ ...previous, isLoadingMore: false, loadMoreError: readableMessage(error) }));
      },
    );
  }, []);

  const { isCaughtUp, ...shown } = listing;
  const hasMore = !isCaughtUp && listing.total !== null && listing.items.length < listing.total;
  return { ...shown, hasMore, refresh, loadMore };
}

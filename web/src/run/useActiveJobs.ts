/** The jobs the server has not finished (`GET /api/jobs`), for the rail's "Running now". Loaded on mount and on refresh. */
import { useCallback, useEffect, useState } from "react";

import { getJson, readableMessage } from "../api/client";
import { asActiveJobs } from "../api/jobEventGuards";
import type { ActiveJob } from "../api/types";

const JOBS_PATH = "/api/jobs";

export interface ActiveJobs {
  jobs: ActiveJob[];
  /** The first answer (or failure) has come back. */
  isLoaded: boolean;
  error: string | null;
  /** Fetch again, aborting any request still in flight. */
  refresh: () => void;
}

interface Loaded {
  jobs: ActiveJob[];
  isLoaded: boolean;
  error: string | null;
}

const INITIAL: Loaded = { jobs: [], isLoaded: false, error: null };

export function useActiveJobs(): ActiveJobs {
  const [loaded, setLoaded] = useState<Loaded>(INITIAL);
  const [round, setRound] = useState(0);
  const refresh = useCallback(() => setRound((current) => current + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    getJson(JOBS_PATH, asActiveJobs, controller.signal).then(
      (jobs) => {
        if (!controller.signal.aborted) setLoaded({ jobs, isLoaded: true, error: null });
      },
      (error: unknown) => {
        // A failed refresh keeps the jobs already shown; the rail says why it could not update.
        if (!controller.signal.aborted) setLoaded((previous) => ({ ...previous, isLoaded: true, error: readableMessage(error) }));
      },
    );
    return () => controller.abort();
  }, [round]);

  return { ...loaded, refresh };
}

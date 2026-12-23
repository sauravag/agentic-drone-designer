/**
 * "Explore alternatives": asks the server what would make this design lighter, which can take minutes. The answer
 * replaces the run's options and follow-ups. The server finishes and saves the search even if this page leaves.
 */
import { useCallback, useState } from "react";

import { exploreRun } from "../api/rerunClient";
import type { ExploreResponse, RunOptions, Suggestion } from "../api/types";
import { failureText, useOneRequest } from "../api/useOneRequest";
import { EXPLORE_BUSY_TEXT } from "./optionsCopy";

export interface Explore {
  /** The run's options, or the last explore's; null until the run has loaded. */
  options: RunOptions | null;
  suggestions: Suggestion[];
  exploring: boolean;
  error: string | null;
  /** What the options panel says about the last explore: that nothing of it can be shown, or that it was not saved. */
  notices: string[];
  /** For the status region: that it is checking, then the result with any warning, or the failure. */
  spoken: string;
  /** `onExplored` runs once the alternatives are in; not after a failure, or a press while one is in flight. */
  explore: (onExplored: () => void) => void;
}

function spokenResult({ spoken, warning }: ExploreResponse): string {
  return warning === null ? spoken : `${spoken} ${warning}`;
}

function noticesOf({ options, spoken, warning }: ExploreResponse): string[] {
  return [options.alternatives === null ? spoken : null, warning].filter((text) => text !== null);
}

/** For one run: the results screen is mounted afresh for another. */
export function useExplore(runId: string, options: RunOptions | null, suggestions: Suggestion[]): Explore {
  const { pending, failure, run } = useOneRequest();
  const [found, setFound] = useState<ExploreResponse | null>(null);
  const explore = useCallback((onExplored: () => void): void => {
    run((signal) => exploreRun(runId, signal), (answer) => {
      setFound(answer);
      onExplored();
    });
  }, [run, runId]);
  const error = failure === null ? null : failureText(failure);
  return {
    options: found?.options ?? options, suggestions: found?.suggestions ?? suggestions,
    exploring: pending, error, notices: pending || found === null ? [] : noticesOf(found),
    spoken: pending ? EXPLORE_BUSY_TEXT : error ?? (found === null ? "" : spokenResult(found)), explore,
  };
}

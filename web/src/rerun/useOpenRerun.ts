/**
 * Opens a re-run: asks the server for its draft (the sheet filled, a proposal's review ready) and hands that on.
 * Nothing runs here. One draft at a time, dropped when the screen goes.
 */
import { useCallback, useState } from "react";

import { draftRerun } from "../api/rerunClient";
import type { ChangeJson, DraftBody, RerunDraft, RerunSource } from "../api/types";
import { failureText, useOneRequest } from "../api/useOneRequest";
import { changeKey } from "./changeKey";

export interface OpenRerun {
  opening: boolean;
  /** The server's words for the last refusal; null after a success or while another draft is being opened. */
  error: string | null;
  /** What was last pressed, as its `changeKey`, so that its own button says what happened. */
  pressed: string | null;
  open: (source: RerunSource, change: ChangeJson | null) => void;
}

function draftBody(source: RerunSource, change: ChangeJson | null): DraftBody {
  return source === "manual" || change === null ? { source: "manual" } : { source, change };
}

export function useOpenRerun(runId: string, onOpened: (draft: RerunDraft) => void): OpenRerun {
  const { pending, failure, run } = useOneRequest();
  const [pressed, setPressed] = useState<OpenRerun["pressed"]>(null);
  const open = useCallback((source: RerunSource, change: ChangeJson | null): void => {
    if (pending) return;
    setPressed(changeKey(source, change));
    run((signal) => draftRerun(runId, draftBody(source, change), signal), onOpened);
  }, [pending, run, runId, onOpened]);
  return { opening: pending, error: failure === null ? null : failureText(failure), pressed, open };
}

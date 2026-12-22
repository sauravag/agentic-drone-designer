/**
 * How a design run ended: the hand-off the results phase (Phase 4) consumes.
 * `runId` is null only when no stage ever named a run (an error before the first artifact). `jobId` is null for a run
 * opened from history: no job is attached, so it never matches a designing job.
 */
import type { RunListItem, RunStatusBody, TerminalEvent } from "../api/types";

export type RunOutcome =
  | {
      kind: "finished";
      jobId: string | null;
      runId: string;
      status: string;
      statusLabel: string;
      message: string | null;
      elapsedS: number | null;
    }
  | { kind: "question"; jobId: string | null; runId: string | null; message: string }
  | { kind: "failed"; jobId: string | null; runId: string | null; code: string; message: string; elapsedS: number | null }
  | { kind: "lost"; jobId: string | null; runId: string | null; message: string };

export const DESIGN_FAILED_MESSAGE = "The design stopped before it finished; details are in the server log.";
export const QUESTION_FALLBACK = "The agent needs more information to design this.";
export const INTERRUPTED_MESSAGE = "The server stopped before this run finished.";
/** The `failed` code of a run the server stopped (a restart) before it finished: it reads "Design interrupted". */
export const INTERRUPTED_CODE = "interrupted";

const CLARIFICATION_STATUS = "clarification";
const ERROR_STATUS = "error";
const INTERRUPTED_STATUS = "interrupted";
const RUNNING_STATUS = "running";
/** Run statuses that mean a design came out (src/ui/run_folder.py FINISHED_DESIGN_STATUSES). */
const FINISHED_DESIGN_STATUSES: ReadonlySet<string> = new Set(["converged", "converged_sitl_failed", "not_converged", "ok"]);
const DESIGN_FAILED_CODE = "design_failed";
const NOT_STARTED_CODE = "not_started";

function designFailed(jobId: string | null, runId: string | null, message: string | null, elapsedS: number | null): RunOutcome {
  return { kind: "failed", jobId, runId, code: DESIGN_FAILED_CODE, message: message ?? DESIGN_FAILED_MESSAGE, elapsedS };
}

/** The outcome a terminal stream event stands for. */
export function outcomeFromTerminal(jobId: string, event: TerminalEvent): RunOutcome {
  if (event.kind === "error") {
    const { error, message, elapsed_s } = event.data;
    return { kind: "failed", jobId, runId: null, code: error, message, elapsedS: elapsed_s };
  }
  const { run_id, status, status_label, message, elapsed_s } = event.data;
  if (status === CLARIFICATION_STATUS) {
    return { kind: "question", jobId, runId: run_id, message: message ?? QUESTION_FALLBACK };
  }
  if (status === ERROR_STATUS || run_id === null) return designFailed(jobId, run_id, message, elapsed_s);
  // The same rule as the 404 path: a status this page does not know never reads as a verdict.
  if (!FINISHED_DESIGN_STATUSES.has(status)) return { kind: "lost", jobId, runId: run_id, message: unknownStatusMessage(status) };
  return { kind: "finished", jobId, runId: run_id, status, statusLabel: status_label, message, elapsedS: elapsed_s };
}

/** What an ended run says when its status is one this page does not know: the raw status, never a verdict. */
export function unknownStatusMessage(status: string): string {
  return `The server reported status ${status}.`;
}

/**
 * The outcome of a run's stored status (GET /api/runs/{id} after the stream is gone, or a history row); null while it
 * is still running. This is the one status mapping both paths share, so a run reads the same however it was reached.
 * A status this page does not know (a newer server's) is `lost` naming the raw status: "Lost track of this run" is
 * honest, where "Design finished" or "Design failed" would claim a verdict the page cannot read.
 */
export function outcomeFromRunStatus(jobId: string | null, run: RunStatusBody): RunOutcome | null {
  const { run_id: runId, status, message } = run;
  if (status === RUNNING_STATUS) return null;
  if (status === INTERRUPTED_STATUS) {
    return { kind: "failed", jobId, runId, code: INTERRUPTED_CODE, message: INTERRUPTED_MESSAGE, elapsedS: null };
  }
  if (status === ERROR_STATUS) return designFailed(jobId, runId, message, null);
  if (status === CLARIFICATION_STATUS) return { kind: "question", jobId, runId, message: message ?? QUESTION_FALLBACK };
  if (!FINISHED_DESIGN_STATUSES.has(status)) return { kind: "lost", jobId, runId, message: unknownStatusMessage(status) };
  return { kind: "finished", jobId, runId, status, statusLabel: run.status_label ?? status, message, elapsedS: null };
}

/** The outcome of an earlier run opened from the history rail: no job, and only what the row says (its stored
 * message included, so a reopened failed run reads as it did after a reload). */
export function outcomeOfListedRun(run: RunListItem): RunOutcome | null {
  return outcomeFromRunStatus(null, {
    run_id: run.run_id, status: run.status, status_label: run.status_label, message: run.message,
  });
}

/** The heading of the panel that tells the user how the run ended. */
export function endedHeading(outcome: RunOutcome): string {
  switch (outcome.kind) {
    case "finished":
      return `Design finished: ${outcome.statusLabel}`;
    case "question":
      return "The design needs more information";
    case "failed":
      if (outcome.code === NOT_STARTED_CODE) return "Design not started";
      return outcome.code === INTERRUPTED_CODE ? "Design interrupted" : "Design failed";
    case "lost":
      return "Lost track of this run";
  }
}

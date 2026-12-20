/**
 * Pure state for one design run's progress. Events arrive in seq order (watchJob drops replays and holes), and
 * `progressReducer` ignores any seq it has already seen, so replaying a whole log gives the same state.
 * The reducer reads no clock: callers pass the receive time `at` in each action, and nothing here computes a number
 * that is shown to the user.
 */
import type { JobEvent, PlannedStep, StageCard, TerminalEvent } from "../api/types";
import { outcomeFromTerminal, type RunOutcome } from "../run/runOutcome";
import type { ConnectionState } from "./jobStream";

/** `stopped`: the step a run was on when it failed, was lost or asked a question. */
export type StepStatus = "done" | "current" | "stopped" | "pending";

export interface StepView {
  stepId: string;
  text: string;
  status: StepStatus;
}

export type CardView = StageCard & { seq: number };

export interface LogLine {
  seq: number;
  text: string;
  /** A step's raw line: kept always, outside the cap (there is one per step change, not one per agent line). */
  isStepLine: boolean;
}

/** The server's last elapsed reading and when this page got it; the live clock adds wall time since `receivedAt`. */
export interface ElapsedAnchor {
  serverS: number;
  receivedAt: number;
}

export interface ProgressState {
  jobId: string;
  phase: "waiting" | "queued" | "running" | "ended";
  steps: StepView[];
  /** `index` is 1-based (the first step is 1), as the server counts it. */
  current: { index: number; total: number; text: string } | null;
  cards: CardView[];
  log: LogLine[];
  /** How many older log lines were dropped to stay within MAX_LOG_LINES. */
  logDropped: number;
  runId: string | null;
  elapsed: ElapsedAnchor | null;
  connection: ConnectionState;
  lastSeq: number;
  outcome: RunOutcome | null;
}

export type ProgressAction =
  | { type: "event"; event: JobEvent; at: number }
  | { type: "clock"; elapsedS: number; at: number }
  | { type: "connection"; state: ConnectionState }
  | { type: "outcome"; outcome: RunOutcome };

/**
 * The server keeps this many `log` events per job and then adds one omitted-notice line (LOG_EVENTS_MAX in
 * src/api/jobs.py; tests/test_web_log_cap.py fails if the two differ).
 */
export const SERVER_LOG_EVENTS_MAX = 500;
/**
 * The newest this many `log` lines are kept in state: the server's cap plus its omitted notice, so a full replay fits.
 * Step lines are not counted, as the server does not count them either.
 */
export const MAX_LOG_LINES = SERVER_LOG_EVENTS_MAX + 1;

export function initProgress(jobId: string): ProgressState {
  return {
    jobId,
    phase: "waiting",
    steps: [],
    current: null,
    cards: [],
    log: [],
    logDropped: 0,
    runId: null,
    elapsed: null,
    connection: { kind: "connecting", attempt: 1 },
    lastSeq: -1,
    outcome: null,
  };
}

function plannedSteps(plan: PlannedStep[]): StepView[] {
  return plan.map((step) => ({ stepId: step.step_id, text: step.text, status: "pending" }));
}

/** `index` is 1-based: plan steps before it are done, the one at it is current (showing `text`), the rest pending. */
function stepsAt(steps: StepView[], index: number, text: string): StepView[] {
  const currentAt = index - 1;
  return steps.map((step, i) => {
    if (i < currentAt) return { ...step, status: "done" };
    if (i === currentAt) return { ...step, text, status: "current" };
    return { ...step, status: "pending" };
  });
}

function withLogLine(state: ProgressState, line: LogLine): ProgressState {
  const log = [...state.log, line];
  const counted = log.reduce((count, l) => (l.isStepLine ? count : count + 1), 0);
  const excess = Math.max(0, counted - MAX_LOG_LINES);
  if (excess === 0) return { ...state, log };
  // Drop the oldest `excess` log lines; step lines stay wherever they are.
  let toDrop = excess;
  const kept = log.filter((l) => {
    if (l.isStepLine || toDrop === 0) return true;
    toDrop -= 1;
    return false;
  });
  return { ...state, log: kept, logDropped: state.logDropped + excess };
}

function withElapsed(state: ProgressState, serverS: number | null, at: number): ProgressState {
  return serverS === null ? state : { ...state, elapsed: { serverS, receivedAt: at } };
}

/** A finished run did every step; any other ending stopped on the step that was current, and later ones stay to do. */
function stepsAtEnd(steps: readonly StepView[], outcome: RunOutcome): StepView[] {
  if (outcome.kind === "finished") return steps.map((step): StepView => ({ ...step, status: "done" }));
  return steps.map((step): StepView => (step.status === "current" ? { ...step, status: "stopped" } : step));
}

/** An outcome with no run id takes the one the stage events named, so a failure still points at its run. */
function endedWith(state: ProgressState, outcome: RunOutcome): ProgressState {
  const filled = outcome.runId === null && state.runId !== null ? { ...outcome, runId: state.runId } : outcome;
  const steps = stepsAtEnd(state.steps, filled);
  return { ...state, phase: "ended", steps, outcome: filled, runId: filled.runId ?? state.runId };
}

function applyTerminal(state: ProgressState, event: TerminalEvent): ProgressState {
  return endedWith(state, outcomeFromTerminal(state.jobId, event));
}

function applyEvent(state: ProgressState, event: JobEvent, at: number): ProgressState {
  switch (event.kind) {
    case "queued":
      return { ...state, phase: "queued" };
    case "started":
      return { ...state, phase: "running", steps: plannedSteps(event.data.steps) };
    case "step": {
      const { index, total, text, raw, elapsed_s } = event.data;
      const stepped: ProgressState = {
        ...withElapsed(state, elapsed_s, at),
        steps: stepsAt(state.steps, index, text),
        current: { index, total, text },
      };
      return raw === "" ? stepped : withLogLine(stepped, { seq: event.seq, text: raw, isStepLine: true });
    }
    case "log":
      return withLogLine(withElapsed(state, event.data.elapsed_s, at), { seq: event.seq, text: event.data.text, isStepLine: false });
    case "stage": {
      const { run_id, card } = event.data;
      const staged = { ...state, runId: run_id };
      return card === null ? staged : { ...staged, cards: [...state.cards, { ...card, seq: event.seq }] };
    }
    case "done":
    case "error":
      return applyTerminal(withElapsed(state, event.data.elapsed_s, at), event);
  }
}

export function progressReducer(state: ProgressState, action: ProgressAction): ProgressState {
  switch (action.type) {
    case "event": {
      if (state.phase === "ended" || action.event.seq <= state.lastSeq) return state;
      return { ...applyEvent(state, action.event, action.at), lastSeq: action.event.seq };
    }
    case "clock":
      return state.phase === "ended" ? state : withElapsed(state, action.elapsedS, action.at);
    case "connection":
      return { ...state, connection: action.state };
    case "outcome":
      return state.phase === "ended" ? state : endedWith(state, action.outcome);
  }
}

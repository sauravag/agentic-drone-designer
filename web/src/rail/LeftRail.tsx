/**
 * The left rail (concept 4's sidebar): brand, New design, the current draft, earlier runs with their status words,
 * and what this machine can run. Earlier runs are not interactive until Phase 5 opens them.
 */
import { useEffect, useId, useRef } from "react";

import type { ActiveJob, Meta, RunListItem } from "../api/types";
import { nameOrUntitled } from "../format/text";
import "./LeftRail.css";

export type Tone = "good" | "warn" | "bad" | "neutral";

export const STATUS_TONES: Record<string, Tone> = {
  converged: "good",
  ok: "good",
  converged_sitl_failed: "warn",
  not_converged: "warn",
  interrupted: "warn",
  error: "bad",
  running: "neutral",
};

const REFRESH_FAILED_NOTE = "Couldn't refresh running designs.";
const AVAILABLE = "available";
const NOT_AVAILABLE = "not available here";

/** Own keys only, so a status such as "constructor" can't pick up an Object prototype member. */
function toneFor(status: string): Tone {
  return Object.hasOwn(STATUS_TONES, status) ? STATUS_TONES[status]! : "neutral";
}

interface Capability {
  text: string;
  available: boolean;
}

function capabilities(meta: Meta): Capability[] {
  const word = (available: boolean): string => (available ? AVAILABLE : NOT_AVAILABLE);
  const { llm, toolchain } = meta;
  // No LLM configured at all reads "LLM none"; otherwise the LLM's label, then whether it can be used.
  const llmText = !llm.available && llm.label === null
    ? "LLM none"
    : ["LLM", llm.label, word(llm.available)].filter((part) => part !== null).join(" ");
  return [
    { text: `OpenVSP · VSPAERO ${word(toolchain.aero_cad)}`, available: toolchain.aero_cad },
    { text: `ArduPilot SITL ${word(toolchain.sitl)}`, available: toolchain.sitl },
    { text: llmText, available: llm.available },
  ];
}

function Brand(): JSX.Element {
  return (
    <div className="rail-brand">
      <span className="rail-mark" aria-hidden="true" />
      <div>
        <b>ISR-Forge</b>
        <small>An agentic drone designer</small>
      </div>
    </div>
  );
}

function EarlierRun({ run }: { run: RunListItem }): JSX.Element {
  const name = nameOrUntitled(run.mission_name);
  return (
    <li className="rail-item">
      <span className="rail-dot" data-tone={toneFor(run.status)} aria-hidden="true" />
      <span className="rail-name" title={name}>{name}</span>
      <span className="rail-status">{run.status_label}</span>
    </li>
  );
}

interface EarlierProps {
  history: RunListItem[];
  historyError: string | null;
  historyHasMore: boolean;
}

function Earlier({ history, historyError, historyHasMore }: EarlierProps): JSX.Element {
  const headingId = useId();
  return (
    <>
      <h2 id={headingId} className="rail-label">Earlier</h2>
      {historyError !== null && <p className="rail-note">{`History unavailable: ${historyError}`}</p>}
      {historyError === null && history.length === 0 && <p className="rail-note">No earlier designs yet.</p>}
      {history.length > 0 && (
        // The list scrolls on its own when it is long; tabIndex lets the keyboard reach it to scroll it.
        <ul className="rail-list rail-earlier" aria-labelledby={headingId} tabIndex={0}>
          {history.map((run) => <EarlierRun key={run.run_id} run={run} />)}
        </ul>
      )}
      {historyHasMore && history.length > 0 && <p className="rail-note">{`Showing the latest ${history.length}.`}</p>}
    </>
  );
}

interface RunningRowProps {
  job: ActiveJob;
  isWatched: boolean;
  onWatch: (job: ActiveJob) => void;
}

function RunningRow({ job, isWatched, onWatch }: RunningRowProps): JSX.Element {
  const nameRef = useRef<HTMLSpanElement>(null);
  const wasWatched = useRef(isWatched);
  // Set by this row's Watch press only: a job watched any other way (auto-resume) never moves the focus.
  const isWatchPressed = useRef(false);
  const name = nameOrUntitled(job.mission_name);
  const state = job.state === "running" ? "Running" : "Queued";
  const text = `${name} · ${state}`;

  // Choosing Watch unmounts the button that had focus, so focus follows to this row.
  useEffect(() => {
    if (isWatched && !wasWatched.current && isWatchPressed.current) nameRef.current?.focus();
    if (isWatched) isWatchPressed.current = false;
    wasWatched.current = isWatched;
  }, [isWatched]);

  const onPress = (): void => {
    isWatchPressed.current = true;
    onWatch(job);
  };

  return (
    // data-job-id lets the run screen see that focus sits on this job's row when the run ends.
    <li className={isWatched ? "rail-item is-current" : "rail-item"} aria-current={isWatched ? "true" : undefined}
      data-job-id={job.job_id}>
      <span className="rail-dot" data-tone="neutral" aria-hidden="true" />
      <span ref={nameRef} className="rail-name" title={text} tabIndex={isWatched ? -1 : undefined}>{text}</span>
      {!isWatched && (
        <button type="button" className="rail-watch" aria-label={`Watch ${name} (${state.toLowerCase()})`} onClick={onPress}>
          Watch
        </button>
      )}
    </li>
  );
}

interface RunningNowProps {
  jobs: ActiveJob[];
  error: string | null;
  watchingJobId: string | null;
  onWatch: (job: ActiveJob) => void;
}

function RunningNow({ jobs, error, watchingJobId, onWatch }: RunningNowProps): JSX.Element | null {
  const headingId = useId();
  if (jobs.length === 0 && error === null) return null;
  return (
    <>
      <h2 id={headingId} className="rail-label">Running now</h2>
      {error !== null && <p className="rail-note">{REFRESH_FAILED_NOTE}</p>}
      {jobs.length > 0 && (
        <ul className="rail-list" aria-labelledby={headingId}>
          {jobs.map((job) => <RunningRow key={job.job_id} job={job} isWatched={job.job_id === watchingJobId} onWatch={onWatch} />)}
        </ul>
      )}
    </>
  );
}

export interface LeftRailProps {
  draftName: string;
  history: RunListItem[];
  historyError: string | null;
  /** The server has more runs than `history` holds (from the page's `has_more`). */
  historyHasMore: boolean;
  meta: Meta;
  onNewDesign: () => void;
  /** Jobs the server has not finished; empty hides "Running now". */
  activeJobs: ActiveJob[];
  /** Why the last fetch of `activeJobs` failed, if it did; the jobs already shown stay. */
  activeJobsError: string | null;
  /** The job the run screen is showing, if any: it reads as current instead of offering Watch. */
  watchingJobId: string | null;
  /** True in setup only: while a run or its outcome is on screen the draft is not what is shown. */
  isDraftCurrent: boolean;
  onWatch: (job: ActiveJob) => void;
}

export function LeftRail(props: LeftRailProps): JSX.Element {
  const { draftName, history, historyError, historyHasMore, meta, onNewDesign, activeJobs, activeJobsError, watchingJobId, isDraftCurrent,
    onWatch } = props;
  const designsId = useId();
  return (
    <nav className="rail" aria-labelledby={designsId}>
      <Brand />
      <button type="button" className="rail-new" onClick={onNewDesign}>
        <span aria-hidden="true">+</span>
        New design
      </button>
      <h2 id={designsId} className="rail-label">Designs</h2>
      <ul className="rail-list" aria-labelledby={designsId}>
        <li className={isDraftCurrent ? "rail-item is-current" : "rail-item"} aria-current={isDraftCurrent ? "true" : undefined}>
          <span className="rail-dot" data-tone="neutral" aria-hidden="true" />
          <span className="rail-name">{nameOrUntitled(draftName)}</span>
        </li>
      </ul>
      <RunningNow jobs={activeJobs} error={activeJobsError} watchingJobId={watchingJobId} onWatch={onWatch} />
      <Earlier history={history} historyError={historyError} historyHasMore={historyHasMore} />
      <div className="rail-grow" />
      <ul className="rail-engines" aria-label="This machine">
        {capabilities(meta).map((capability) => (
          <li key={capability.text}>
            <span className="rail-dot" data-tone={capability.available ? "good" : "neutral"} aria-hidden="true" />
            {capability.text}
          </li>
        ))}
      </ul>
    </nav>
  );
}

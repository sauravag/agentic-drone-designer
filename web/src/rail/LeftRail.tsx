/**
 * The left rail (concept 4's sidebar): brand, New design, the current draft, earlier runs with their status words,
 * and what this machine can run. An earlier run is a button that opens it and says where it came from; "Show more
 * designs" pages past the first fifty.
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
const RUNNING_STATUS = "running";
export const SHOW_MORE = "Show more designs";
export const LOAD_MORE_FAILED_PREFIX = "Couldn't load more designs:";
export const showingText = (shown: number, total: number): string => `Showing ${shown} of ${total}.`;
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

function EarlierRun({ run, isOpen, onOpen }: { run: RunListItem; isOpen: boolean; onOpen: (run: RunListItem) => void }): JSX.Element {
  const name = nameOrUntitled(run.mission_name);
  const className = isOpen ? "rail-item is-current" : "rail-item";
  const dot = <span className="rail-dot" data-tone={toneFor(run.status)} aria-hidden="true" />;
  // A run still going is opened from Running now, with Watch: its row here is plain text.
  if (run.status === RUNNING_STATUS) {
    return (
      <li className={className} data-run-id={run.run_id}>
        {dot}
        <span className="rail-name" title={name}>{name}</span>
        <span className="rail-status">{run.status_label}</span>
      </li>
    );
  }
  return (
    // aria-current sits on the button, which is what a screen reader lands on; the row carries the styling.
    <li className={className} data-run-id={run.run_id}>
      <button type="button" className="rail-open" aria-current={isOpen ? "true" : undefined} onClick={() => onOpen(run)}>
        {dot}
        <span className="rail-name" title={name}>{name}</span>
        <span className="rail-status">{run.status_label}</span>
        {run.change_text !== null && <span className="rail-change">{run.change_text}</span>}
      </button>
    </li>
  );
}

interface EarlierProps {
  history: RunListItem[];
  historyError: string | null;
  historyHasMore: boolean;
  historyTotal: number | null;
  openRunId: string | null;
  onOpenRun: (run: RunListItem) => void;
  isLoadingMore: boolean;
  loadMoreError: string | null;
  onLoadMore: () => void;
}

/** The first row a page added: the one after the last row that was already listed, wherever a refresh put new runs. */
function firstAppended(history: readonly RunListItem[], before: ReadonlySet<string>): RunListItem | undefined {
  const lastKnown = history.reduce((last, run, index) => (before.has(run.run_id) ? index : last), -1);
  return history[lastKnown + 1];
}

/**
 * After a show more, focus goes to the first row it added, so a keyboard user lands on the new rows. A row with no
 * button (one still running) falls back to the list itself. With none added, focus stays on Show more while it is
 * still there; once it has gone (the server caught up), it falls back to the list too: focus never drops to the page.
 */
function useFocusFirstNewRow(history: RunListItem[], isLoadingMore: boolean) {
  const listRef = useRef<HTMLUListElement>(null);
  const moreRef = useRef<HTMLButtonElement>(null);
  // The runs listed when Show more was pressed; null when no press is waiting on its page.
  const idsBefore = useRef<ReadonlySet<string> | null>(null);
  useEffect(() => {
    if (isLoadingMore || idsBefore.current === null) return;
    const before = idsBefore.current;
    idsBefore.current = null;
    const added = history.length > before.size ? firstAppended(history, before) : undefined;
    if (added === undefined) {
      // Nothing was appended: the Show more button that had focus keeps it, unless it has unmounted.
      if (moreRef.current === null) listRef.current?.focus();
      return;
    }
    const row = [...(listRef.current?.querySelectorAll("li") ?? [])].find((li) => li.dataset.runId === added.run_id);
    (row?.querySelector("button") ?? listRef.current)?.focus();
  }, [history, isLoadingMore]);
  return { listRef, moreRef, markPress: (): void => { idsBefore.current = new Set(history.map((run) => run.run_id)); } };
}

function Earlier(props: EarlierProps): JSX.Element {
  const { history, historyError, historyHasMore, historyTotal, openRunId, onOpenRun, isLoadingMore, loadMoreError, onLoadMore } = props;
  const headingId = useId();
  const errorId = useId();
  const { listRef, moreRef, markPress } = useFocusFirstNewRow(history, isLoadingMore);
  const onShowMore = (): void => {
    if (isLoadingMore) return;
    markPress();
    onLoadMore();
  };
  return (
    <>
      <h2 id={headingId} className="rail-label">Earlier</h2>
      {historyError !== null && <p className="rail-note">{`History unavailable: ${historyError}`}</p>}
      {historyError === null && history.length === 0 && <p className="rail-note">No earlier designs yet.</p>}
      {history.length > 0 && (
        // The list scrolls on its own when it is long; tabIndex lets the keyboard reach it to scroll it.
        <ul ref={listRef} className="rail-list rail-earlier" aria-labelledby={headingId} tabIndex={0}>
          {history.map((run) => <EarlierRun key={run.run_id} run={run} isOpen={run.run_id === openRunId} onOpen={onOpenRun} />)}
        </ul>
      )}
      {historyHasMore && history.length > 0 && (
        <>
          {historyTotal !== null && <p className="rail-note">{showingText(history.length, historyTotal)}</p>}
          {loadMoreError !== null && (
            // The rail's only status region: the failure is said once, and the button it belongs to is described by it.
            <p id={errorId} className="rail-note" role="status">{`${LOAD_MORE_FAILED_PREFIX} ${loadMoreError}`}</p>
          )}
          <button ref={moreRef} type="button" className="rail-more" aria-describedby={loadMoreError !== null ? errorId : undefined} aria-busy={isLoadingMore ? "true" : undefined} onClick={onShowMore}>
            {SHOW_MORE}
          </button>
        </>
      )}
    </>
  );
}

interface RunningRowProps {
  job: ActiveJob;
  /** The run screen shows this job (or its outcome): no Watch. */
  isWatched: boolean;
  /** This row is the rail's one current item; false once the run it became is current under Earlier. */
  isCurrent: boolean;
  onWatch: (job: ActiveJob) => void;
}

function RunningRow({ job, isWatched, isCurrent, onWatch }: RunningRowProps): JSX.Element {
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
    // aria-current sits on the name, which is what takes focus once Watch is chosen; the row carries the styling.
    <li className={isCurrent ? "rail-item is-current" : "rail-item"} data-job-id={job.job_id}>
      <span className="rail-dot" data-tone="neutral" aria-hidden="true" />
      <span ref={nameRef} className="rail-name" title={text} tabIndex={isWatched ? -1 : undefined}
        aria-current={isCurrent ? "true" : undefined}>{text}</span>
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
  /** The job whose row is current: the watched one, unless its run is already current under Earlier. */
  currentJobId: string | null;
  onWatch: (job: ActiveJob) => void;
}

function RunningNow({ jobs, error, watchingJobId, currentJobId, onWatch }: RunningNowProps): JSX.Element | null {
  const headingId = useId();
  if (jobs.length === 0 && error === null) return null;
  return (
    <>
      <h2 id={headingId} className="rail-label">Running now</h2>
      {error !== null && <p className="rail-note">{REFRESH_FAILED_NOTE}</p>}
      {jobs.length > 0 && (
        <ul className="rail-list" aria-labelledby={headingId}>
          {jobs.map((job) => <RunningRow key={job.job_id} job={job} isWatched={job.job_id === watchingJobId}
            isCurrent={job.job_id === currentJobId} onWatch={onWatch} />)}
        </ul>
      )}
    </>
  );
}

export interface LeftRailProps {
  draftName: string;
  history: RunListItem[];
  historyError: string | null;
  /** The server has more runs than `history` holds. */
  historyHasMore: boolean;
  /** How many runs the server holds; null before the first page answers. */
  historyTotal: number | null;
  /** The earlier run on screen, if one is: its row reads as current. */
  openRunId: string | null;
  onOpenRun: (run: RunListItem) => void;
  isLoadingMore: boolean;
  loadMoreError: string | null;
  onLoadMore: () => void;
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
  const { draftName, history, historyError, historyHasMore, historyTotal, meta, onNewDesign, activeJobs, activeJobsError,
    watchingJobId, isDraftCurrent, onWatch, openRunId, onOpenRun, isLoadingMore, loadMoreError, onLoadMore } = props;
  const designsId = useId();
  // A watched run that ended is listed under Earlier before the jobs list drops its job (the two refresh apart):
  // once its row is there, that row is the one current item.
  const isOpenRunListed = openRunId !== null && history.some((run) => run.run_id === openRunId);
  const currentJobId = isOpenRunListed ? null : watchingJobId;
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
      <RunningNow jobs={activeJobs} error={activeJobsError} watchingJobId={watchingJobId} currentJobId={currentJobId}
        onWatch={onWatch} />
      <Earlier history={history} historyError={historyError} historyHasMore={historyHasMore} historyTotal={historyTotal}
        openRunId={openRunId} onOpenRun={onOpenRun} isLoadingMore={isLoadingMore} loadMoreError={loadMoreError}
        onLoadMore={onLoadMore} />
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

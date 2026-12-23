/**
 * The app's one screen: left rail | top bar, the moment's view (thread, run progress, outcome or results) and the
 * describe composer, which the results replace with their own chat | mission sheet. The shell owns the mission store
 * and wires every Setup piece to it; the pieces stay plain props components.
 */
import { useMemo, useReducer, useState } from "react";

import type { FieldValue, Meta, Reference, RunDepth, Schema } from "../api/types";
import { Composer } from "../composer/Composer";
import { useMissionChat } from "../composer/useMissionChat";
import { useMissionScope } from "../mission/missionScope";
import { canUndo, initMission, missionReducer, type MissionState } from "../mission/missionState";
import { changedCount } from "../mission/selectors";
import { RunEnded } from "../progress/RunEnded";
import { RunScreen, type EndedRun } from "../progress/RunScreen";
import { LeftRail } from "../rail/LeftRail";
import { useRunHistory } from "../rail/useRunHistory";
import { ReferenceGallery } from "../references/ReferenceGallery";
import { ResultsScreen } from "../results/ResultsScreen";
import { DepthPicker } from "../run/DepthPicker";
import { DesignButton } from "../run/DesignButton";
import { defaultDepth } from "../run/designRules";
import { useActiveJobs } from "../run/useActiveJobs";
import { useDesignGate } from "../run/useDesignGate";
import { buildAssumptionGroups } from "../sheet/assumptionModel";
import { KitDamagedNote } from "../sheet/KitDamagedNote";
import { KitSection } from "../sheet/KitSection";
import { MissionAssumptions } from "../sheet/MissionAssumptions";
import { MissionSheet } from "../sheet/MissionSheet";
import { editsFor } from "../sheet/payloadFill";
import { countOf } from "../format/text";
import { buildSheetModel } from "../sheet/sheetModel";
import { Thread } from "../thread/Thread";
import { withServerErrors } from "./serverFieldErrors";
import { withServerKitErrors } from "./serverKitErrors";
import "./Shell.css";
import { TopBar } from "./TopBar";
import {
  composerLockedReason, missionNameOf, RESUMED_SHEET_REASON, sheetReadOnlyReason, useRunMoment, type Moment,
} from "./useRunMoment";

export { DESIGNING_COMPOSER_REASON, DESIGNING_SHEET_REASON, ENDED_COMPOSER_REASON, ENDED_SHEET_REASON,
  RESUMED_SHEET_REASON } from "./useRunMoment";
export type { Moment } from "./useRunMoment";

export interface ShellProps {
  meta: Meta;
  schema: Schema;
  references: Reference[];
}

function fieldsSetText(state: MissionState): string {
  const count = changedCount(state);
  if (count === 0) return "all at default";
  return `${countOf(count, "field")} set`;
}

/** True while the results screen shows: a finished run, whether it ended here or was opened from the rail. */
function isResultsMoment(moment: Moment): boolean {
  return moment.kind === "ended" && moment.ended.outcome.kind === "finished";
}

/** The results ask to open a re-run; its screen comes with Task 12 of Phase 5b. */
const openRerunLater = (): void => undefined;

interface MomentViewProps {
  moment: Moment;
  onEnded: (ended: EndedRun) => void;
  onBackToSheet: () => void;
  sheetCollapsed: boolean;
  /** The draft's conversation, shown in setup only: the results dock holds the run's own chat instead. */
  thread: JSX.Element;
  llm: Meta["llm"];
  chatMaxChars: number;
}

/**
 * The run on screen: its progress while designing, its results (its own chat docked) once finished, its outcome panel
 * once ended any other way. The thread shows in setup. Leaving the moment unmounts the results and their 3D view.
 */
function MomentView(props: MomentViewProps): JSX.Element {
  const { moment, onEnded, onBackToSheet, sheetCollapsed, thread, llm, chatMaxChars } = props;
  if (moment.kind === "ended") {
    const { outcome } = moment.ended;
    if (isResultsMoment(moment)) {
      return (
        <ResultsScreen key={outcome.runId} run={moment.ended} missionName={moment.missionName} llm={llm}
          chatMaxChars={chatMaxChars} onBackToSheet={onBackToSheet} onOpenRerun={openRerunLater} />
      );
    }
    // Keyed by run, so a second interrupted or failed run opened right after another mounts afresh and is said.
    return <RunEnded key={outcome.runId ?? outcome.jobId} ended={moment.ended} onBackToSheet={onBackToSheet} />;
  }
  if (moment.kind === "setup") return thread;
  return (
    <>
      {/* The sheet says this itself while open; collapsed, it is said here beside the run it explains. */}
      {moment.isResumed && sheetCollapsed && <p className="shell-resumed-note">{RESUMED_SHEET_REASON}</p>}
      <RunScreen key={moment.jobId} jobId={moment.jobId} missionName={moment.missionName} signal={moment.signal}
        onEnded={onEnded} />
    </>
  );
}

export function Shell({ meta, schema, references }: ShellProps): JSX.Element {
  const [state, dispatch] = useReducer(missionReducer, schema, initMission);
  const model = useMemo(() => buildSheetModel(schema), [schema]);
  const groups = useMemo(() => buildAssumptionGroups(schema), [schema]);
  const knownKeys = useMemo(() => new Set(Object.keys(schema.defaults)), [schema]);
  const [depth, setDepth] = useState<RunDepth | null>(() => defaultDepth(meta.depths));
  const scope = useMissionScope();
  const chat = useMissionChat(dispatch, knownKeys, scope);
  const kitForm = schema.fabrication.form;
  const gate = useDesignGate({ model, values: state.values, groups, assumptions: state.assumptions, depth,
    parsePending: chat.pending, kitForm, kit: state.kit });
  const history = useRunHistory();
  const activeJobs = useActiveJobs();
  const design = useRunMoment({ state, dispatch, depth, model, gate, scope, activeJobs, history, kitForm });
  const sheetErrors = useMemo(() => withServerErrors(gate.sheetErrors, design.serverErrors, state.values),
    [gate.sheetErrors, design.serverErrors, state.values]);
  const kitErrors = useMemo(() => withServerKitErrors(gate.kitErrors, design.serverKitErrors),
    [gate.kitErrors, design.serverKitErrors]);

  const { moment } = design;
  const isSetup = moment.kind === "setup";
  // A server that does not send the chat's cap gets the description's: the same kind of free text.
  const chatMaxChars = schema.limits.chat_max_chars ?? schema.limits.description_max_chars;
  const draftName = missionNameOf(state.values);
  // The run's own name while one is on screen (a resumed run's may differ from the draft's), else the draft's.
  const shownName = moment.kind === "setup" ? draftName : moment.missionName;
  // The run on screen: designing, or its outcome (its row is current while the jobs list still has it).
  const watchingJobId = moment.kind === "designing" ? moment.jobId
    : moment.kind === "ended" ? moment.ended.outcome.jobId : null;
  // The run whose outcome is on screen: its Earlier row reads as current, however it was reached.
  const openRunId = moment.kind === "ended" ? moment.ended.outcome.runId : null;
  const designButton = (
    // While a parse is in flight there is no problem to show: the reason says to wait.
    <DesignButton blocker={gate.blocker} busy={design.busy} onStart={() => void design.onStart()}
      onBlocked={chat.busy ? undefined : design.onBlocked} />
  );
  const onEdit = (key: string, value: FieldValue): void => {
    if (!isSetup) return; // the sheet is read-only while a run is on screen
    dispatch({ type: "edit", changes: editsFor(key, value, schema.payloads, knownKeys) });
  };

  return (
    <div className="shell" data-sheet={design.sheetCollapsed ? "collapsed" : "open"}>
      <LeftRail draftName={draftName} history={history.items} historyError={history.error}
        historyHasMore={history.hasMore} meta={meta} onNewDesign={design.newDesign}
        activeJobs={activeJobs.jobs} activeJobsError={activeJobs.error} watchingJobId={watchingJobId} isDraftCurrent={isSetup}
        onWatch={design.onWatch} historyTotal={history.total} openRunId={openRunId} onOpenRun={design.openRun}
        isLoadingMore={history.isLoadingMore} loadMoreError={history.loadMoreError} onLoadMore={history.loadMore} />
      <div className="shell-center">
        <TopBar missionName={shownName} draft={isSetup} design={isSetup ? designButton : null} />
        <main className="shell-main">
          <div className="shell-scroll">
            <MomentView moment={moment} onEnded={design.onEnded} onBackToSheet={design.backToSheet}
              sheetCollapsed={design.sheetCollapsed} llm={meta.llm} chatMaxChars={chatMaxChars}
              thread={(
                // Shown in setup only, where the draft can be edited, so Undo is never locked here.
                <Thread entries={state.thread} model={model} canUndo={(id) => canUndo(state, id)}
                  onUndo={(entryId) => dispatch({ type: "undo", entryId })}
                  welcome={<ReferenceGallery references={references}
                    onPick={(reference) => dispatch({ type: "applyReference", reference })}
                    onStartBlank={() => dispatch({ type: "applyDefaults" })} />} />
              )} />
          </div>
          {/* The results bring the run's own chat box; two composers never compete. */}
          {!isResultsMoment(moment) && (
            <Composer text={state.describeText} onTextChange={(text) => dispatch({ type: "setDescribeText", text })}
              maxChars={schema.limits.description_max_chars} llm={meta.llm} busy={chat.busy || design.busy}
              preview={chat.preview} previewError={chat.previewError} onPreview={(text) => void chat.runPreview(text)}
              onSend={chat.send} lockedReason={composerLockedReason(moment)} />
          )}
        </main>
      </div>
      <MissionSheet model={model} values={state.values} origins={state.origins} errors={sheetErrors} onEdit={onEdit}
        collapsed={design.sheetCollapsed} onToggleCollapsed={design.toggleSheet}
        readOnlyReason={sheetReadOnlyReason(moment)}
        footer={(
          <>
            <DepthPicker depths={meta.depths} value={depth} onChange={setDepth} />
            <span className="sheet-set-count">{fieldsSetText(state)}</span>
            {isSetup && designButton}
          </>
        )}>
        <MissionAssumptions groups={groups} state={state} dispatch={dispatch} errors={gate.assumptionErrors} />
        {kitForm !== null && state.kit !== null && state.kitDefaults !== null && (
          <KitSection form={kitForm} kit={state.kit} base={state.kitDefaults} errors={kitErrors}
            onChange={(kit) => dispatch({ type: "setKit", kit })} onReset={() => dispatch({ type: "resetKit" })} />
        )}
        {schema.fabrication.is_form_damaged && <KitDamagedNote />}
      </MissionSheet>
    </div>
  );
}

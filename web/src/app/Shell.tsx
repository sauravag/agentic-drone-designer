/**
 * The app's one screen in Phase 2: left rail | top bar, thread (or the designing placeholder) and composer | mission
 * sheet. The shell owns the mission store and wires every Setup piece to it; the pieces stay plain props components.
 */
import { useCallback, useEffect, useMemo, useReducer, useState } from "react";
import type { Dispatch } from "react";

import type { ActiveJob, FieldValue, Meta, Reference, RunDepth, Schema } from "../api/types";
import { Composer } from "../composer/Composer";
import { useMissionChat } from "../composer/useMissionChat";
import { useMissionScope, type MissionScope } from "../mission/missionScope";
import { canUndo, initMission, missionReducer, type MissionAction, type MissionState } from "../mission/missionState";
import { buildRunRequest, fieldsSetCount } from "../mission/selectors";
import { LeftRail } from "../rail/LeftRail";
import { useRunHistory } from "../rail/useRunHistory";
import { ReferenceGallery } from "../references/ReferenceGallery";
import { DepthPicker } from "../run/DepthPicker";
import { DesignButton } from "../run/DesignButton";
import { defaultDepth } from "../run/designRules";
import { useDesignGate, type DesignGate } from "../run/useDesignGate";
import { useStartRun } from "../run/useStartRun";
import { buildAssumptionGroups } from "../sheet/assumptionModel";
import { MissionAssumptions } from "../sheet/MissionAssumptions";
import { MissionSheet } from "../sheet/MissionSheet";
import { editsFor } from "../sheet/payloadFill";
import { buildSheetModel, MISSION_NAME_KEY, type SheetModel } from "../sheet/sheetModel";
import { Thread } from "../thread/Thread";
import { DesigningPlaceholder } from "./DesigningPlaceholder";
import { splitFieldErrors, withServerErrors, type ServerFieldErrors } from "./serverFieldErrors";
import "./Shell.css";
import { TopBar } from "./TopBar";

export type Moment = { kind: "setup" } | { kind: "designing"; jobId: string };

export interface ShellProps {
  meta: Meta;
  schema: Schema;
  references: Reference[];
}

const SETUP: Moment = { kind: "setup" };
/** Phase 2 has no follow-ups to a running design (Phases 3 and 5 add them), so the moment locks both inputs. */
export const DESIGNING_COMPOSER_REASON =
  "A design is running; follow-ups come in a later version. New design starts over.";
export const DESIGNING_SHEET_REASON = "Read-only while the design runs. New design starts over.";
const NO_SERVER_ERRORS: ServerFieldErrors = new Map();
// Task 12 wires the rail's "Running now"; until then the rail shows no jobs and Watch is never offered.
const NO_ACTIVE_JOBS: ActiveJob[] = [];
const ignoreWatch = (): void => undefined;

function missionNameOf(values: Record<string, FieldValue>): string {
  const name = values[MISSION_NAME_KEY];
  return typeof name === "string" ? name : "";
}

function fieldsSetText(state: MissionState): string {
  const count = fieldsSetCount(state);
  if (count === 0) return "all at default";
  return `${count} field${count === 1 ? "" : "s"} set`;
}

interface DesignStartInput {
  state: MissionState;
  dispatch: Dispatch<MissionAction>;
  depth: RunDepth | null;
  model: SheetModel;
  gate: DesignGate;
  scope: MissionScope;
}

/** Design aircraft, its outcomes, and everything they change: the moment, the sheet's collapse and server errors. */
function useDesignStart({ state, dispatch, depth, model, gate, scope }: DesignStartInput) {
  const run = useStartRun();
  const [moment, setMoment] = useState<Moment>(SETUP);
  const [sheetCollapsed, setSheetCollapsed] = useState(false);
  const [serverErrors, setServerErrors] = useState<ServerFieldErrors>(NO_SERVER_ERRORS);
  // A blocked press on a collapsed sheet: expand it, then show the first problem once its fields are on the page.
  const [isFocusPending, setFocusPending] = useState(false);
  const { showFirstProblem } = gate;

  useEffect(() => {
    if (!isFocusPending || sheetCollapsed) return;
    setFocusPending(false);
    showFirstProblem();
  }, [isFocusPending, sheetCollapsed, showFirstProblem]);

  const onBlocked = useCallback((): void => {
    if (showFirstProblem()) return;
    setSheetCollapsed(false);
    setFocusPending(true);
  }, [showFirstProblem]);

  const onStart = async (): Promise<void> => {
    if (depth === null) return; // the gate blocks Design without a depth; this keeps the type honest
    // A press that re-enters before React re-renders must not renew the scope: that would abort the accepted POST.
    if (run.isStarting()) return;
    const body = buildRunRequest(state, depth);
    setServerErrors(NO_SERVER_ERRORS);
    // A start renews the mission's scope; New design renews it again, and this start's answer is then dropped.
    const signal = scope.renew();
    const outcome = await run.start(body, signal);
    if (signal.aborted) return;
    if (outcome.kind === "started") {
      setMoment({ kind: "designing", jobId: outcome.jobId });
      setSheetCollapsed(true);
    } else if (outcome.kind === "clarification") {
      dispatch({ type: "agentMessage", text: outcome.text });
    } else {
      // Every field error is listed in the thread; those that name a sheet field are also marked on that field.
      const { onFields } = splitFieldErrors(outcome.details, model, body.requirements);
      setServerErrors(onFields);
      if (onFields.size > 0) setSheetCollapsed(false);
      dispatch({ type: "error", message: outcome.message, details: outcome.details });
    }
  };

  const newDesign = (): void => {
    // Cancels a parse, preview or start still in flight; their late answers are dropped. A start the server has
    // already accepted keeps running there regardless, and shows up in the rail's history.
    scope.renew();
    dispatch({ type: "newDesign" });
    setMoment(SETUP);
    setSheetCollapsed(false);
    setServerErrors(NO_SERVER_ERRORS);
  };

  const toggleSheet = (): void => setSheetCollapsed((collapsed) => !collapsed);

  return { busy: run.busy, moment, sheetCollapsed, serverErrors, onBlocked, onStart, newDesign, toggleSheet };
}

export function Shell({ meta, schema, references }: ShellProps): JSX.Element {
  const [state, dispatch] = useReducer(missionReducer, schema, initMission);
  const model = useMemo(() => buildSheetModel(schema), [schema]);
  const groups = useMemo(() => buildAssumptionGroups(schema), [schema]);
  const knownKeys = useMemo(() => new Set(Object.keys(schema.defaults)), [schema]);
  const [depth, setDepth] = useState<RunDepth | null>(() => defaultDepth(meta.depths));
  const scope = useMissionScope();
  const chat = useMissionChat(dispatch, knownKeys, scope);
  const gate = useDesignGate({ model, values: state.values, groups, assumptions: state.assumptions, depth,
    parsePending: chat.pending });
  const design = useDesignStart({ state, dispatch, depth, model, gate, scope });
  const history = useRunHistory();
  const sheetErrors = useMemo(() => withServerErrors(gate.sheetErrors, design.serverErrors, state.values),
    [gate.sheetErrors, design.serverErrors, state.values]);

  const isSetup = design.moment.kind === "setup";
  const missionName = missionNameOf(state.values);
  const designButton = (
    // While a parse is in flight there is no problem to show: the reason says to wait.
    <DesignButton blocker={gate.blocker} busy={design.busy} onStart={() => void design.onStart()}
      onBlocked={chat.busy ? undefined : design.onBlocked} />
  );
  const onEdit = (key: string, value: FieldValue): void => {
    if (!isSetup) return; // the sheet is read-only while designing
    dispatch({ type: "edit", changes: editsFor(key, value, schema.payloads, knownKeys) });
  };

  return (
    <div className="shell" data-sheet={design.sheetCollapsed ? "collapsed" : "open"}>
      <LeftRail draftName={missionName} history={history.items} historyError={history.error}
        historyHasMore={history.hasMore} meta={meta} onNewDesign={design.newDesign}
        activeJobs={NO_ACTIVE_JOBS} activeJobsError={null} watchingJobId={null} onWatch={ignoreWatch} />
      <div className="shell-center">
        <TopBar missionName={missionName} draft={isSetup} design={isSetup ? designButton : null} />
        <main className="shell-main">
          <div className="shell-scroll">
            {design.moment.kind === "designing" ? (
              <DesigningPlaceholder jobId={design.moment.jobId} />
            ) : (
              <Thread entries={state.thread} model={model} canUndo={(id) => canUndo(state, id)}
                onUndo={(entryId) => dispatch({ type: "undo", entryId })}
                welcome={<ReferenceGallery references={references}
                  onPick={(reference) => dispatch({ type: "applyReference", reference })}
                  onStartBlank={() => dispatch({ type: "applyDefaults" })} />} />
            )}
          </div>
          <Composer maxChars={schema.limits.description_max_chars} llm={meta.llm} busy={chat.busy || design.busy}
            preview={chat.preview} previewError={chat.previewError} onPreview={(text) => void chat.runPreview(text)}
            onSend={chat.send} lockedReason={isSetup ? null : DESIGNING_COMPOSER_REASON} />
        </main>
      </div>
      <MissionSheet model={model} values={state.values} origins={state.origins} errors={sheetErrors} onEdit={onEdit}
        collapsed={design.sheetCollapsed} onToggleCollapsed={design.toggleSheet}
        readOnlyReason={isSetup ? null : DESIGNING_SHEET_REASON}
        footer={(
          <>
            <DepthPicker depths={meta.depths} value={depth} onChange={setDepth} />
            <span className="sheet-set-count">{fieldsSetText(state)}</span>
            {isSetup && designButton}
          </>
        )}>
        <MissionAssumptions groups={groups} state={state} dispatch={dispatch} errors={gate.assumptionErrors} />
      </MissionSheet>
    </div>
  );
}

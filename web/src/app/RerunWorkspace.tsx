/**
 * The shell's two columns while a run is edited and re-run: the re-run screen, and the mission sheet over the re-run's
 * own values, marked against the run. It mounts when the re-run opens and goes when it is left, and its edits with it;
 * the mission draft is never read or written here.
 */
import { useMemo } from "react";

import type { Meta, Schema } from "../api/types";
import { countOf } from "../format/text";
import type { MissionScope } from "../mission/missionScope";
import { firstChangedId } from "../rerun/firstChanged";
import { knobInputId } from "../rerun/KnobBoxes";
import { depthLine, knobsBlocker, REVIEW_BUSY_LABEL, REVIEW_LABEL } from "../rerun/rerunCopy";
import { knobErrors } from "../rerun/rerunState";
import { RERUN_HEADING_ID, RerunScreen } from "../rerun/RerunScreen";
import { kitProblems, problemErrors, type ProblemFields } from "../rerun/serverProblems";
import { type Rerun, useRerun } from "../rerun/useRerun";
import { DepthPicker } from "../run/DepthPicker";
import { DesignButton } from "../run/DesignButton";
import { defaultDepth } from "../run/designRules";
import { focusFieldById } from "../run/focusField";
import { useDesignGate } from "../run/useDesignGate";
import type { AssumptionGroupModel } from "../sheet/assumptionModel";
import { AssumptionsSection } from "../sheet/AssumptionsSection";
import { KitDamagedNote, KitNote } from "../sheet/KitDamagedNote";
import { KitSection } from "../sheet/KitSection";
import { MissionSheet } from "../sheet/MissionSheet";
import { editsFor } from "../sheet/payloadFill";
import { wordsFor } from "../sheet/rowMarks";
import type { SheetModel } from "../sheet/sheetModel";
import { withServerKitErrors } from "./serverKitErrors";
import { TopBar } from "./TopBar";
import { sheetReadOnlyReason, type Moment, type RunMoment } from "./useRunMoment";

interface RerunWorkspaceProps {
  moment: Extract<Moment, { kind: "rerun" }>;
  meta: Meta;
  schema: Schema;
  model: SheetModel;
  groups: AssumptionGroupModel[];
  knownKeys: ReadonlySet<string>;
  scope: MissionScope;
  design: RunMoment;
  /** The re-run was left while it was starting: the server may have taken it, so list it. */
  onLeftStarting: () => void;
}

/** The marks of the sheet and the knobs, and what stands in the way of a review. A depth problem never does. */
function useRerunGate({ state, problems }: Rerun, { schema, model, groups, design }: RerunWorkspaceProps) {
  const { draft } = state;
  const gate = useDesignGate({ model, values: state.values, groups, assumptions: state.assumptions,
    depth: state.depth ?? draft.depth.recorded, kitForm: schema.fabrication.form, kit: state.kit,
    locked: draft.locked });
  const badKnobs = knobErrors(state);
  // The page's own errors win over the server's about the same field.
  const errors = {
    sheet: new Map([...problemErrors(problems, "values"), ...gate.sheetErrors]),
    assumptions: new Map([...problemErrors(problems, "assumptions"), ...gate.assumptionErrors]),
    knobs: new Map([...problemErrors(problems, "knobs"), ...badKnobs]),
    kit: withServerKitErrors(gate.kitErrors, kitProblems(problems)),
  };
  const [badKnob] = badKnobs.keys();
  const blocker = gate.blocker ?? (badKnob === undefined ? null : knobsBlocker(countOf(badKnobs.size, "field")));
  const onBlocked = (): void => {
    if (gate.blocker !== null) design.showOnSheet(gate.showFirstProblem);
    else if (badKnob !== undefined) focusFieldById(knobInputId(badKnob));
  };
  return { errors, blocker, onBlocked };
}

export function RerunWorkspace(props: RerunWorkspaceProps): JSX.Element {
  const { moment, meta, schema, model, groups, knownKeys, scope, design, onLeftStarting } = props;
  const { draft, missionName } = moment;
  const kitForm = schema.fabrication.form;
  const fields = useMemo((): ProblemFields => ({ values: [...model.byKey.values()],
    assumptions: groups.flatMap((group) => group.fields), knobs: draft.knobs, kitForm }),
  [model, groups, draft, kitForm]);
  const rerun = useRerun({ draft, defaultDepth: defaultDepth(meta.depths), fields, scope,
    onStarted: design.rerunStarted, onLeftStarting, onProblems: design.expandSheet });
  const { state, edit } = rerun;
  const { errors, blocker, onBlocked } = useRerunGate(rerun, props);
  const hasReview = state.review !== null;
  const isDepthRecorded = draft.depth.recorded !== null;
  const chosenDepth = meta.depths.find(({ id }) => id === state.depth)?.label;

  const reviewButton = (
    <DesignButton label={REVIEW_LABEL} busyLabel={REVIEW_BUSY_LABEL} blocker={blocker} busy={rerun.isReviewing}
      onStart={rerun.review} onBlocked={onBlocked} />
  );
  const onEditValues = (): void => {
    edit({ type: "editValues" });
    const id = firstChangedId(state, model, groups, kitForm);
    // Once the sheet can be edited again: until then none of its fields takes the focus.
    design.openSheetAt(() => { if (id === null || !focusFieldById(id)) focusFieldById(RERUN_HEADING_ID); });
  };

  return (
    <div className="shell-rerun" onInput={rerun.onTyping}>
      <div className="shell-center">
        <TopBar missionName={missionName} draft={false} design={null} />
        <main className="shell-main">
          <div className="shell-scroll">
            <RerunScreen rerun={rerun} draft={draft} missionName={missionName}
              depthText={isDepthRecorded ? draft.depth.text : chosenDepth ?? ""} knobErrors={errors.knobs}
              reviewButton={reviewButton} onEditValues={onEditValues} onCancel={design.cancelRerun} />
          </div>
        </main>
      </div>
      <MissionSheet model={model} values={state.values} origins={{}} errors={errors.sheet}
        runMarks={{ values: draft.run.requirements, start: draft.sheet.requirements, locked: draft.locked }}
        onEdit={(key, value) => { edit({ type: "edit", changes: editsFor(key, value, schema.payloads, knownKeys) }); }}
        collapsed={design.sheetCollapsed} onToggleCollapsed={design.toggleSheet}
        readOnlyReason={sheetReadOnlyReason(moment, hasReview)}
        footer={(
          <>
            {isDepthRecorded ? <p className="sheet-depth">{depthLine(draft.depth.text)}</p> : (
              <>
                <DepthPicker depths={meta.depths} value={state.depth}
                  onChange={(depth) => { edit({ type: "setDepth", depth }); }} />
                <p className="sheet-depth">{draft.depth.text}</p>
              </>
            )}
            {!hasReview && reviewButton}
          </>
        )}>
        <AssumptionsSection groups={groups} values={state.assumptions} defaults={draft.run.design_assumptions}
          start={draft.sheet.design_assumptions} errors={errors.assumptions}
          words={wordsFor(draft.assumptions_note)} locked={draft.locked}
          onChange={(key, value) => { edit({ type: "setAssumption", key, value }); }}
          onReset={() => { edit({ type: "resetAssumptions" }); }} />
        {kitForm !== null && state.kit !== null && draft.run.kit !== null && (
          <KitSection form={kitForm} kit={state.kit} base={draft.run.kit} errors={errors.kit}
            words={wordsFor(draft.kit_note)}
            onChange={(kit) => { edit({ type: "setKit", kit }); }} onReset={() => { edit({ type: "resetKit" }); }} />
        )}
        {kitForm !== null && draft.run.kit === null && draft.kit_note !== null && <KitNote text={draft.kit_note} />}
        {schema.fabrication.is_form_damaged && <KitDamagedNote isRerun />}
      </MissionSheet>
    </div>
  );
}

import type { KitFormSchema } from "../api/types";
import { effectiveValues } from "../sheet/arkStack";
import { assumptionInputId, type AssumptionGroupModel } from "../sheet/assumptionModel";
import { firstChangedKitId } from "../sheet/kitModel";
import { isChangedFromRun } from "../sheet/rowMarks";
import { fieldInputId, type SheetModel } from "../sheet/sheetModel";
import { knobInputId } from "./KnobBoxes";
import { isKnobChanged, type RerunState } from "./rerunState";

/** Its input id, among the values on the sheet, in the order shown. */
function firstChangedOnSheet({ draft: { run }, values, assumptions, kit }: RerunState, model: SheetModel,
  groups: readonly AssumptionGroupModel[], kitForm: KitFormSchema | null): string | null {
  const shown = effectiveValues(values);
  const field = model.sections.flatMap((section) => section.fields)
    .find((f) => isChangedFromRun(f, shown[f.key] ?? null, run.requirements[f.key] ?? null));
  if (field !== undefined) return fieldInputId(field.key);
  const assumption = groups.flatMap((group) => group.fields)
    .find(({ key }) => !Object.is(assumptions[key], run.design_assumptions[key]));
  if (assumption !== undefined) return assumptionInputId(assumption.key);
  return kitForm === null || kit === null || run.kit === null ? null : firstChangedKitId(kitForm, kit, run.kit);
}

/** The input id of the first value that differs from the run's: on the sheet, else a solver setting; or null. */
export function firstChangedId(state: RerunState, model: SheetModel, groups: readonly AssumptionGroupModel[],
  kitForm: KitFormSchema | null): string | null {
  const onSheet = firstChangedOnSheet(state, model, groups, kitForm);
  if (onSheet !== null) return onSheet;
  const knob = state.draft.knobs.find((field) => isKnobChanged(field, state.knobs[field.key] ?? null));
  return knob === undefined ? null : knobInputId(knob.key);
}

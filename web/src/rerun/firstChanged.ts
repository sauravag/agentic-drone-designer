import type { KitFormSchema } from "../api/types";
import { effectiveValues } from "../sheet/arkStack";
import { assumptionInputId, type AssumptionGroupModel } from "../sheet/assumptionModel";
import { firstChangedKitId } from "../sheet/kitModel";
import { isChangedFromRun } from "../sheet/rowMarks";
import { fieldInputId, type SheetModel } from "../sheet/sheetModel";
import type { RerunState } from "./rerunState";

/** The input id of the first value on the sheet that differs from the run's, in the order shown, or null. */
export function firstChangedId({ draft: { run }, values, assumptions, kit }: RerunState, model: SheetModel,
  groups: readonly AssumptionGroupModel[], kitForm: KitFormSchema | null): string | null {
  const shown = effectiveValues(values);
  const field = model.sections.flatMap((section) => section.fields)
    .find((f) => isChangedFromRun(f, shown[f.key] ?? null, run.requirements[f.key] ?? null));
  if (field !== undefined) return fieldInputId(field.key);
  const assumption = groups.flatMap((group) => group.fields)
    .find(({ key }) => !Object.is(assumptions[key], run.design_assumptions[key]));
  if (assumption !== undefined) return assumptionInputId(assumption.key);
  return kitForm === null ? null : firstChangedKitId(kitForm, kit, run.kit);
}

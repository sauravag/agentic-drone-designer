/** When "Design aircraft" may start a run, and which depth to offer first. Pure: no React, no DOM. */
import type { DepthOption, RunDepth } from "../api/types";
import { assumptionInputId, type AssumptionGroupModel } from "../sheet/assumptionModel";
import { fieldInputId, type SheetModel } from "../sheet/sheetModel";

export const NO_DEPTH_MESSAGE = "No depth can run on this machine.";

/** The most thorough depth this machine can run: the last available one in the API's order (spec decision 5). */
export function defaultDepth(depths: readonly DepthOption[]): RunDepth | null {
  const available = depths.filter((depth) => depth.available);
  return available.length === 0 ? null : available[available.length - 1]!.id;
}

/** Why Design is blocked, in words, or null when it may start. `invalidCount` covers sheet fields and assumptions. */
export function designBlocker(invalidCount: number, depth: RunDepth | null): string | null {
  if (invalidCount > 0) return `Fix ${invalidCount} field${invalidCount === 1 ? "" : "s"} on the sheet first.`;
  if (depth === null) return NO_DEPTH_MESSAGE;
  return null;
}

/** The input id of the first invalid field as shown: sheet sections top to bottom, then the assumptions. */
export function firstInvalidFieldId(
  model: SheetModel,
  sheetErrors: ReadonlyMap<string, string>,
  groups: readonly AssumptionGroupModel[],
  assumptionErrors: ReadonlyMap<string, string>,
): string | null {
  const sheetKey = model.sections.flatMap((s) => s.fields).find((field) => sheetErrors.has(field.key))?.key;
  if (sheetKey !== undefined) return fieldInputId(sheetKey);
  const assumptionKey = groups.flatMap((g) => g.fields).find((field) => assumptionErrors.has(field.key))?.key;
  return assumptionKey === undefined ? null : assumptionInputId(assumptionKey);
}

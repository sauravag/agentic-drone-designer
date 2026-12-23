/** When "Design aircraft" may start a run, and which depth to offer first. Pure: no React, no DOM. */
import type { DepthOption, RunDepth } from "../api/types";
import type { ParseKind } from "../composer/useMissionChat";
import { assumptionInputId, type AssumptionField, type AssumptionGroupModel } from "../sheet/assumptionModel";
import { kitInputId } from "../sheet/kitModel";
import { fieldInputId, type SheetModel } from "../sheet/sheetModel";
import { countOf } from "../format/text";

export const NO_DEPTH_MESSAGE = "No depth can run on this machine.";
export const PARSE_PENDING_REASON = "Waiting for the description to be read…";
export const PREVIEW_PENDING_REASON = "Waiting for the description preview…";

/** The most thorough depth this machine can run: the last available one in the API's order (spec decision 5). */
export function defaultDepth(depths: readonly DepthOption[]): RunDepth | null {
  const available = depths.filter((depth) => depth.available);
  return available.length === 0 ? null : available[available.length - 1]!.id;
}

/**
 * Why Design is blocked, in words, or null when it may start. `invalidCount` covers sheet fields, assumptions and
 * the kit. A parse in flight comes first: its answer is about to change the sheet, so a run must not start from the old one.
 */
export function designBlocker(
  invalidCount: number,
  depth: RunDepth | null,
  parsePending: ParseKind | null = null,
): string | null {
  if (parsePending === "send") return PARSE_PENDING_REASON;
  if (parsePending === "preview") return PREVIEW_PENDING_REASON;
  if (invalidCount > 0) return `Fix ${countOf(invalidCount, "field")} on the sheet first.`;
  if (depth === null) return NO_DEPTH_MESSAGE;
  return null;
}

/** The input id of the first invalid field as shown: sheet sections top to bottom, the assumptions, then the kit. */
export function firstInvalidFieldId(
  model: SheetModel,
  sheetErrors: ReadonlyMap<string, string>,
  groups: readonly AssumptionGroupModel[],
  assumptionErrors: ReadonlyMap<string, string>,
  kitFields: readonly AssumptionField[] = [],
  kitErrors: ReadonlyMap<string, string> = new Map(),
): string | null {
  const sheetKey = model.sections.flatMap((s) => s.fields).find((field) => sheetErrors.has(field.key))?.key;
  if (sheetKey !== undefined) return fieldInputId(sheetKey);
  const assumptionKey = groups.flatMap((g) => g.fields).find((field) => assumptionErrors.has(field.key))?.key;
  if (assumptionKey !== undefined) return assumptionInputId(assumptionKey);
  const kitKey = kitFields.find((field) => kitErrors.has(field.key))?.key;
  return kitKey === undefined ? null : kitInputId(kitKey);
}

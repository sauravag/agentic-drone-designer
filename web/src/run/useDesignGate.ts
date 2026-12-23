import { useCallback, useMemo } from "react";

import type { FieldValue, KitForm, KitFormSchema, RunDepth } from "../api/types";
import { assumptionErrors, type AssumptionGroupModel } from "../sheet/assumptionModel";
import { kitErrors } from "../sheet/kitModel";
import type { SheetModel } from "../sheet/sheetModel";
import { sheetErrors } from "../sheet/validate";
import type { ParseKind } from "../composer/useMissionChat";
import { designBlocker, firstInvalidFieldId } from "./designRules";
import { focusFieldById } from "./focusField";

export interface DesignGateInput {
  model: SheetModel;
  values: Record<string, FieldValue>;
  groups: readonly AssumptionGroupModel[];
  assumptions: Record<string, number | null>;
  depth: RunDepth | null;
  /** The parse in flight, if any: Design waits for its answer. */
  parsePending?: ParseKind | null;
  /** The laser kit's form and settings; left out, or null, when the schema has none. */
  kitForm?: KitFormSchema | null;
  kit?: KitForm | null;
  /** Key -> why a re-run cannot change it. The person could not fix such a value here, so it never blocks. */
  locked?: Readonly<Record<string, string>>;
}

export interface DesignGate {
  sheetErrors: ReadonlyMap<string, string>;
  assumptionErrors: ReadonlyMap<string, string>;
  kitErrors: ReadonlyMap<string, string>;
  /**
   * Why Design is blocked, or null. Any invalid sheet field, assumption or kit setting blocks it, so `buildRunRequest`
   * never throws.
   */
  blocker: string | null;
  /**
   * For a press on a blocked Design: focuses the first invalid field, on the sheet, in the assumptions or in the kit.
   * False when nothing is invalid or the field is not on the page (a collapsed sheet): expand the sheet, then call it
   * again.
   */
  showFirstProblem: () => boolean;
}

const NO_ERRORS: ReadonlyMap<string, string> = new Map();

function withoutLocked(errors: ReadonlyMap<string, string>,
  locked: Readonly<Record<string, string>> | undefined): ReadonlyMap<string, string> {
  return locked === undefined ? errors : new Map([...errors].filter(([key]) => !Object.hasOwn(locked, key)));
}

export function useDesignGate(input: DesignGateInput): DesignGate {
  const { model, values, groups, assumptions, depth, parsePending = null, kitForm = null, kit = null, locked } = input;
  const sheet = useMemo(() => withoutLocked(sheetErrors(model, values), locked), [model, values, locked]);
  const assumption = useMemo(() => withoutLocked(assumptionErrors(groups, assumptions), locked),
    [groups, assumptions, locked]);
  const kitProblems = useMemo(() => (kitForm === null || kit === null ? NO_ERRORS : kitErrors(kitForm, kit)),
    [kitForm, kit]);
  const blocker = designBlocker(sheet.size + assumption.size + kitProblems.size, depth, parsePending);

  const showFirstProblem = useCallback((): boolean => {
    const id = firstInvalidFieldId(model, sheet, groups, assumption, kitProblems);
    return id !== null && focusFieldById(id);
  }, [model, sheet, groups, assumption, kitProblems]);

  return { sheetErrors: sheet, assumptionErrors: assumption, kitErrors: kitProblems, blocker, showFirstProblem };
}

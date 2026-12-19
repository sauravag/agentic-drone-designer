import { useCallback, useMemo } from "react";

import type { FieldValue, RunDepth } from "../api/types";
import { assumptionErrors, type AssumptionGroupModel } from "../sheet/assumptionModel";
import type { SheetModel } from "../sheet/sheetModel";
import { sheetErrors } from "../sheet/validate";
import { designBlocker, firstInvalidFieldId } from "./designRules";
import { focusFieldById } from "./focusField";

export interface DesignGateInput {
  model: SheetModel;
  values: Record<string, FieldValue>;
  groups: readonly AssumptionGroupModel[];
  assumptions: Record<string, number | null>;
  depth: RunDepth | null;
  /** True while a description is being parsed: Design waits for its answer. */
  isParsing?: boolean;
}

export interface DesignGate {
  sheetErrors: ReadonlyMap<string, string>;
  assumptionErrors: ReadonlyMap<string, string>;
  /** Why Design is blocked, or null. Any invalid sheet field or assumption blocks it, so `buildRunRequest` never throws. */
  blocker: string | null;
  /**
   * For a press on a blocked Design: focuses the first invalid field, on the sheet or in the assumptions. False when
   * nothing is invalid or the field is not on the page (a collapsed sheet): expand the sheet, then call it again.
   */
  showFirstProblem: () => boolean;
}

export function useDesignGate({ model, values, groups, assumptions, depth, isParsing = false }: DesignGateInput):
  DesignGate {
  const sheet = useMemo(() => sheetErrors(model, values), [model, values]);
  const assumption = useMemo(() => assumptionErrors(groups, assumptions), [groups, assumptions]);
  const blocker = designBlocker(sheet.size + assumption.size, depth, isParsing);

  const showFirstProblem = useCallback((): boolean => {
    const id = firstInvalidFieldId(model, sheet, groups, assumption);
    return id !== null && focusFieldById(id);
  }, [model, sheet, groups, assumption]);

  return { sheetErrors: sheet, assumptionErrors: assumption, blocker, showFirstProblem };
}

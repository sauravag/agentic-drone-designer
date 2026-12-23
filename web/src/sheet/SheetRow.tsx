import type { ReactNode } from "react";

import type { Origin } from "../api/types";
import { assumptionBoundsText, type AssumptionField } from "./assumptionModel";
import { LockedControl } from "./LockedControl";
import { NumberInput } from "./NumberInput";
import { numberTexts } from "./rowMarks";
import type { NumberSheetField } from "./sheetModel";

/** Shared attributes every control gets: its id, invalid state and descriptions. */
export interface ControlProps {
  id: string;
  invalid: boolean;
  describedBy: string;
}

export interface SheetRowProps {
  inputId: string;
  label: string;
  origin: Origin;
  /** The origin in words, so it never rests on colour alone. */
  originText: string;
  /** True when `originText` says what the run's value was: the control's description then says it too. */
  saysWas?: boolean;
  bounds?: string | null;
  help?: string | null;
  error: string | null;
  /** Why the value cannot be changed here; null, or left out, when it can. */
  lockedReason?: string | null;
  children: (control: ControlProps) => ReactNode;
}

/** One sheet row: label, origin in words, bounds, the control, any help, any error and any reason it is locked. */
export function SheetRow(props: SheetRowProps) {
  const { inputId, label, origin, originText, saysWas = false, bounds = null, help = null, error, lockedReason = null,
    children } = props;
  const originId = `${inputId}-origin`;
  const boundsId = `${inputId}-bounds`;
  const helpId = `${inputId}-help`;
  const errorId = `${inputId}-error`;
  const lockedId = `${inputId}-locked`;
  // Only ids that exist on the page.
  const describedBy = [saysWas ? originId : null, bounds !== null ? boundsId : null, help !== null ? helpId : null,
    error !== null ? errorId : null, lockedReason !== null ? lockedId : null]
    .filter((id): id is string => id !== null)
    .join(" ");
  return (
    <div className="sheet-row" data-origin={origin} data-was={saysWas ? "" : undefined}>
      <div className="sheet-row-text">
        <label htmlFor={inputId}>{label}</label>
        <span className="sheet-row-meta">
          <span id={saysWas ? originId : undefined} className="sheet-origin">{originText}</span>
          {bounds !== null && <span id={boundsId} className="sheet-bounds mono">{bounds}</span>}
        </span>
      </div>
      <div className="sheet-control">{children({ id: inputId, invalid: error !== null, describedBy })}</div>
      {help !== null && <p id={helpId} className="sheet-help">{help}</p>}
      {/* Not an alert: the input's description carries it (aria-invalid + aria-describedby), and a server error is
          already announced by the thread's log, so one error is never read twice. */}
      {error !== null && <p id={errorId} className="sheet-error">{error}</p>}
      {lockedReason !== null && <p id={lockedId} className="sheet-help">{lockedReason}</p>}
    </div>
  );
}

/** What a section calls a value that is the base's, one that is not, and the button that puts them all back. */
export interface SectionWords {
  same: string;
  /** `same` after a count, in a summary ("16 at default"); left out when it reads the same. */
  sameCounted?: string;
  changed: string;
  /** `changed` with the base's value, where that is worth saying: against a run, not against the defaults. */
  changedFrom?: (was: string) => string;
  reset: string;
}

export const DEFAULT_WORDS: SectionWords = {
  same: "default", sameCounted: "at default", changed: "edited", reset: "Reset to defaults",
};

type OriginProps = Pick<SheetRowProps, "origin" | "originText" | "saysWas">;

/**
 * The origin attributes of something that either is the base's or was changed. `was` is the base's value in words, for
 * words that say it.
 */
export function changedOrigin(changed: boolean, words: SectionWords, was: string | null = null): OriginProps {
  if (!changed) return { origin: "default", originText: words.same };
  if (words.changedFrom === undefined || was === null) return { origin: "user", originText: words.changed };
  return { origin: "user", originText: words.changedFrom(was), saysWas: true };
}

export interface NumberRowProps {
  inputId: string;
  field: AssumptionField;
  value: number | null;
  changed: boolean;
  /** What `changed` compares with. */
  base: number | null;
  /** Shows every digit; else a long number that nobody typed shows six. */
  isExact: boolean;
  words: SectionWords;
  help?: string | null;
  error: string | null;
  lockedReason?: string | null;
  onChange: (value: number | null) => void;
}

/** A number with a default: the row of the design assumptions and of the laser kit's settings. */
export function NumberRow(props: NumberRowProps) {
  const { inputId, field, value, changed, base, isExact, words, help, error, lockedReason = null, onChange } = props;
  const asField: NumberSheetField = { ...field, kind: "number", format: null };
  const { text, was } = numberTexts(asField, value, base, isExact);
  return (
    <SheetRow inputId={inputId} label={field.label} {...changedOrigin(changed, words, was)}
      bounds={assumptionBoundsText(field)} help={help} error={error} lockedReason={lockedReason}>
      {(control) => (lockedReason !== null
        ? <LockedControl {...control} text={text} />
        : <NumberInput {...control} value={value} text={text} onCommit={onChange} />)}
    </SheetRow>
  );
}

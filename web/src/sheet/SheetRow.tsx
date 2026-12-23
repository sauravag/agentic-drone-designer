import type { ReactNode } from "react";

import type { Origin } from "../api/types";
import { assumptionBoundsText, type AssumptionField } from "./assumptionModel";
import { NumberInput } from "./NumberInput";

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
  bounds?: string | null;
  help?: string | null;
  error: string | null;
  children: (control: ControlProps) => ReactNode;
}

/** One sheet row: label, origin in words, bounds, the control, any help and any error. */
export function SheetRow(props: SheetRowProps) {
  const { inputId, label, origin, originText, bounds = null, help = null, error, children } = props;
  const boundsId = `${inputId}-bounds`;
  const helpId = `${inputId}-help`;
  const errorId = `${inputId}-error`;
  // Only ids that exist on the page.
  const describedBy = [bounds !== null ? boundsId : null, help !== null ? helpId : null,
    error !== null ? errorId : null]
    .filter((id): id is string => id !== null)
    .join(" ");
  return (
    <div className="sheet-row" data-origin={origin}>
      <div className="sheet-row-text">
        <label htmlFor={inputId}>{label}</label>
        <span className="sheet-row-meta">
          <span className="sheet-origin">{originText}</span>
          {bounds !== null && <span id={boundsId} className="sheet-bounds mono">{bounds}</span>}
        </span>
      </div>
      <div className="sheet-control">{children({ id: inputId, invalid: error !== null, describedBy })}</div>
      {help !== null && <p id={helpId} className="sheet-help">{help}</p>}
      {/* Not an alert: the input's description carries it (aria-invalid + aria-describedby), and a server error is
          already announced by the thread's log, so one error is never read twice. */}
      {error !== null && <p id={errorId} className="sheet-error">{error}</p>}
    </div>
  );
}

/** What a section calls a value that is the base's, one that is not, and the button that puts them all back. */
export interface SectionWords {
  same: string;
  changed: string;
  reset: string;
}

export const DEFAULT_WORDS: SectionWords = { same: "default", changed: "edited", reset: "Reset to defaults" };

/** The origin attributes of something that either is the base's or was changed by the person. */
export function changedOrigin(changed: boolean, words: SectionWords): Pick<SheetRowProps, "origin" | "originText"> {
  return changed ? { origin: "user", originText: words.changed } : { origin: "default", originText: words.same };
}

export interface NumberRowProps {
  inputId: string;
  field: AssumptionField;
  value: number | null;
  changed: boolean;
  words: SectionWords;
  help?: string | null;
  error: string | null;
  onChange: (value: number | null) => void;
}

/** A number with a default: the row of the design assumptions and of the laser kit's settings. */
export function NumberRow({ inputId, field, value, changed, words, help, error, onChange }: NumberRowProps) {
  return (
    <SheetRow inputId={inputId} label={field.label} {...changedOrigin(changed, words)}
      bounds={assumptionBoundsText(field)} help={help} error={error}>
      {(control) => <NumberInput {...control} value={value} format={null} onCommit={onChange} />}
    </SheetRow>
  );
}

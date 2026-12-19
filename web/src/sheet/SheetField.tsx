import { useState, type ChangeEvent, type KeyboardEvent } from "react";

import type { ChoiceOption, FieldValue, Origin } from "../api/types";
import { boundText } from "../format/number";
import { NumberInput } from "./NumberInput";
import { fieldInputId, type SheetField as SheetFieldModel } from "./sheetModel";

/** Each origin in words, so it never rests on colour alone. */
export const ORIGIN_WORDS: Record<Origin, string> = {
  chat: "from chat",
  user: "edited",
  reference: "reference",
  default: "default",
};

/** The select value for a current value that is not among the options. */
const NOT_LISTED = "not-listed";

export interface SheetFieldProps {
  field: SheetFieldModel;
  value: FieldValue;
  origin: Origin;
  error: string | null;
  onCommit: (value: FieldValue) => void;
}

/** Shared attributes every control gets: its id, invalid state and descriptions. */
interface ControlProps {
  id: string;
  invalid: boolean;
  describedBy: string;
}

function boundsText(min: number | null, max: number | null): string | null {
  if (min !== null && max !== null) return `${boundText(min)}–${boundText(max)}`;
  if (min !== null) return `≥ ${boundText(min)}`;
  if (max !== null) return `≤ ${boundText(max)}`;
  return null;
}

interface ChoiceControlProps extends ControlProps {
  options: ChoiceOption[];
  value: FieldValue;
  onCommit: (value: FieldValue) => void;
}

/** Option values are array indexes, so a number option commits as a number, not as the string the DOM gives. */
function ChoiceControl({ id, invalid, describedBy, options, value, onCommit }: ChoiceControlProps) {
  const index = options.findIndex((option) => option.value === value);
  const onChange = (event: ChangeEvent<HTMLSelectElement>): void => {
    const picked = options[Number(event.target.value)];
    if (picked !== undefined) onCommit(picked.value);
  };
  return (
    <select id={id} value={index === -1 ? NOT_LISTED : String(index)} aria-invalid={invalid}
      aria-describedby={describedBy || undefined} onChange={onChange}>
      {index === -1 && <option value={NOT_LISTED} disabled>{`${String(value)} (not in the list)`}</option>}
      {options.map((option, i) => <option key={i} value={String(i)}>{option.label}</option>)}
    </select>
  );
}

interface TextControlProps extends ControlProps {
  value: string;
  maxLength: number | null;
  onCommit: (value: string) => void;
}

/** Keeps the typed text locally and commits it on blur or Enter when it changed; Escape puts the value back. */
function TextControl({ id, invalid, describedBy, value, maxLength, onCommit }: TextControlProps) {
  const [draft, setDraft] = useState<string>(value);
  // True from the person's first keystroke until they commit, leave or press Escape.
  const [isTyping, setTyping] = useState(false);
  // Re-seed during render, not in an effect: the box never shows a stale draft that a blur could commit. A draft the
  // person is still typing survives an outside write (a parse); leaving commits it, Escape shows the store's value.
  const [seenValue, setSeenValue] = useState<string>(value);
  if (seenValue !== value) {
    setSeenValue(value);
    if (!isTyping) setDraft(value);
  }
  const commit = (): void => {
    setTyping(false);
    if (draft !== value) onCommit(draft);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>): void => {
    if (event.key === "Enter") commit();
    if (event.key === "Escape") {
      setTyping(false);
      setDraft(value);
    }
  };
  const onChange = (event: ChangeEvent<HTMLInputElement>): void => {
    setTyping(true);
    setDraft(event.target.value);
  };
  return (
    <input id={id} type="text" className="sheet-text" value={draft} maxLength={maxLength ?? undefined}
      aria-invalid={invalid} aria-describedby={describedBy || undefined}
      onChange={onChange} onBlur={commit} onKeyDown={onKeyDown} />
  );
}

type ControlSwitchProps = ControlProps & Pick<SheetFieldProps, "field" | "value" | "onCommit">;

function Control({ field, value, onCommit, ...control }: ControlSwitchProps) {
  switch (field.kind) {
    case "choice":
      return <ChoiceControl {...control} options={field.options} value={value} onCommit={onCommit} />;
    case "boolean":
      return (
        <input id={control.id} type="checkbox" role="switch" className="sheet-switch" checked={value === true}
          aria-invalid={control.invalid} aria-describedby={control.describedBy || undefined}
          onChange={(event) => onCommit(event.target.checked)} />
      );
    case "text":
      return <TextControl {...control} value={typeof value === "string" ? value : ""} maxLength={field.maxLength}
        onCommit={onCommit} />;
    case "number":
      return <NumberInput {...control} value={typeof value === "number" ? value : null} format={field.format}
        onCommit={onCommit} />;
  }
}

/** One sheet row: label, origin in words, bounds for numbers, the control and any error. */
export function SheetField({ field, value, origin, error, onCommit }: SheetFieldProps) {
  const inputId = fieldInputId(field.key);
  const boundsId = `${inputId}-bounds`;
  const errorId = `${inputId}-error`;
  const bounds = field.kind === "number" ? boundsText(field.min, field.max) : null;
  // Only ids that exist on the page: the bounds for numbers, the error while there is one.
  const describedBy = [bounds !== null ? boundsId : null, error !== null ? errorId : null]
    .filter((id): id is string => id !== null)
    .join(" ");

  return (
    <div className="sheet-row" data-origin={origin}>
      <div className="sheet-row-text">
        <label htmlFor={inputId}>{field.label}</label>
        <span className="sheet-row-meta">
          <span className="sheet-origin">{ORIGIN_WORDS[origin]}</span>
          {bounds !== null && <span id={boundsId} className="sheet-bounds mono">{bounds}</span>}
        </span>
      </div>
      <div className="sheet-control">
        <Control id={inputId} invalid={error !== null} describedBy={describedBy} field={field} value={value}
          onCommit={onCommit} />
      </div>
      {/* Not an alert: the input's description carries it (aria-invalid + aria-describedby), and a server error is
          already announced by the thread's log, so one error is never read twice. */}
      {error !== null && <p id={errorId} className="sheet-error">{error}</p>}
    </div>
  );
}

import type { ChangeEvent } from "react";

import type { ChoiceOption, FieldValue, Origin } from "../api/types";
import { boundText, formatFieldValue } from "../format/number";
import { LockedControl } from "./LockedControl";
import { NumberInput } from "./NumberInput";
import { isChangedFromRun, numberTexts, RUN_WORDS, runValueText } from "./rowMarks";
import { fieldInputId, isWithinTolerance, type SheetField as SheetFieldModel } from "./sheetModel";
import { changedOrigin, SheetRow, type ControlProps } from "./SheetRow";
import { TextInput } from "./TextInput";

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
  /** In a re-run, what the row is marked against instead of showing its origin. */
  run?: RunFieldMark | null;
  /** Why a switch does nothing beside the sheet's other values: it is then off, can be reached and says why. */
  overruled?: string | null;
  onCommit: (value: FieldValue) => void;
}

export interface RunFieldMark {
  value: FieldValue;
  /** Where the field started: any other value was typed. */
  start: FieldValue;
  /** Why the field cannot be changed here; null when it can. */
  lockedReason: string | null;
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

interface ControlSwitchProps extends ControlProps, Pick<SheetFieldProps, "field" | "value" | "onCommit"> {
  /** How a number reads. */
  text: string;
  /** The value that runs in place of one within the field's tolerance: the run's, or in a new design the default. */
  anchor: FieldValue | undefined;
  isOverruled: boolean;
}

function Control({ field, value, text, anchor, isOverruled, onCommit, ...control }: ControlSwitchProps) {
  switch (field.kind) {
    case "choice":
      return <ChoiceControl {...control} options={field.options} value={value} onCommit={onCommit} />;
    case "boolean":
      return (
        <input id={control.id} type="checkbox" role="switch" className="sheet-switch" checked={value === true}
          aria-invalid={control.invalid} aria-describedby={control.describedBy || undefined}
          aria-disabled={isOverruled ? true : undefined}
          onChange={(event) => { if (!isOverruled) onCommit(event.target.checked); }} />
      );
    case "text":
      return <TextInput {...control} value={typeof value === "string" ? value : ""} maxLength={field.maxLength}
        onCommit={onCommit} />;
    case "number":
      return <NumberInput {...control} value={typeof value === "number" ? value : null} text={text}
        settle={(typed) => (typeof anchor === "number" && isWithinTolerance(field, typed, anchor) ? anchor : typed)}
        onCommit={onCommit} />;
  }
}

/** One mission field's row, with its bounds when it is a number. */
export function SheetField({ field, value, origin, error, run = null, overruled = null, onCommit }: SheetFieldProps) {
  const bounds = field.kind === "number" ? boundsText(field.min, field.max) : null;
  const isTyped = run === null ? origin === "user" : value !== run.value && value !== run.start;
  const { text, was } = field.kind === "number" && run !== null ? numberTexts(field, value, run.value, isTyped)
    : { text: formatFieldValue(field, value, isTyped), was: run === null ? "" : runValueText(field, run.value) };
  const mark = run === null ? { origin, originText: ORIGIN_WORDS[origin] }
    : changedOrigin(isChangedFromRun(field, value, run.value), RUN_WORDS, was);
  const anchor = run !== null ? run.value : field.kind === "number" ? field.roundedDefault : undefined;
  const lockedReason = run?.lockedReason ?? null;
  return (
    <SheetRow inputId={fieldInputId(field.key)} label={field.label} {...mark} bounds={bounds} error={error}
      help={overruled} lockedReason={lockedReason}>
      {(control) => (lockedReason !== null
        ? <LockedControl {...control} text={formatFieldValue(field, value)} />
        : <Control {...control} field={field} value={value} text={text} anchor={anchor}
          isOverruled={overruled !== null} onCommit={onCommit} />)}
    </SheetRow>
  );
}

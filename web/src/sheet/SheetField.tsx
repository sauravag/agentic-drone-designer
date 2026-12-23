import type { ChangeEvent } from "react";

import type { ChoiceOption, FieldValue, Origin } from "../api/types";
import { boundText } from "../format/number";
import { NumberInput } from "./NumberInput";
import { fieldInputId, type SheetField as SheetFieldModel } from "./sheetModel";
import { SheetRow, type ControlProps } from "./SheetRow";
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
  onCommit: (value: FieldValue) => void;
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
      return <TextInput {...control} value={typeof value === "string" ? value : ""} maxLength={field.maxLength}
        onCommit={onCommit} />;
    case "number":
      return <NumberInput {...control} value={typeof value === "number" ? value : null} format={field.format}
        onCommit={onCommit} />;
  }
}

/** One mission field's row, with its bounds when it is a number. */
export function SheetField({ field, value, origin, error, onCommit }: SheetFieldProps) {
  const bounds = field.kind === "number" ? boundsText(field.min, field.max) : null;
  return (
    <SheetRow inputId={fieldInputId(field.key)} label={field.label} origin={origin} originText={ORIGIN_WORDS[origin]}
      bounds={bounds} error={error}>
      {(control) => <Control {...control} field={field} value={value} onCommit={onCommit} />}
    </SheetRow>
  );
}

/** The solver settings a proposal sets, or that were approved on the run: not on the mission sheet, so shown here. */
import type { KnobField } from "../api/types";
import { RUN_WORDS } from "../sheet/rowMarks";
import { NumberRow } from "../sheet/SheetRow";
import { KNOBS_TITLE } from "./rerunCopy";
import { isKnobChanged, knobField } from "./rerunState";

export const knobInputId = (key: string): string => `rerun-knob-${key}`;

interface KnobBoxesProps {
  fields: readonly KnobField[];
  values: Record<string, number | null>;
  errors: ReadonlyMap<string, string>;
  onChange: (key: string, value: number | null) => void;
}

export function KnobBoxes({ fields, values, errors, onChange }: KnobBoxesProps) {
  if (fields.length === 0) return null;
  return (
    <fieldset className="rerun-knobs">
      <legend>{KNOBS_TITLE}</legend>
      {fields.map((knob) => {
        const value = values[knob.key] ?? null;
        return (
          <NumberRow key={knob.key} inputId={knobInputId(knob.key)} field={knobField(knob)} value={value}
            changed={isKnobChanged(knob, value)} base={knob.run_value} isExact words={RUN_WORDS}
            error={errors.get(knob.key) ?? null} onChange={(next) => { onChange(knob.key, next); }} />
        );
      })}
    </fieldset>
  );
}

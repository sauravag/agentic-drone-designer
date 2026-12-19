import { useId } from "react";

import type { DepthOption, RunDepth } from "../api/types";
import "./Run.css";

export interface DepthPickerProps {
  depths: DepthOption[];
  value: RunDepth | null;
  onChange: (depth: RunDepth) => void;
}

/** One radio per depth from `/api/meta`; a depth this machine can't run is disabled, with the API's hint as the reason. */
export function DepthPicker({ depths, value, onChange }: DepthPickerProps) {
  const baseId = useId();
  return (
    <fieldset className="depth-picker">
      <legend>How thorough?</legend>
      {depths.map((depth) => {
        const inputId = `${baseId}-${depth.id}`;
        const hintId = `${inputId}-hint`;
        const showHint = !depth.available && depth.hint !== null;
        return (
          <div key={depth.id} className="depth-option">
            <input id={inputId} type="radio" name={baseId} value={depth.id} checked={value === depth.id}
              disabled={!depth.available} aria-describedby={showHint ? hintId : undefined}
              onChange={() => onChange(depth.id)} />
            <label htmlFor={inputId}>{depth.label}</label>
            {showHint && <span id={hintId} className="depth-hint">{depth.hint}</span>}
          </div>
        );
      })}
    </fieldset>
  );
}

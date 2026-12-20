import { useEffect, useRef } from "react";

import type { AssumptionField, AssumptionGroupModel } from "./assumptionModel";
import { assumptionBoundsText, assumptionInputId, ownValue } from "./assumptionModel";
import { NumberInput } from "./NumberInput";

export interface AssumptionsSectionProps {
  groups: AssumptionGroupModel[];
  values: Record<string, number | null>;
  defaults: Record<string, number>;
  errors: ReadonlyMap<string, string>;
  onChange: (key: string, value: number | null) => void;
  onReset: () => void;
}

function isChanged(props: AssumptionsSectionProps, key: string): boolean {
  return !Object.is(ownValue(props.values, key) ?? null, ownValue(props.defaults, key));
}

interface RowProps {
  field: AssumptionField;
  value: number | null;
  changed: boolean;
  error: string | null;
  onChange: (value: number | null) => void;
}

function AssumptionRow({ field, value, changed, error, onChange }: RowProps) {
  const inputId = assumptionInputId(field.key);
  const boundsId = `${inputId}-bounds`;
  const errorId = `${inputId}-error`;
  const bounds = assumptionBoundsText(field);
  const describedBy = [bounds !== null ? boundsId : null, error !== null ? errorId : null]
    .filter((id): id is string => id !== null)
    .join(" ");
  return (
    <div className="sheet-row" data-origin={changed ? "user" : "default"}>
      <div className="sheet-row-text">
        <label htmlFor={inputId}>{field.label}</label>
        <span className="sheet-row-meta">
          <span className="sheet-origin">{changed ? "edited" : "default"}</span>
          {bounds !== null && <span id={boundsId} className="sheet-bounds mono">{bounds}</span>}
        </span>
      </div>
      <div className="sheet-control">
        <NumberInput id={inputId} value={value} format={null} invalid={error !== null} describedBy={describedBy}
          onCommit={onChange} />
      </div>
      {/* Not an alert: the input's description carries it (aria-invalid + aria-describedby), and a server error is
          already announced by the thread's log, so one error is never read twice. */}
      {error !== null && <p id={errorId} className="sheet-error">{error}</p>}
    </div>
  );
}

/**
 * The design assumptions: collapsed by default, counted in the summary, editable without posting any note.
 * The section opens itself whenever an assumption becomes invalid, so an error that blocks Design is never hidden.
 */
export function AssumptionsSection(props: AssumptionsSectionProps) {
  const { groups, values, errors, onChange, onReset } = props;
  const detailsRef = useRef<HTMLDetailsElement>(null);
  const hasErrors = errors.size > 0;

  // Left uncontrolled so the person can still close it. It opens when the section goes from no errors to some (or
  // mounts with some); a further error while some remain does not reopen it. Design's onBlocked reopens it then.
  useEffect(() => {
    if (hasErrors && detailsRef.current !== null) detailsRef.current.open = true;
  }, [hasErrors]);
  const keys = groups.flatMap((group) => group.fields.map((field) => field.key));
  const changedCount = keys.filter((key) => isChanged(props, key)).length;
  const summary = changedCount === 0
    ? `Design assumptions · ${keys.length} at default`
    : `Design assumptions · ${changedCount} changed`;

  return (
    <div className="assumptions">
      <details ref={detailsRef} className="assumptions-details">
        <summary>{summary}</summary>
        {groups.map((group) => (
          <fieldset key={group.title} className="assumptions-group">
            <legend>{group.title}</legend>
            <p className="assumptions-help">{group.help}</p>
            {group.fields.map((field) => (
              <AssumptionRow key={field.key} field={field} value={ownValue(values, field.key) ?? null}
                changed={isChanged(props, field.key)} error={errors.get(field.key) ?? null}
                onChange={(value) => onChange(field.key, value)} />
            ))}
          </fieldset>
        ))}
        <button type="button" className="assumptions-reset" onClick={onReset}>Reset to defaults</button>
      </details>
      <p className="assumptions-note">Laser kit: default settings (editable in a later version)</p>
    </div>
  );
}

import type { AssumptionField, AssumptionGroupModel } from "./assumptionModel";
import { assumptionBoundsText } from "./assumptionModel";
import { NumberInput } from "./NumberInput";

export interface AssumptionsSectionProps {
  groups: AssumptionGroupModel[];
  values: Record<string, number | null>;
  defaults: Record<string, number>;
  errors: ReadonlyMap<string, string>;
  onChange: (key: string, value: number | null) => void;
  onReset: () => void;
}

/** Input ids carry their own prefix: a key that is also a sheet field must never share `field-<key>`. */
const idFor = (key: string): string => `assumption-${key}`;

function valueOf(values: Record<string, number | null>, key: string): number | null {
  return Object.hasOwn(values, key) ? values[key] ?? null : null;
}

function isChanged(props: AssumptionsSectionProps, key: string): boolean {
  return !Object.is(valueOf(props.values, key), Object.hasOwn(props.defaults, key) ? props.defaults[key] : undefined);
}

interface RowProps {
  field: AssumptionField;
  value: number | null;
  changed: boolean;
  error: string | null;
  onChange: (value: number | null) => void;
}

function AssumptionRow({ field, value, changed, error, onChange }: RowProps) {
  const inputId = idFor(field.key);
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
      {error !== null && <p id={errorId} className="sheet-error" role="alert">{error}</p>}
    </div>
  );
}

/** The design assumptions: collapsed by default, counted in the summary, editable without posting any note. */
export function AssumptionsSection(props: AssumptionsSectionProps) {
  const { groups, values, errors, onChange, onReset } = props;
  const keys = groups.flatMap((group) => group.fields.map((field) => field.key));
  const changedCount = keys.filter((key) => isChanged(props, key)).length;
  const summary = changedCount === 0
    ? `Design assumptions · ${keys.length} at default`
    : `Design assumptions · ${changedCount} changed`;

  return (
    <div className="assumptions">
      <details className="assumptions-details">
        <summary>{summary}</summary>
        {groups.map((group) => (
          <fieldset key={group.title} className="assumptions-group">
            <legend>{group.title}</legend>
            <p className="assumptions-help">{group.help}</p>
            {group.fields.map((field) => (
              <AssumptionRow key={field.key} field={field} value={valueOf(values, field.key)}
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

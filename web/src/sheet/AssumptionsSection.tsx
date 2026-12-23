import type { AssumptionGroupModel } from "./assumptionModel";
import { assumptionInputId, ownValue } from "./assumptionModel";
import { DEFAULT_WORDS, NumberRow } from "./SheetRow";
import { useOpenOnError } from "./useOpenOnError";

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

/**
 * The design assumptions: collapsed by default, counted in the summary, editable without posting any note.
 * The section opens itself whenever an assumption becomes invalid, so an error that blocks Design is never hidden.
 */
export function AssumptionsSection(props: AssumptionsSectionProps) {
  const { groups, values, errors, onChange, onReset } = props;
  const detailsRef = useOpenOnError(errors.size > 0);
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
              <NumberRow key={field.key} inputId={assumptionInputId(field.key)} field={field}
                value={ownValue(values, field.key) ?? null} changed={isChanged(props, field.key)} words={DEFAULT_WORDS}
                error={errors.get(field.key) ?? null}
                onChange={(value) => onChange(field.key, value)} />
            ))}
          </fieldset>
        ))}
        <button type="button" className="assumptions-reset" onClick={onReset}>{DEFAULT_WORDS.reset}</button>
      </details>
    </div>
  );
}

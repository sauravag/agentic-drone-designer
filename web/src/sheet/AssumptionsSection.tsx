import type { AssumptionGroupModel } from "./assumptionModel";
import { assumptionInputId, ownValue } from "./assumptionModel";
import { DEFAULT_WORDS, NumberRow, type SectionWords } from "./SheetRow";
import { useOpenOnError } from "./useOpenOnError";

export interface AssumptionsSectionProps {
  groups: AssumptionGroupModel[];
  values: Record<string, number | null>;
  /** What the values are compared with: the defaults, or a run's values. */
  defaults: Record<string, number>;
  /** Where the values started, when not at `defaults` (a proposal's). Any other value was typed. */
  start?: Record<string, number>;
  errors: ReadonlyMap<string, string>;
  words?: SectionWords;
  /** Assumption key -> why it cannot be changed here. */
  locked?: Readonly<Record<string, string>>;
  onChange: (key: string, value: number | null) => void;
  onReset: () => void;
}

const NONE_LOCKED: Readonly<Record<string, string>> = {};

function isChanged(props: AssumptionsSectionProps, key: string): boolean {
  return !Object.is(ownValue(props.values, key) ?? null, ownValue(props.defaults, key));
}

function isTyped({ start, values }: AssumptionsSectionProps, key: string): boolean {
  return start === undefined || !Object.is(ownValue(values, key), ownValue(start, key));
}

/**
 * The design assumptions: collapsed by default, counted in the summary, editable without posting any note.
 * The section opens itself whenever an assumption becomes invalid, so an error that blocks Design is never hidden.
 */
export function AssumptionsSection(props: AssumptionsSectionProps) {
  const { groups, values, defaults, errors, words = DEFAULT_WORDS, locked = NONE_LOCKED, onChange, onReset } = props;
  const detailsRef = useOpenOnError(errors.size > 0);
  const keys = groups.flatMap((group) => group.fields.map((field) => field.key));
  const changedCount = keys.filter((key) => isChanged(props, key)).length;
  const summary = changedCount === 0
    ? `Design assumptions · ${keys.length} ${words.same === DEFAULT_WORDS.same ? "at default" : words.same}`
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
                value={ownValue(values, field.key) ?? null} changed={isChanged(props, field.key)}
                base={ownValue(defaults, field.key) ?? null} words={words}
                isExact={isChanged(props, field.key) && isTyped(props, field.key)}
                error={errors.get(field.key) ?? null}
                lockedReason={ownValue(locked, field.key) ?? null}
                onChange={(value) => onChange(field.key, value)} />
            ))}
          </fieldset>
        ))}
        <button type="button" className="assumptions-reset" onClick={onReset}>{words.reset}</button>
      </details>
    </div>
  );
}

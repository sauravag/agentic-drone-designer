import type { KitFieldSpec, KitForm, KitFormSchema, KitListSpec, KitTableSpec } from "../api/types";
import { KitTable } from "./KitTable";
import {
  changedKitCount, helpBeyondLabel, isSettingChanged, isTableChanged, KIT_SECTION_ERROR, kitField, kitInputId, kitRowErrorKey,
} from "./kitModel";
import { changedOrigin, DEFAULT_WORDS, NumberRow, SheetRow, type SectionWords } from "./SheetRow";
import { TextInput } from "./TextInput";
import { useOpenOnError } from "./useOpenOnError";

export interface KitSectionProps {
  form: KitFormSchema;
  kit: KitForm;
  /** What the kit is compared with: the defaults, or a run's settings. */
  base: KitForm;
  /** By the keys kitModel names: a setting's, a table's, a list's, a row's or the whole kit's. */
  errors: ReadonlyMap<string, string>;
  words?: SectionWords;
  onChange: (kit: KitForm) => void;
  onReset: () => void;
}

/** The errors of a table's rows, by row index. */
function rowErrorsOf(table: KitTableSpec, count: number, errors: ReadonlyMap<string, string>): ReadonlyMap<number, string> {
  return new Map(Array.from({ length: count }, (_, index) => [index, errors.get(kitRowErrorKey(table.key, index))] as const)
    .filter((entry): entry is readonly [number, string] => entry[1] !== undefined));
}

/**
 * The laser kit settings, drawn from the schema's form: collapsed by default, counted in the summary, editable without
 * posting any note. The section, and the allowables inside it, open themselves when an error appears in them.
 */
export function KitSection({ form, kit, base, errors, words = DEFAULT_WORDS, onChange, onReset }: KitSectionProps) {
  const sectionRef = useOpenOnError(errors.size > 0);
  const advancedRef = useOpenOnError(form.advanced.some(({ key }) => errors.has(key)));
  const changedCount = changedKitCount(kit, base);
  const sectionError = errors.get(KIT_SECTION_ERROR);

  const setting = (spec: KitFieldSpec) => (
    <NumberRow key={spec.key} inputId={kitInputId(spec.key)} field={kitField(spec)} value={kit.values[spec.key] ?? null}
      changed={isSettingChanged(kit, base, spec.key)} words={words} help={helpBeyondLabel(spec.label, spec.help)}
      error={errors.get(spec.key) ?? null}
      onChange={(value) => onChange({ ...kit, values: { ...kit.values, [spec.key]: value } })} />
  );
  const stockTable = (table: KitTableSpec) => (
    <KitTable key={table.key} table={table} rows={kit[table.key]} words={words}
      changed={isTableChanged(kit[table.key], base[table.key])} error={errors.get(table.key) ?? null}
      rowErrors={rowErrorsOf(table, kit[table.key].length, errors)}
      onChange={(rows) => onChange({ ...kit, [table.key]: rows })} />
  );
  const stockList = ({ key, label, help }: KitListSpec) => (
    <SheetRow key={key} inputId={kitInputId(key)} label={label} {...changedOrigin(kit[key] !== base[key], words)}
      help={helpBeyondLabel(label, help)} error={errors.get(key) ?? null}>
      {(control) => (
        <TextInput {...control} value={kit[key]} maxLength={null} onCommit={(text) => onChange({ ...kit, [key]: text })} />
      )}
    </SheetRow>
  );

  return (
    <div className="assumptions">
      <details ref={sectionRef} className="assumptions-details">
        <summary>{`Laser kit settings · ${changedCount === 0 ? words.same : `${changedCount} changed`}`}</summary>
        <p className="assumptions-help">{form.caption}</p>
        {sectionError !== undefined && <p className="sheet-error">{sectionError}</p>}
        {form.core.map(setting)}
        {form.tables.map(stockTable)}
        {form.lists.map(stockList)}
        <details ref={advancedRef} className="assumptions-details">
          <summary>{form.advanced_title}</summary>
          <p className="assumptions-help">{form.advanced_caption}</p>
          {form.advanced.map(setting)}
        </details>
        {/* The assumptions have a button of the same words, so a screen reader hears which this one is. */}
        <button type="button" className="assumptions-reset" aria-label={`${words.reset}, laser kit`} onClick={onReset}>
          {words.reset}
        </button>
      </details>
    </div>
  );
}

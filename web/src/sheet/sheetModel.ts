/**
 * The mission sheet's structure, built at run time from `/api/schema`. There is no client list of mission fields:
 * a field the schema adds appears without front-end changes, in its `layout` section or else under "More".
 */
import type { ChoiceOption, FieldValue, NumberFieldSpec, Schema } from "../api/types";

export interface NumberSheetField {
  kind: "number";
  key: string;
  label: string;
  min: number | null;
  max: number | null;
  format: string | null;
  /** A value less than this from the run's is the run's, as on the server; left out where only the same value is. */
  tolerance?: number;
  /** The default, shown rounded by `format` (8.33 for 8.3333…): within the tolerance, so both are one value. */
  roundedDefault?: number;
}

export type SheetField =
  | NumberSheetField
  | { kind: "choice"; key: string; label: string; options: ChoiceOption[] }
  | { kind: "boolean"; key: string; label: string }
  | { kind: "text"; key: string; label: string; maxLength: number | null };

export interface SheetSectionModel {
  title: string;
  fields: SheetField[];
}

export interface SheetModel {
  sections: SheetSectionModel[];
  byKey: ReadonlyMap<string, SheetField>;
}

export const FALLBACK_SECTION = "More";

/** The input id of a sheet field; the assumptions use their own prefix, so the two never collide. */
export const fieldInputId = (key: string): string => `field-${key}`;
/** The mission name: a text field on the sheet, and the title the top bar and the rail show. */
export const MISSION_NAME_KEY = "mission_name";

/** The server's rule for the hand-launch limits (HAND_LIMIT_FORM_TOLERANCE; see tests/test_web_small_edits.py). */
const HAND_LIMIT_KEYS: ReadonlySet<string> = new Set(["hand_launch_max_mtow_kg", "hand_launch_max_stall_speed_ms"]);
const HAND_LIMIT_TOLERANCE = 0.005;

type HandLimit = Pick<NumberSheetField, "tolerance" | "roundedDefault">;

function handLimit(key: string, fallback: FieldValue | undefined): HandLimit {
  if (!HAND_LIMIT_KEYS.has(key)) return {};
  return { tolerance: HAND_LIMIT_TOLERANCE, ...(typeof fallback === "number" && { roundedDefault: fallback }) };
}

/** Whether the server runs `value` as `anchor`: the field has a tolerance and they are closer than that. */
export function isWithinTolerance(field: SheetField, value: number, anchor: number): boolean {
  return field.kind === "number" && field.tolerance !== undefined && Math.abs(value - anchor) < field.tolerance;
}

/** A value that arrives for `key` as it will run: a hand limit within the tolerance of its default is the default. */
export function asItRuns(key: string, value: FieldValue, fallback: FieldValue | undefined): FieldValue {
  const isLimit = HAND_LIMIT_KEYS.has(key) && typeof value === "number" && typeof fallback === "number";
  return isLimit && Math.abs(value - fallback) < HAND_LIMIT_TOLERANCE ? fallback : value;
}

function numberSpecsByKey(schema: Schema): Map<string, NumberFieldSpec> {
  return new Map(schema.sections.flatMap((section) => section.fields.map((spec) => [spec.key, spec] as const)));
}

/** Every key the schema mentions, in the order first found: layout, choices, number sections, defaults. */
function candidateKeys(schema: Schema, numberSpecs: ReadonlyMap<string, NumberFieldSpec>): string[] {
  const keys = [
    ...schema.layout.flatMap((section) => section.keys),
    ...Object.keys(schema.choices),
    ...numberSpecs.keys(),
    ...Object.keys(schema.defaults),
  ];
  return [...new Set(keys)];
}

/** The field for `key`, or `null` when the schema gives no way to render it. */
function toField(schema: Schema, numberSpecs: ReadonlyMap<string, NumberFieldSpec>, key: string): SheetField | null {
  const hasDefault = Object.hasOwn(schema.defaults, key);
  const labelText = schema.labels[key];
  if (labelText === undefined && !hasDefault) return null;
  const label = labelText ?? key;

  const options = schema.choices[key];
  if (options !== undefined) return { kind: "choice", key, label, options };
  const spec = numberSpecs.get(key);
  const fallback: FieldValue | undefined = schema.defaults[key];
  if (spec !== undefined) {
    const { min, max, format } = spec;
    return { kind: "number", key, label, min, max, format, ...handLimit(key, fallback) };
  }

  if (typeof fallback === "boolean") return { kind: "boolean", key, label };
  if (typeof fallback === "string") {
    const maxLength = key === MISSION_NAME_KEY ? schema.limits.mission_name_max_chars : null;
    return { kind: "text", key, label, maxLength };
  }
  if (typeof fallback === "number") return { kind: "number", key, label, min: null, max: null, format: null };
  // Anything else is not rendered; its default still travels in the run's values.
  return null;
}

/** Unplaced keys in `labels` order, then the rest in the order they were found. */
function orderUnplaced(schema: Schema, unplaced: readonly string[]): string[] {
  const labelOrder = Object.keys(schema.labels);
  const labelled = labelOrder.filter((key) => unplaced.includes(key));
  return [...labelled, ...unplaced.filter((key) => !labelled.includes(key))];
}

function layoutSections(schema: Schema, byKey: ReadonlyMap<string, SheetField>): SheetSectionModel[] {
  const placed = new Set<string>();
  return schema.layout.map((section) => {
    // A key placed twice stays in its first section; one the schema does not describe is skipped.
    const fields = section.keys.flatMap((key) => {
      const field = byKey.get(key);
      if (field === undefined || placed.has(key)) return [];
      placed.add(key);
      return [field];
    });
    return { title: section.title, fields };
  });
}

/** Puts the unplaced fields into the server's "More" section if it sent one, else into a new one at the end. */
function withFallbackSection(sections: SheetSectionModel[], extra: SheetField[]): SheetSectionModel[] {
  if (extra.length === 0) return sections;
  const moreIndex = sections.findIndex((section) => section.title === FALLBACK_SECTION);
  if (moreIndex === -1) return [...sections, { title: FALLBACK_SECTION, fields: extra }];
  return sections.map((section, index) =>
    index === moreIndex ? { ...section, fields: [...section.fields, ...extra] } : section,
  );
}

export function buildSheetModel(schema: Schema): SheetModel {
  const numberSpecs = numberSpecsByKey(schema);
  const byKey = new Map<string, SheetField>();
  for (const key of candidateKeys(schema, numberSpecs)) {
    const field = toField(schema, numberSpecs, key);
    if (field !== null) byKey.set(key, field);
  }

  const placedSections = layoutSections(schema, byKey);
  const placedKeys = new Set(placedSections.flatMap((section) => section.fields.map((field) => field.key)));
  const unplaced = orderUnplaced(schema, [...byKey.keys()].filter((key) => !placedKeys.has(key)));
  const extra = unplaced.map((key) => byKey.get(key)).filter((field): field is SheetField => field !== undefined);

  // A layout section whose keys were all skipped is not shown.
  const sections = withFallbackSection(placedSections, extra).filter((section) => section.fields.length > 0);
  return { sections, byKey };
}

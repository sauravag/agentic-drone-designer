/** The design assumptions' groups and bounds, built at run time from `/api/schema` (no client list of keys). */
import type { JsonSchemaNumber, Schema } from "../api/types";
import { boundText } from "../format/number";

export interface AssumptionField {
  key: string;
  label: string;
  min: number | null;
  max: number | null;
  minExclusive: boolean;
  maxExclusive: boolean;
}

export interface AssumptionGroupModel {
  title: string;
  help: string;
  fields: AssumptionField[];
}

interface Bound {
  value: number | null;
  exclusive: boolean;
}

function lowerBound(spec: JsonSchemaNumber | undefined): Bound {
  if (spec?.exclusiveMinimum !== undefined) return { value: spec.exclusiveMinimum, exclusive: true };
  return { value: spec?.minimum ?? null, exclusive: false };
}

function upperBound(spec: JsonSchemaNumber | undefined): Bound {
  if (spec?.exclusiveMaximum !== undefined) return { value: spec.exclusiveMaximum, exclusive: true };
  return { value: spec?.maximum ?? null, exclusive: false };
}

export function buildAssumptionGroups(schema: Schema): AssumptionGroupModel[] {
  const properties = schema.assumptions.json_schema.properties;
  return schema.assumptions.groups.map((group) => ({
    title: group.title,
    help: group.help,
    fields: group.fields.map((spec) => {
      const lower = lowerBound(Object.hasOwn(properties, spec.key) ? properties[spec.key] : undefined);
      const upper = upperBound(Object.hasOwn(properties, spec.key) ? properties[spec.key] : undefined);
      return {
        key: spec.key,
        label: spec.label,
        min: lower.value,
        max: upper.value,
        minExclusive: lower.exclusive,
        maxExclusive: upper.exclusive,
      };
    }),
  }));
}

/** The bounds as shown beside the input, or null when the field has none. */
export function assumptionBoundsText(field: AssumptionField): string | null {
  const { min, max } = field;
  if (min !== null && max !== null && !field.minExclusive && !field.maxExclusive) {
    return `${boundText(min)}–${boundText(max)}`;
  }
  const parts = [
    min === null ? null : `${field.minExclusive ? ">" : "≥"} ${boundText(min)}`,
    max === null ? null : `${field.maxExclusive ? "<" : "≤"} ${boundText(max)}`,
  ].filter((part): part is string => part !== null);
  return parts.length === 0 ? null : parts.join(", ");
}

function belowMessage(field: AssumptionField): string {
  if (field.max !== null && field.min !== null && !field.minExclusive && !field.maxExclusive) {
    return `Enter a value from ${boundText(field.min)} to ${boundText(field.max)}.`;
  }
  const min = boundText(field.min ?? 0);
  return field.minExclusive ? `Enter a value above ${min}.` : `Enter a value of at least ${min}.`;
}

function aboveMessage(field: AssumptionField): string {
  if (field.max !== null && field.min !== null && !field.minExclusive && !field.maxExclusive) {
    return belowMessage(field);
  }
  const max = boundText(field.max ?? 0);
  return field.maxExclusive ? `Enter a value below ${max}.` : `Enter a value of at most ${max}.`;
}

/** Why `value` is not acceptable for `field`, or null when it is. */
export function assumptionError(field: AssumptionField, value: number | null): string | null {
  if (value === null) return "Enter a number.";
  const { min, max } = field;
  if (min !== null && (field.minExclusive ? value <= min : value < min)) return belowMessage(field);
  if (max !== null && (field.maxExclusive ? value >= max : value > max)) return aboveMessage(field);
  return null;
}

/** Errors by key, in group order, for every assumption whose value is not acceptable. */
export function assumptionErrors(
  groups: readonly AssumptionGroupModel[],
  values: Readonly<Record<string, number | null>>,
): ReadonlyMap<string, string> {
  const entries = groups.flatMap((group) => group.fields.flatMap((field) => {
    const value = Object.hasOwn(values, field.key) ? values[field.key] ?? null : null;
    const error = assumptionError(field, value);
    return error === null ? [] : [[field.key, error] as const];
  }));
  return new Map(entries);
}

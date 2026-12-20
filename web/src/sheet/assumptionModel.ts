/** The design assumptions' groups and bounds, built at run time from `/api/schema` (no client list of keys). */
import type { JsonSchemaNumber, Schema } from "../api/types";
import { boundText } from "../format/number";
import {
  aboveMessage, atLeastMessage, atMostMessage, belowMessage, betweenMessage, ENTER_A_NUMBER,
} from "./validate";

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

/** The input id of an assumption: its own prefix, so a key that is also a sheet field never shares `field-<key>`. */
export const assumptionInputId = (key: string): string => `assumption-${key}`;

/** `record[key]` only when `key` is the record's own property, so "constructor" or "__proto__" never match. */
export function ownValue<T>(record: Readonly<Record<string, T>>, key: string): T | undefined {
  return Object.hasOwn(record, key) ? record[key] : undefined;
}

export function buildAssumptionGroups(schema: Schema): AssumptionGroupModel[] {
  const properties = schema.assumptions.json_schema.properties;
  return schema.assumptions.groups.map((group) => ({
    title: group.title,
    help: group.help,
    fields: group.fields.map((spec) => {
      const bounds = ownValue(properties, spec.key);
      const lower = lowerBound(bounds);
      const upper = upperBound(bounds);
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

/** Why `value` is not acceptable for `field`, or null when it is. */
export function assumptionError(field: AssumptionField, value: number | null): string | null {
  if (value === null) return ENTER_A_NUMBER;
  const { min, max } = field;
  // A plain inclusive pair is described as one range, whichever end was missed.
  const range = min !== null && max !== null && !field.minExclusive && !field.maxExclusive ? betweenMessage(min, max) : null;
  if (min !== null && (field.minExclusive ? value <= min : value < min)) {
    return range ?? (field.minExclusive ? aboveMessage(min) : atLeastMessage(min));
  }
  if (max !== null && (field.maxExclusive ? value >= max : value > max)) {
    return range ?? (field.maxExclusive ? belowMessage(max) : atMostMessage(max));
  }
  return null;
}

/** Errors by key, in group order, for every assumption whose value is not acceptable. */
export function assumptionErrors(
  groups: readonly AssumptionGroupModel[],
  values: Readonly<Record<string, number | null>>,
): ReadonlyMap<string, string> {
  const entries = groups.flatMap((group) => group.fields.flatMap((field) => {
    const value = ownValue(values, field.key) ?? null;
    const error = assumptionError(field, value);
    return error === null ? [] : [[field.key, error] as const];
  }));
  return new Map(entries);
}

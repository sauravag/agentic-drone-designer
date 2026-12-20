import type { FieldValue, PayloadSpec } from "../api/types";

/** The one named field link in client code, mirroring `requirements_form._fill_payload`. */
export const PAYLOAD_MODEL_KEY = "payload_model";
export const PAYLOAD_MASS_KEY = "payload_mass_kg";
export const PAYLOAD_POWER_KEY = "payload_power_w";

/**
 * The sheet edits one change makes. Picking a catalogue payload also brings its datasheet mass and
 * power (each only when the datasheet gives it and the schema has the field), so the three land as
 * one hand edit. Every other change is just `{[key]: value}`.
 */
export function editsFor(
  key: string,
  value: FieldValue,
  payloads: readonly PayloadSpec[],
  knownKeys: ReadonlySet<string>,
): Record<string, FieldValue> {
  const edits: Record<string, FieldValue> = { [key]: value };
  if (key !== PAYLOAD_MODEL_KEY) return edits;
  const spec = payloads.find((p) => p.value === value);
  if (spec === undefined) return edits;
  const datasheet: Array<[string, number | null]> = [
    [PAYLOAD_MASS_KEY, spec.mass_kg],
    [PAYLOAD_POWER_KEY, spec.power_w],
  ];
  const filled = datasheet.filter(([k, v]) => v !== null && knownKeys.has(k));
  return { ...edits, ...Object.fromEntries(filled) };
}

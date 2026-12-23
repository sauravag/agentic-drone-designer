/**
 * The ARK stack carries a Jetson of its own: the server never fits a separate one beside it, whatever the switch says
 * (`_ark_carries_the_jetson` in src/schemas/requirements.py, `flight_controller_stack` in
 * src/tools/database/matcher.py). Pinned by tests/test_web_small_edits.py.
 */
import type { FieldValue, Origin } from "../api/types";

const FLIGHT_CONTROLLER_KEY = "flight_controller";
const COMPANION_KEY = "companion_computer";
const ARK_STACK = "ark_jetson_pab";

export const ARK_NOTE = "The ARK stack has its own Jetson, so this switch changes nothing.";

const hasArkStack = (values: Readonly<Record<string, FieldValue>>): boolean =>
  values[FLIGHT_CONTROLLER_KEY] === ARK_STACK;

/** The sheet's values as the server reads them: no separate Jetson with the ARK stack. */
export function effectiveValues(values: Record<string, FieldValue>): Record<string, FieldValue> {
  return hasArkStack(values) ? { ...values, [COMPANION_KEY]: false } : values;
}

/** The origins of the values as shown: a Jetson switch turned on but overruled shows off, which nobody chose. */
export function effectiveOrigins(origins: Record<string, Origin>,
  values: Readonly<Record<string, FieldValue>>): Record<string, Origin> {
  return hasArkStack(values) && values[COMPANION_KEY] === true ? { ...origins, [COMPANION_KEY]: "default" } : origins;
}

/** Why the field does nothing with these values, or null. */
export function overruledReason(key: string, values: Readonly<Record<string, FieldValue>>): string | null {
  return key === COMPANION_KEY && hasArkStack(values) ? ARK_NOTE : null;
}

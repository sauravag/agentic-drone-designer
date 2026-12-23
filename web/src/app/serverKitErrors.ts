/**
 * A 422's "Laser kit: ..." errors (`src/ui/kit_form.py`), each put on the part of the kit it is about; the thread lists
 * them all. The parts are found by the schema's labels and by the words the server's messages start with, which
 * tests/test_web_kit_errors.py pins.
 */
import type { KitForm, KitFormSchema, KitRow } from "../api/types";
import {
  isBlankRow, KIT_NOUNS, KIT_SECTION_ERROR, kitRowErrorKey, type KitListKey, type KitTableKey,
} from "../sheet/kitModel";

export const KIT_ERROR_PREFIX = "Laser kit: ";
/** What the server calls a list it could not read at all. */
export const LIST_NAMES: Readonly<Record<KitListKey, string>> = { rods: "Rod diameters", dbox: "D-box sheets" };
/** How the one rule about the sheets together (each part family on exactly one) starts. */
const SHEET_RULE = "part family ";
const TABLES: readonly KitTableKey[] = ["sheets", "tubes"];
const LISTS: readonly KitListKey[] = ["rods", "dbox"];

/** An error, and where it shows in the kit as it now is: null once the part it is about has changed since it was sent. */
export interface ServerKitError {
  message: string;
  keyIn: (kit: KitForm) => string | null;
}

/** The kit is never changed in place, so a part that is still the very one sent is unchanged. */
function whileSame(key: string, sent: KitForm, part: (kit: KitForm) => unknown): ServerKitError["keyIn"] {
  return (kit) => (Object.is(part(kit), part(sent)) ? key : null);
}

function settingError(text: string, form: KitFormSchema, sent: KitForm): ServerKitError | null {
  // The longest label wins, as one label may start another.
  const [spec] = [...form.core, ...form.advanced].filter(({ label }) => text.startsWith(`${label}: `))
    .sort((a, b) => b.label.length - a.label.length);
  if (spec === undefined) return null;
  return { message: text.slice(spec.label.length + 2), keyIn: whileSame(spec.key, sent, (kit) => kit.values[spec.key]) };
}

/** The error of one row, which it follows when rows above it go. The server counts rows without the blank ones. */
function rowError(text: string, table: KitTableKey, sent: KitForm): ServerKitError | null {
  const match = new RegExp(`^${KIT_NOUNS[table]} row (\\d+): (.*)$`, "s").exec(text);
  const row: KitRow | undefined = sent[table].filter((r) => !isBlankRow(r))[Number(match?.[1]) - 1];
  if (match === null || row === undefined) return null;
  return {
    message: match[2]!,
    keyIn: (kit) => {
      const index = kit[table].indexOf(row);
      return index === -1 ? null : kitRowErrorKey(table, index);
    },
  };
}

function stockError(text: string, key: KitTableKey | KitListKey, names: readonly string[], sent: KitForm):
  ServerKitError | null {
  const keyIn = whileSame(key, sent, (kit) => kit[key]);
  const name = names.find((n) => text.startsWith(`${n}: `));
  if (name !== undefined) return { message: text.slice(name.length + 2), keyIn };
  if (text.startsWith(`${KIT_NOUNS[key]} row `)) return { message: text.slice(KIT_NOUNS[key].length + 1), keyIn };
  return text.startsWith(`${KIT_NOUNS[key]} stock `) ? { message: text, keyIn } : null;
}

function kitError(text: string, form: KitFormSchema, sent: KitForm): ServerKitError {
  if (text.startsWith(SHEET_RULE)) return { message: text, keyIn: whileSame("sheets", sent, (kit) => kit.sheets) };
  const candidates = [
    settingError(text, form, sent),
    ...TABLES.map((table) => rowError(text, table, sent)),
    ...TABLES.map((table) => stockError(text, table, [KIT_NOUNS[table]], sent)),
    ...LISTS.map((list) => stockError(text, list, [LIST_NAMES[list], KIT_NOUNS[list]], sent)),
  ];
  // Else it is about several settings at once: the section shows it, in the server's own words.
  return candidates.find((found) => found !== null)
    ?? { message: text, keyIn: whileSame(KIT_SECTION_ERROR, sent, (kit) => kit) };
}

export function splitKitErrors(details: readonly string[], form: KitFormSchema, sent: KitForm): ServerKitError[] {
  return details.filter((detail) => detail.startsWith(KIT_ERROR_PREFIX))
    .map((detail) => kitError(detail.slice(KIT_ERROR_PREFIX.length), form, sent));
}

/** The errors the kit section shows: the server's that still hold (each part's first), under the page's own. */
export function withServerKitErrors(local: ReadonlyMap<string, string>, server: readonly ServerKitError[],
  kit: KitForm): ReadonlyMap<string, string> {
  if (server.length === 0) return local;
  const current = new Map<string, string>();
  for (const { message, keyIn } of server) {
    const key = keyIn(kit);
    if (key !== null && !current.has(key)) current.set(key, message);
  }
  return new Map([...current, ...local]);
}

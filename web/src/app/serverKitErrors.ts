/**
 * A 422's "Laser kit: ..." errors (`src/ui/kit_errors.py`), each put on the part of the kit it is about; the thread
 * lists them all. The parts are found by the schema's labels and by the words the server's messages start with, which
 * tests/test_web_kit_errors.py pins.
 */
import type { KitFieldSpec, KitForm, KitFormSchema } from "../api/types";
import {
  isBlankRow, KIT_NOUNS, KIT_SECTION_ERROR, kitErrorKey, type KitListKey, type KitTableKey,
} from "../sheet/kitModel";

export const KIT_ERROR_PREFIX = "Laser kit: ";
/** What the server calls a list it could not read at all. */
export const LIST_NAMES: Readonly<Record<KitListKey, string>> = { rods: "Rod diameters", dbox: "D-box sheets" };
/** How the one rule about the sheets together (each part family on exactly one) starts. */
const SHEET_RULE = "part family ";
const TABLES: readonly KitTableKey[] = ["sheets", "tubes"];
const LISTS: readonly KitListKey[] = ["rods", "dbox"];

/** Where an error is: a setting (with the others it names), a row or cell, a table or list, or the kit as a whole. */
type KitPlace =
  | { kind: "setting"; key: string; named: readonly string[] }
  | { kind: "row"; table: KitTableKey; index: number; column: { index: number; name: string } | null }
  | { kind: "stock"; key: KitTableKey | KitListKey }
  | { kind: "kit" };

export interface ServerKitError {
  message: string;
  place: KitPlace;
}

/** The settings a message names by their whole labels: not a label inside a longer one, nor the start of a word. */
function namedKeys(message: string, specs: readonly KitFieldSpec[]): string[] {
  const longestFirst = [...specs].sort((a, b) => b.label.length - a.label.length);
  const { keys } = longestFirst.reduce<{ rest: string; keys: string[] }>(({ rest, keys }, { key, label }) => {
    const literal = label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    // Each label found is taken out, so a shorter one is not found inside it.
    const after = rest.replace(new RegExp(`(?<![\\p{L}\\p{N}])${literal}(?![\\p{L}\\p{N}])`, "gu"), "\n");
    return after === rest ? { rest, keys } : { rest: after, keys: [...keys, key] };
  }, { rest: message, keys: [] });
  return keys;
}

function settingError(text: string, form: KitFormSchema): ServerKitError | null {
  const specs = [...form.core, ...form.advanced];
  // The longest label wins, as one label may start another.
  const [spec] = specs.filter(({ label }) => text.startsWith(`${label}: `))
    .sort((a, b) => b.label.length - a.label.length);
  if (spec === undefined) return null;
  const message = text.slice(spec.label.length + 2);
  // A rule across settings names the others by their labels, and is out of date once any of them changes.
  return { message, place: { kind: "setting", key: spec.key, named: [spec.key, ...namedKeys(message, specs)] } };
}

/** The error of one row, or of the cell whose column it starts with. The server counts rows without the blank ones. */
function rowError(text: string, table: KitTableKey, form: KitFormSchema, sent: KitForm): ServerKitError | null {
  const match = new RegExp(`^${KIT_NOUNS[table]} row (\\d+): (.*)$`, "s").exec(text);
  if (match === null) return null;
  const counted = sent[table].flatMap((row, index) => (isBlankRow(row) ? [] : [index]));
  const index = counted[Number(match[1]) - 1];
  if (index === undefined) return null;
  const message = match[2]!;
  const columns = form.tables.find(({ key }) => key === table)?.columns ?? [];
  const at = columns.findIndex(({ name }) => message.startsWith(`${name}: `) || message.startsWith(`${name} `));
  if (at === -1) return { message, place: { kind: "row", table, index, column: null } };
  const { name } = columns[at]!;
  return { message: message.slice(name.length).replace(/^:? /, ""),
    place: { kind: "row", table, index, column: { index: at, name } } };
}

function stockError(text: string, key: KitTableKey | KitListKey, names: readonly string[]): ServerKitError | null {
  const place: KitPlace = { kind: "stock", key };
  const name = names.find((n) => text.startsWith(`${n}: `));
  if (name !== undefined) return { message: text.slice(name.length + 2), place };
  if (text.startsWith(`${KIT_NOUNS[key]} row `)) return { message: text.slice(KIT_NOUNS[key].length + 1), place };
  return text.startsWith(`${KIT_NOUNS[key]} stock `) ? { message: text, place } : null;
}

function kitError(text: string, form: KitFormSchema, sent: KitForm): ServerKitError {
  if (text.startsWith(SHEET_RULE)) return { message: text, place: { kind: "stock", key: "sheets" } };
  const candidates = [
    settingError(text, form),
    ...TABLES.map((table) => rowError(text, table, form, sent)),
    ...TABLES.map((table) => stockError(text, table, [KIT_NOUNS[table]])),
    ...LISTS.map((list) => stockError(text, list, [LIST_NAMES[list], KIT_NOUNS[list]])),
  ];
  // Else it names no part: the section shows it, in the server's own words.
  return candidates.find((found) => found !== null) ?? { message: text, place: { kind: "kit" } };
}

/** The kit's errors among a 422's, each at its place in the kit that was sent. */
export function splitKitErrors(details: readonly string[], form: KitFormSchema, sent: KitForm): ServerKitError[] {
  return details.filter((detail) => detail.startsWith(KIT_ERROR_PREFIX))
    .map((detail) => kitError(detail.slice(KIT_ERROR_PREFIX.length), form, sent));
}

/**
 * Where the row of `before` is in `after`, and whether it was edited there; null once it has gone. The kit is never
 * changed in place, so an untouched row is the very same object and an edited one is a new object at the same index.
 */
function followRow(table: KitTableKey, index: number, before: KitForm, after: KitForm):
  { index: number; edited: boolean } | null {
  const row = before[table][index]!;
  const found = after[table].indexOf(row);
  if (found !== -1) return { index: found, edited: false };
  const inPlace = after[table][index];
  const isEdit = inPlace !== undefined && after[table].length === before[table].length
    && !before[table].includes(inPlace);
  return isEdit ? { index, edited: true } : null;
}

function followPlace(place: KitPlace, before: KitForm, after: KitForm): KitPlace | null {
  switch (place.kind) {
    case "setting":
      return place.named.every((key) => Object.is(before.values[key], after.values[key])) ? place : null;
    case "stock":
      return Object.is(before[place.key], after[place.key]) ? place : null;
    case "kit":
      return null;
    case "row": {
      const { table, index, column } = place;
      const now = followRow(table, index, before, after);
      if (now === null) return null;
      const isSame = !now.edited
        || (column !== null && Object.is(before[table][index]![column.name], after[table][now.index]![column.name]));
      return isSame ? { ...place, index: now.index } : null;
    }
  }
}

/** The errors that still hold after an edit of the kit, each at its place in the new one: only the edited part's go. */
export function followKit(errors: readonly ServerKitError[], before: KitForm, after: KitForm):
  readonly ServerKitError[] {
  if (before === after || errors.length === 0) return errors;
  return errors.flatMap(({ message, place }) => {
    const now = followPlace(place, before, after);
    return now === null ? [] : [{ message, place: now }];
  });
}

function keyOf(place: KitPlace): string {
  switch (place.kind) {
    case "setting":
    case "stock":
      return place.key;
    case "row":
      return kitErrorKey(place.table, place.index, place.column?.index);
    case "kit":
      return KIT_SECTION_ERROR;
  }
}

/** What the kit section shows: the server's errors, those about one part together, under the page's own (which win). */
export function withServerKitErrors(local: ReadonlyMap<string, string>, server: readonly ServerKitError[]):
  ReadonlyMap<string, string> {
  if (server.length === 0) return local;
  const shown = new Map<string, string>();
  for (const { message, place } of server) {
    const key = keyOf(place);
    const before = shown.get(key);
    shown.set(key, before === undefined ? message : `${before}; ${message}`);
  }
  return new Map([...shown, ...local]);
}

/**
 * Run-time shape checks for every API response. Each guard rebuilds the typed value from the raw JSON (keys the type
 * does not name are dropped) and throws ApiRequestError(0, "bad_response") when a required key is missing or has the
 * wrong JSON type. Two keys added in Phase 2 are filled in for an older server: `note_fields` and
 * `limits.mission_name_max_chars`.
 *
 * Unknown keys are dropped on purpose, so the app only ever sees what `types.ts` declares. A later task that needs
 * one (e.g. `origins` from /api/parse, `fabrication.json_schema`) adds it to both `types.ts` and this file.
 * Values a newer server may add are tolerated, not fatal: an unknown depth on offer is left out of `Meta.depths`,
 * and a run's `depth` and `status` are any string.
 */
import { ApiRequestError, BAD_RESPONSE_MESSAGE } from "./client";
import { orBadResponse } from "./guardPrimitives";
import { kitFormSchema } from "./kitGuards";
import type {
  AssumptionFieldSpec,
  AssumptionGroup,
  ChoiceOption,
  DepthOption,
  FieldValue,
  JsonSchemaNumber,
  LayoutSection,
  Meta,
  NumberFieldSpec,
  OpaqueValue,
  ParseChip,
  ParseResponse,
  PayloadSpec,
  Reference,
  RunDepth,
  RunListItem,
  RunPage,
  RunStartResponse,
  Schema,
  SchemaSection,
} from "./types";

type Json = Record<string, unknown>;
type Check<T> = (raw: unknown) => T;

export const RUN_DEPTHS: readonly RunDepth[] = ["quick", "full_no_flight", "full"];
const PARSE_STATUSES: readonly ParseResponse["status"][] = ["ok", "clarification"];

function bad(): never {
  throw new ApiRequestError(0, "bad_response", BAD_RESPONSE_MESSAGE);
}

// ---- primitive checks -------------------------------------------------------------------------------------------

function obj(raw: unknown): Json {
  return typeof raw === "object" && raw !== null && !Array.isArray(raw) ? (raw as Json) : bad();
}

function str(raw: unknown): string {
  return typeof raw === "string" ? raw : bad();
}

function num(raw: unknown): number {
  return typeof raw === "number" && Number.isFinite(raw) ? raw : bad();
}

function bool(raw: unknown): boolean {
  return typeof raw === "boolean" ? raw : bad();
}

function nullable<T>(check: Check<T>): Check<T | null> {
  return (raw) => (raw === null ? null : check(raw));
}

function optional<T>(check: Check<T>): Check<T | undefined> {
  return (raw) => (raw === undefined ? undefined : check(raw));
}

function list<T>(check: Check<T>): Check<T[]> {
  return (raw) => (Array.isArray(raw) ? raw.map(check) : bad());
}

function dict<T>(check: Check<T>): Check<Record<string, T>> {
  return (raw) => Object.fromEntries(Object.entries(obj(raw)).map(([key, value]) => [key, check(value)]));
}

function oneOf<T extends string>(allowed: readonly T[]): Check<T> {
  return (raw) => (allowed.includes(raw as T) ? (raw as T) : bad());
}

function fieldValue(raw: unknown): FieldValue {
  if (raw === null || typeof raw === "string" || typeof raw === "boolean") {
    return raw;
  }
  return num(raw);
}

/** A default, requirement or parsed field value: a scalar as `fieldValue` checks it, or a JSON list or object passed through unrendered. */
export function defaultValue(raw: unknown): FieldValue {
  if (Array.isArray(raw)) return raw;
  if (typeof raw === "object" && raw !== null) return raw as OpaqueValue;
  return fieldValue(raw);
}

function stringOrNumber(raw: unknown): string | number {
  return typeof raw === "string" ? raw : num(raw);
}

/** Copies only the keys that are present, so an optional key the server omits stays absent. */
function withoutUndefined<T extends object>(value: T): T {
  return Object.fromEntries(Object.entries(value).filter(([, v]) => v !== undefined)) as T;
}

// ---- schema -----------------------------------------------------------------------------------------------------

function numberField(raw: unknown): NumberFieldSpec {
  const o = obj(raw);
  return { key: str(o.key), label: str(o.label), min: num(o.min), max: num(o.max), step: num(o.step),
    format: str(o.format) };
}

function section(raw: unknown): SchemaSection {
  const o = obj(raw);
  return { title: str(o.title), fields: list(numberField)(o.fields) };
}

function layoutSection(raw: unknown): LayoutSection {
  const o = obj(raw);
  return { title: str(o.title), keys: list(str)(o.keys) };
}

function choiceOption(raw: unknown): ChoiceOption {
  const o = obj(raw);
  return { value: stringOrNumber(o.value), label: str(o.label) };
}

function payload(raw: unknown): PayloadSpec {
  const o = obj(raw);
  return { value: str(o.value), label: str(o.label), mass_kg: nullable(num)(o.mass_kg),
    power_w: nullable(num)(o.power_w) };
}

function assumptionField(raw: unknown): AssumptionFieldSpec {
  const o = obj(raw);
  return { key: str(o.key), label: str(o.label), default: num(o.default) };
}

function assumptionGroup(raw: unknown): AssumptionGroup {
  const o = obj(raw);
  return { title: str(o.title), help: str(o.help), fields: list(assumptionField)(o.fields) };
}

function jsonSchemaNumber(raw: unknown): JsonSchemaNumber {
  const o = obj(raw);
  return withoutUndefined({
    minimum: optional(num)(o.minimum),
    maximum: optional(num)(o.maximum),
    exclusiveMinimum: optional(num)(o.exclusiveMinimum),
    exclusiveMaximum: optional(num)(o.exclusiveMaximum),
    description: optional(str)(o.description),
  });
}

function assumptions(raw: unknown): Schema["assumptions"] {
  const o = obj(raw);
  const jsonSchema = obj(o.json_schema);
  return { groups: list(assumptionGroup)(o.groups),
    json_schema: { properties: dict(jsonSchemaNumber)(jsonSchema.properties) } };
}

function limits(raw: unknown): Schema["limits"] {
  const o = obj(raw);
  return { description_max_chars: num(o.description_max_chars),
    mission_name_max_chars: o.mission_name_max_chars === undefined ? null : nullable(num)(o.mission_name_max_chars),
    chat_max_chars: o.chat_max_chars === undefined ? null : nullable(num)(o.chat_max_chars) };
}

function fabrication(raw: unknown): Schema["fabrication"] {
  const o = obj(raw);
  return { defaults: obj(o.defaults), form: orBadResponse(() => kitFormSchema(o.form)) };
}

export function asSchema(raw: unknown): Schema {
  const o = obj(raw);
  return {
    sections: list(section)(o.sections),
    layout: list(layoutSection)(o.layout),
    choices: dict(list(choiceOption))(o.choices),
    payloads: list(payload)(o.payloads),
    labels: dict(str)(o.labels),
    defaults: dict(defaultValue)(o.defaults),
    assumptions: assumptions(o.assumptions),
    fabrication: fabrication(o.fabrication),
    limits: limits(o.limits),
  };
}

// ---- meta and references ----------------------------------------------------------------------------------------

function isRunDepth(raw: unknown): raw is RunDepth {
  return RUN_DEPTHS.includes(raw as RunDepth);
}

/** A depth this client cannot start (a newer server's addition) is left out; its row must still be well formed. */
function depthOptions(raw: unknown): DepthOption[] {
  return list(obj)(raw)
    .map((o) => ({ id: str(o.id), label: str(o.label), available: bool(o.available), hint: nullable(str)(o.hint) }))
    .filter((row): row is DepthOption => isRunDepth(row.id));
}

export function asMeta(raw: unknown): Meta {
  const o = obj(raw);
  const llm = obj(o.llm);
  const toolchain = obj(o.toolchain);
  return {
    llm: { available: bool(llm.available), label: nullable(str)(llm.label), problem: nullable(str)(llm.problem) },
    toolchain: { aero_cad: bool(toolchain.aero_cad), sitl: bool(toolchain.sitl) },
    depths: depthOptions(o.depths),
  };
}

function reference(raw: unknown): Reference {
  const o = obj(raw);
  return { id: str(o.id), name: str(o.name), requirements: dict(defaultValue)(o.requirements),
    image_url: nullable(str)(o.image_url) };
}

export function asReferences(raw: unknown): Reference[] {
  return list(reference)(raw);
}

// ---- parse ------------------------------------------------------------------------------------------------------

function chip(raw: unknown): ParseChip {
  const o = obj(raw);
  return { field: str(o.field), label: str(o.label), text: str(o.text) };
}

/**
 * Exactly one field list per note. A missing `note_fields` (older server) or a short one is padded with empty lists
 * (general notes); a long one is cut to the notes' length.
 */
function noteFields(raw: unknown, notes: readonly string[]): string[][] {
  const fields = raw === undefined ? [] : list(list(str))(raw);
  return notes.map((_, index) => fields[index] ?? []);
}

export function asParseResponse(raw: unknown): ParseResponse {
  const o = obj(raw);
  const notes = list(str)(o.notes);
  return {
    status: oneOf(PARSE_STATUSES)(o.status),
    fields: dict(defaultValue)(o.fields),
    chips: list(chip)(o.chips),
    notes,
    note_fields: noteFields(o.note_fields, notes),
    clarification: nullable(str)(o.clarification),
  };
}

// ---- runs -------------------------------------------------------------------------------------------------------

export function asRunStart(raw: unknown): RunStartResponse {
  const o = obj(raw);
  return { job_id: nullable(str)(o.job_id), clarification: nullable(str)(o.clarification) };
}

function runListItem(raw: unknown): RunListItem {
  const o = obj(raw);
  return {
    run_id: str(o.run_id),
    mission_name: str(o.mission_name),
    created_utc: nullable(str)(o.created_utc),
    status: str(o.status),
    status_label: str(o.status_label),
    depth: nullable(str)(o.depth),
    iterations: nullable(num)(o.iterations),
    parent_run_id: nullable(str)(o.parent_run_id),
    change_label: nullable(str)(o.change_label),
    change_text: o.change_text === undefined ? null : nullable(str)(o.change_text),
    message: o.message === undefined ? null : nullable(str)(o.message),
  };
}

export function asRunPage(raw: unknown): RunPage {
  const o = obj(raw);
  return { items: list(runListItem)(o.items), page: num(o.page), page_size: num(o.page_size), total: num(o.total),
    has_more: bool(o.has_more) };
}

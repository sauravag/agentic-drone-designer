/** The Phase 1 API's JSON, mirrored exactly. `guards.ts` checks each response against these shapes at run time. */

export type Origin = "chat" | "user" | "reference" | "default";
/**
 * A JSON list or object in the schema's defaults. The sheet does not render it; it travels back to the server unchanged
 * in the run's requirements, so a field a newer server adds never breaks the page.
 */
export type OpaqueValue = readonly unknown[] | { readonly [key: string]: unknown };
export type FieldValue = string | number | boolean | null | OpaqueValue;
export type RunDepth = "quick" | "full_no_flight" | "full";

export interface NumberFieldSpec {
  key: string;
  label: string;
  min: number;
  max: number;
  step: number;
  /** printf-style, e.g. "%.1f": the only formatting the browser applies. */
  format: string;
}

export interface SchemaSection {
  title: string;
  fields: NumberFieldSpec[];
}

export interface LayoutSection {
  title: string;
  keys: string[];
}

export interface ChoiceOption {
  /** Strings mostly; `group_constraint` also offers numbers (1, 2, 3), which stay numbers. */
  value: string | number;
  label: string;
}

export interface PayloadSpec {
  value: string;
  label: string;
  mass_kg: number | null;
  power_w: number | null;
}

export interface AssumptionFieldSpec {
  key: string;
  label: string;
  default: number;
}

export interface AssumptionGroup {
  title: string;
  help: string;
  fields: AssumptionFieldSpec[];
}

export interface JsonSchemaNumber {
  minimum?: number;
  maximum?: number;
  exclusiveMinimum?: number;
  exclusiveMaximum?: number;
  description?: string;
}

export interface Schema {
  sections: SchemaSection[];
  layout: LayoutSection[];
  choices: Record<string, ChoiceOption[]>;
  payloads: PayloadSpec[];
  labels: Record<string, string>;
  defaults: Record<string, FieldValue>;
  assumptions: { groups: AssumptionGroup[]; json_schema: { properties: Record<string, JsonSchemaNumber> } };
  fabrication: { defaults: Record<string, unknown> };
  limits: { description_max_chars: number; mission_name_max_chars: number | null };
}

export interface DepthOption {
  id: RunDepth;
  label: string;
  available: boolean;
  hint: string | null;
}

export interface Meta {
  llm: { available: boolean; label: string | null; problem: string | null };
  toolchain: { aero_cad: boolean; sitl: boolean };
  depths: DepthOption[];
}

export interface Reference {
  id: string;
  name: string;
  requirements: Record<string, FieldValue>;
  image_url: string | null;
}

export interface ParseChip {
  field: string;
  label: string;
  text: string;
}

export interface ParseResponse {
  status: "ok" | "clarification";
  fields: Record<string, FieldValue>;
  chips: ParseChip[];
  notes: string[];
  /** One entry per note: the sheet fields that note is about (empty for a general note). */
  note_fields: string[][];
  clarification: string | null;
}

export interface RunRequestBody {
  requirements: Record<string, FieldValue>;
  depth: RunDepth;
  parse_notes: string[];
  source: "form" | "description";
  design_assumptions?: Record<string, number>;
}

export interface RunStartResponse {
  job_id: string | null;
  clarification: string | null;
}

export interface RunListItem {
  run_id: string;
  mission_name: string;
  created_utc: string | null;
  /** Any string: "converged", "error" and statuses this client has never seen render with `status_label`. */
  status: string;
  status_label: string;
  /** Usually a RunDepth, but any string: a newer server's depth must not break the history list. */
  depth: string | null;
  iterations: number | null;
  parent_run_id: string | null;
  change_label: string | null;
}

export interface RunPage {
  items: RunListItem[];
  page: number;
  page_size: number;
  total: number;
  has_more: boolean;
}

export interface ErrorBody {
  error: string;
  message: string;
  field_errors: string[];
}

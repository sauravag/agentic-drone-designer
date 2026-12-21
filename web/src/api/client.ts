/**
 * The only code that talks HTTP. Every response goes through a guard (`guards.ts`) before the app sees it, and every
 * failure becomes an ApiRequestError whose message is fit to show as text: the server's own words when it sent its
 * error envelope, otherwise a fixed sentence.
 */
import type { ErrorBody } from "./types";

export const NETWORK_ERROR_MESSAGE = "Can't reach the ISR-Forge server. Start it with: python -m src.api.server";
export const BAD_RESPONSE_MESSAGE = "The server sent something this page can't read.";
/** A 5xx without the error envelope (a crash page, a proxy's 502): say what to do next. */
export const SERVER_FAULT_MESSAGE = "The server hit an error; check the server log and try again.";

const FIRST_SERVER_ERROR_STATUS = 500;

/** `status` is 0 when no HTTP answer was read (network failure, unreadable body). */
export class ApiRequestError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fieldErrors: readonly string[];

  constructor(status: number, code: string, message: string, fieldErrors: readonly string[] = []) {
    super(message);
    this.name = "ApiRequestError";
    this.status = status;
    this.code = code;
    this.fieldErrors = [...fieldErrors];
  }
}

export type Guard<T> = (raw: unknown) => T;

const JSON_TYPE = "application/json";

export function getJson<T>(path: string, guard: Guard<T>, signal?: AbortSignal): Promise<T> {
  return request(path, { method: "GET", headers: { Accept: JSON_TYPE }, signal }, guard);
}

export function postJson<T>(path: string, body: unknown, guard: Guard<T>, signal?: AbortSignal): Promise<T> {
  const headers = { Accept: JSON_TYPE, "Content-Type": JSON_TYPE };
  return request(path, { method: "POST", headers, body: JSON.stringify(body), signal }, guard);
}

async function request<T>(path: string, init: RequestInit, guard: Guard<T>): Promise<T> {
  const response = await send(path, { ...init, credentials: "same-origin" });
  const body = await readJson(response);
  if (!response.ok) {
    throw errorFromResponse(response.status, body);
  }
  if (body === undefined) {
    throw new ApiRequestError(0, "bad_response", BAD_RESPONSE_MESSAGE);
  }
  return guard(body);
}

/** fetch with the same-origin rules the caller passes; a network failure becomes the network ApiRequestError, an abort passes through. */
export async function send(path: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(path, init);
  } catch (error: unknown) {
    if (isAbortError(error)) {
      throw error; // the caller cancelled on purpose: not a failure to report
    }
    throw new ApiRequestError(0, "network", NETWORK_ERROR_MESSAGE);
  }
}

export interface ReadableFailure {
  message: string;
  /** The server's field errors (422), one sentence each; empty otherwise. */
  details: string[];
}

/**
 * A failure fit to show: an ApiRequestError's own message and field errors, otherwise (a bug or an abort, not a
 * server answer) the bad-response sentence, with the real error logged for whoever debugs.
 */
export function readableFailure(error: unknown): ReadableFailure {
  if (error instanceof ApiRequestError) return { message: error.message, details: [...error.fieldErrors] };
  console.error("Unexpected failure talking to the API:", error);
  return { message: BAD_RESPONSE_MESSAGE, details: [] };
}

export function readableMessage(error: unknown): string {
  return readableFailure(error).message;
}

export function isAbortError(error: unknown): boolean {
  return typeof error === "object" && error !== null && (error as { name?: unknown }).name === "AbortError";
}

/** The parsed body, or undefined when it is not JSON (an HTML error page from a proxy, an empty body, ...). */
export async function readJson(response: Response): Promise<unknown> {
  try {
    return (await response.json()) as unknown;
  } catch {
    return undefined;
  }
}

/** The error for a non-2xx answer: the envelope's own words, else a fixed sentence for the status. */
export function errorFromResponse(status: number, body: unknown): ApiRequestError {
  const envelope = asErrorEnvelope(body);
  if (envelope === null) {
    const message = status >= FIRST_SERVER_ERROR_STATUS ? SERVER_FAULT_MESSAGE : `The server answered ${status}.`;
    return new ApiRequestError(status, "http", message);
  }
  return new ApiRequestError(status, envelope.error, envelope.message, envelope.field_errors);
}

/** The API's `{error, message, field_errors}`; `field_errors` may be absent (treated as none). */
function asErrorEnvelope(body: unknown): ErrorBody | null {
  if (typeof body !== "object" || body === null || Array.isArray(body)) {
    return null;
  }
  const { error, message, field_errors: fieldErrors } = body as Record<string, unknown>;
  if (typeof error !== "string" || typeof message !== "string") {
    return null;
  }
  if (fieldErrors === undefined) {
    return { error, message, field_errors: [] };
  }
  if (!Array.isArray(fieldErrors) || !fieldErrors.every((item) => typeof item === "string")) {
    return null;
  }
  return { error, message, field_errors: fieldErrors };
}

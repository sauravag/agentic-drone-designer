/**
 * Guards for the run chat. Tolerant: a malformed part drops only itself (an entry without `role` and `text` is dropped,
 * a bad table or proposal becomes null and its entry stays), so an older or newer server never blanks the chat.
 * `proposal.change` is opaque: carried through for the "try it" action and never read.
 */
import { ApiRequestError, BAD_RESPONSE_MESSAGE } from "./client";
import { tableOrNull } from "./runDetailGuards";
import type { ChatEntry, ChatInfo, ChatOpening, ChatProposal, ChatResponse, RunLineageText } from "./types";

type Json = Record<string, unknown>;

function isObject(raw: unknown): raw is Json {
  return typeof raw === "object" && raw !== null && !Array.isArray(raw);
}

function textOrNull(raw: unknown): string | null {
  return typeof raw === "string" ? raw : null;
}

function proposalOrNull(raw: unknown): ChatProposal | null {
  if (!isObject(raw)) return null;
  const { label, text, source, change } = raw;
  if (typeof label !== "string" || typeof text !== "string" || typeof source !== "string" || !isObject(change)) return null;
  return { label, text, source, change };
}

function entryOrNull(raw: unknown): ChatEntry | null {
  if (!isObject(raw) || typeof raw.role !== "string" || typeof raw.text !== "string") return null;
  return { role: raw.role, text: raw.text, what_ifs: raw.what_ifs == null ? null : tableOrNull(raw.what_ifs),
    stray_text: textOrNull(raw.stray_text), rounds_text: textOrNull(raw.rounds_text), proposal: proposalOrNull(raw.proposal) };
}

export function chatEntries(raw: unknown): ChatEntry[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((item) => {
    const entry = entryOrNull(item);
    return entry === null ? [] : [entry];
  });
}

function openingOrNull(raw: unknown): ChatOpening | null {
  if (!isObject(raw) || typeof raw.heading !== "string" || typeof raw.knobs !== "string") return null;
  const gates = Array.isArray(raw.gates) ? raw.gates.flatMap((gate) =>
    isObject(gate) && typeof gate.name === "string" && typeof gate.detail === "string"
      ? [{ name: gate.name, detail: gate.detail }] : []) : [];
  return { heading: raw.heading, gates, knobs: raw.knobs };
}

export function chatInfo(raw: unknown): ChatInfo {
  if (!isObject(raw)) return { opening: null, closed_reason: null };
  return { opening: openingOrNull(raw.opening), closed_reason: textOrNull(raw.closed_reason) };
}

export function lineageText(raw: unknown): RunLineageText | null {
  if (!isObject(raw) || typeof raw.text !== "string") return null;
  return { text: raw.text, parent_run_id: textOrNull(raw.parent_run_id) };
}

export function asChatResponse(raw: unknown): ChatResponse {
  if (!isObject(raw) || !Array.isArray(raw.chat)) throw new ApiRequestError(0, "bad_response", BAD_RESPONSE_MESSAGE);
  return { chat: chatEntries(raw.chat), warning: textOrNull(raw.warning) };
}

/**
 * Guards for a run's options, its follow-up chips and the answer to an explore. Tolerant: a bad card, line or chip
 * drops only itself (a panel counts the cards it lost), a chip of a kind this page does not know is left out, and a
 * missing block (a record from before Phase 5b) reads as nothing to show. A `change` is opaque: carried untouched and
 * never read.
 */
import { bad, isObject, keepGood, nullable, obj, oneOf, orBadResponse, str, stringsOf, textOrNull } from "./guardPrimitives";
import type { ExploreResponse, OptionCard, OptionCards, ProposalSource, RunOptions, Suggestion } from "./types";

const proposalSource = oneOf<ProposalSource>(["option", "chat"]);

function optionCard(raw: unknown): OptionCard {
  const o = obj(raw);
  return { title: str(o.title), detail: str(o.detail), label: str(o.label), source: proposalSource(o.source),
    change: obj(o.change) };
}

/** Null when there is nothing to say: a damaged panel must not read as "nothing found". */
function optionCards(raw: unknown): OptionCards | null {
  if (!isObject(raw) || typeof raw.heading !== "string") return null;
  const cards = keepGood(raw.cards, optionCard);
  const dropped = Array.isArray(raw.cards) ? raw.cards.length - cards.length : 0;
  const others = stringsOf(raw.others);
  const empty = textOrNull(raw.empty);
  if (cards.length === 0 && dropped === 0 && others.length === 0 && empty === null) return null;
  return { heading: raw.heading, cards, dropped_cards: dropped, others_heading: textOrNull(raw.others_heading), others,
    empty };
}

export function runOptions(raw: unknown): RunOptions {
  const o = isObject(raw) ? raw : {};
  return { note: textOrNull(o.note), explanation: textOrNull(o.explanation), closure: optionCards(o.closure),
    alternatives: optionCards(o.alternatives), can_explore: o.can_explore === true };
}

function suggestion(raw: unknown): Suggestion {
  const o = obj(raw);
  const text = str(o.text);
  switch (o.kind) {
    case "chat":
      return { kind: "chat", text, message: str(o.message) };
    case "explore":
      return { kind: "explore", text };
    case "review":
      return { kind: "review", text, source: proposalSource(o.source), change: obj(o.change) };
    default:
      return bad();
  }
}

export function suggestions(raw: unknown): Suggestion[] {
  return keepGood(raw, suggestion);
}

/** The answer itself must be whole (it says whether the result was saved); the options and chips in it stay tolerant. */
export function asExploreResponse(raw: unknown): ExploreResponse {
  return orBadResponse(() => {
    const o = obj(raw);
    return { options: runOptions(obj(o.options)), suggestions: suggestions(o.suggestions),
      warning: nullable(str)(o.warning), spoken: str(o.spoken) };
  });
}

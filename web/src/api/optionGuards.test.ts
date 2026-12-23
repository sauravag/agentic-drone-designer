import { describe, expect, test } from "vitest";

import { RUN_DETAIL, rawExploreResponse, rawRunDetail } from "../test/fixtures";
import { ApiRequestError, BAD_RESPONSE_MESSAGE } from "./client";
import { asExploreResponse, runOptions, suggestions } from "./optionGuards";
import { asRunDetail } from "./runDetailGuards";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Raw = Record<string, any>;

/** The raw options as they read when nothing was dropped: each panel also says so. */
function whole(options: Raw): Raw {
  const panel = (raw: Raw | null) => (raw === null ? null : { ...raw, dropped_cards: 0 });
  return { ...options, closure: panel(options.closure), alternatives: panel(options.alternatives) };
}

const NOTHING = { note: null, explanation: null, closure: null, alternatives: null, can_explore: false };

describe("options in the run JSON", () => {
  test("the fixture's options and suggestions read through the guard, word for word", () => {
    const raw = rawRunDetail();
    expect(RUN_DETAIL.options).toEqual(whole(raw.options));
    expect(RUN_DETAIL.options.alternatives!.others[0]).toContain("<img src=x onerror=alert(1)>");
    expect(RUN_DETAIL.suggestions).toEqual(raw.suggestions);
    expect(RUN_DETAIL.suggestions.map((s) => s.kind)).toEqual(["chat", "explore", "review"]);
  });

  test("a card's change is carried untouched", () => {
    const raw = rawRunDetail();
    raw.options.alternatives.cards[0].change = { future: [1, { deep: null }] };
    expect(asRunDetail(raw).options.alternatives!.cards[0]!.change).toBe(raw.options.alternatives.cards[0].change);
  });

  test("a bad card drops only itself, and the panel counts it", () => {
    const raw = rawRunDetail();
    const good = raw.options.alternatives.cards[0];
    const { change, ...noChange } = good;
    expect(change).toBeDefined();
    raw.options.alternatives.cards = [null, noChange, { ...good, title: 3 }, { ...good, change: [] },
      { ...good, source: "manual" }, { ...good, detail: undefined }, good];
    raw.options.alternatives.others = [4, "kept", null];
    const read = asRunDetail(raw);
    expect(read.options.alternatives!.cards).toEqual([good]);
    expect(read.options.alternatives!.dropped_cards).toBe(6);
    expect(read.options.alternatives!.others).toEqual(["kept"]);
    expect(read.summary).not.toBeNull();
  });

  test("a bad or unknown chip drops only itself", () => {
    const raw = rawRunDetail();
    const [chat, explore, review] = raw.suggestions;
    raw.suggestions = ["x", { kind: "chat", text: "no message" }, chat, { kind: "compare", text: "from the future" },
      { kind: "explore" }, explore, { ...review, change: "x" }, { ...review, source: "manual" }, review];
    expect(asRunDetail(raw).suggestions).toEqual([chat, explore, review]);
  });

  test("a record from before 5b reads with no options and no suggestions", () => {
    const raw = rawRunDetail();
    delete raw.options;
    delete raw.suggestions;
    expect(asRunDetail(raw)).toMatchObject({ options: NOTHING, suggestions: [] });
  });

  test.each([["a list", []], ["text", "x"], ["a number", 3], ["null", null]])("options that are %s read as none",
    (_name, value) => {
      expect(runOptions(value)).toEqual(NOTHING);
    });

  test("suggestions that are not a list read as none", () => {
    expect(suggestions({ kind: "explore" })).toEqual([]);
  });

  test("a wrong-typed part of the options leaves the rest", () => {
    const raw = rawRunDetail().options;
    expect(runOptions({ ...raw, note: 3, explanation: "why", closure: "x", can_explore: "yes" })).toEqual({
      ...whole(raw), note: null, explanation: "why", closure: null, can_explore: false });
    expect(runOptions({ ...raw, alternatives: { ...raw.alternatives, heading: null } }).alternatives).toBeNull();
  });

  test("a panel whose every card is damaged still says how many, never that nothing was found", () => {
    const raw = rawRunDetail().options;
    const damaged = { ...raw.alternatives, cards: [1, {}], others: [2] };
    expect(runOptions({ ...raw, alternatives: damaged }).alternatives).toEqual({
      ...raw.alternatives, cards: [], dropped_cards: 2, others: [] });
    expect(runOptions({ ...raw, alternatives: { ...damaged, cards: "x" } }).alternatives).toBeNull();
    const none = { heading: "Alternatives", cards: [], others_heading: null, others: [], empty: "Nothing found." };
    expect(runOptions({ ...raw, alternatives: none }).alternatives).toEqual({ ...none, dropped_cards: 0 });
  });

  test("two reads share nothing a caller could change", () => {
    runOptions(null).can_explore = true;
    expect(runOptions(null)).toEqual(NOTHING);
  });
});

describe("asExploreResponse", () => {
  test("the fixture reads through whole", () => {
    const raw = rawExploreResponse();
    expect(asExploreResponse(raw)).toEqual({ ...raw, options: whole(raw.options) });
  });

  test("a damaged card or chip drops only itself, and a save warning is kept", () => {
    const raw = rawExploreResponse();
    raw.options.alternatives.cards.push({});
    raw.suggestions.push({ kind: "?" });
    raw.warning = "not saved";
    const good = rawExploreResponse();
    const options = whole(good.options);
    expect(asExploreResponse(raw)).toEqual({ ...good, warning: "not saved",
      options: { ...options, alternatives: { ...options.alternatives, dropped_cards: 1 } } });
  });

  test.each([["no options", { suggestions: [], warning: null, spoken: "x" }], ["a list", []], ["null", null],
    ["options of the wrong type", { ...rawExploreResponse(), options: "x" }],
    ["no spoken sentence", { ...rawExploreResponse(), spoken: undefined }],
    ["a warning of the wrong type", { ...rawExploreResponse(), warning: 3 }],
  ])("%s is a bad response", (_name, raw) => {
    expect(() => asExploreResponse(raw)).toThrow(ApiRequestError);
    expect(() => asExploreResponse(raw)).toThrow(BAD_RESPONSE_MESSAGE);
  });
});

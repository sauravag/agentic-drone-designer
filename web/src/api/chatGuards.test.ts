import { describe, expect, test } from "vitest";

import { ApiRequestError, BAD_RESPONSE_MESSAGE } from "./client";
import { asChatResponse, chatEntries, chatInfo, lineageText } from "./chatGuards";

const GOOD = { role: "agent", text: "Try 3 h.", what_ifs: { columns: ["A"], rows: [["1"]] }, stray_text: "w",
  rounds_text: "2 rounds", proposal: { label: "L", text: "Proposed: L", source: "chat", change: { a: 1 } } };

describe("chatEntries", () => {
  test("a non-list reads empty", () => {
    expect(chatEntries(undefined)).toEqual([]);
    expect(chatEntries({})).toEqual([]);
  });

  test("reads a full entry and fills the optional parts with null", () => {
    expect(chatEntries([GOOD, { role: "designer", text: "hi" }])).toEqual([GOOD,
      { role: "designer", text: "hi", what_ifs: null, stray_text: null, rounds_text: null, proposal: null }]);
  });

  test("an entry without text is dropped; a bad what-if table drops only the table", () => {
    const read = chatEntries([{ role: "agent" }, "x", { ...GOOD, what_ifs: { columns: "no" } }]);
    expect(read).toHaveLength(1);
    expect(read[0]!.what_ifs).toBeNull();
    expect(read[0]!.text).toBe("Try 3 h.");
  });

  test("a bad proposal reads null and the entry stays", () => {
    const read = chatEntries([{ ...GOOD, proposal: { label: "L" } }, { ...GOOD, proposal: "x" }]);
    expect(read.map((e) => e.proposal)).toEqual([null, null]);
    const notObjects = [[], "x", null].map((change) => ({ ...GOOD, proposal: { ...GOOD.proposal, change } }));
    expect(chatEntries(notObjects).map((e) => e.proposal)).toEqual([null, null, null]);
  });
});

describe("chatInfo", () => {
  test("missing reads the empty info", () => {
    expect(chatInfo(undefined)).toEqual({ opening: null, closed_reason: null });
  });

  test("reads an opening and a closed reason", () => {
    const opening = { heading: "h", gates: [{ name: "n", detail: "d" }], knobs: "k" };
    expect(chatInfo({ opening, closed_reason: "why" })).toEqual({ opening, closed_reason: "why" });
  });

  test("a bad opening reads null", () => {
    expect(chatInfo({ opening: { heading: "h" }, closed_reason: null }).opening).toBeNull();
    expect(chatInfo({ opening: { heading: "h", knobs: "k", gates: [{ name: 1 }, { name: "n", detail: "d" }] } })
      .opening!.gates).toEqual([{ name: "n", detail: "d" }]);
  });
});

describe("lineageText", () => {
  test("reads text and parent, null when missing or bad", () => {
    expect(lineageText({ text: "t", parent_run_id: "p" })).toEqual({ text: "t", parent_run_id: "p" });
    expect(lineageText({ text: "t" })).toEqual({ text: "t", parent_run_id: null });
    expect(lineageText(null)).toBeNull();
    expect(lineageText({ parent_run_id: "p" })).toBeNull();
  });
});

describe("asChatResponse", () => {
  test("needs a chat list", () => {
    expect(asChatResponse({ chat: [GOOD], warning: "w" })).toEqual({ chat: [GOOD], warning: "w" });
    expect(asChatResponse({ chat: [] }).warning).toBeNull();
    for (const raw of [null, {}, { chat: "x" }]) {
      expect(() => asChatResponse(raw)).toThrow(BAD_RESPONSE_MESSAGE);
      try { asChatResponse(raw); } catch (e) {
        expect(e).toBeInstanceOf(ApiRequestError);
        expect(e).toMatchObject({ status: 0, code: "bad_response" });
      }
    }
  });
});

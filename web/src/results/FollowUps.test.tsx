import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { META_HOST, MANUAL_DRAFT, RERUN_DRAFT, rawManualDraft, rawRerunDraft, rawRunDetail } from "../test/fixtures";
import {
  CHAT_PATH, chip, DRAFT_PATH, EXPLORE_PATH, FINISHED_RUN, followUps, showResults, spokenText,
} from "../test/resultsHarness";
import { holdRoute } from "../test/shellHarness";
import { OPENING_TEXT, OTHER_OPENING_TEXT } from "../rerun/OpenRerunButton";
import { CHAT_BOX_LABEL, CHAT_SENDING, noLlmText, REVIEW_CHANGE } from "./chatCopy";
import { EDIT_LABEL } from "./optionsCopy";

vi.mock("./LazyAircraftView", () => ({ LazyAircraftView: () => null }));

afterEach(() => { vi.unstubAllGlobals(); });

const QUESTION = "What would close Energy reserve?";
const EXPLORE = "Explore lighter alternatives";
const REVIEW = "Review: Endurance (h) 2 → 1.5";
const PROPOSAL = "Proposed: Endurance (h) 2 → 3";
const CLOSED = "This run was interrupted, so the design chat is closed.";
const answered = { chat: [{ role: "designer", text: QUESTION, what_ifs: null, stray_text: null, rounds_text: null,
  proposal: null }], warning: null };
const DRAFTS = { [`POST ${DRAFT_PATH}`]: { status: 200, json: rawRerunDraft() } };
const editButton = (): HTMLElement => screen.getByRole("button", { name: EDIT_LABEL });
const box = (): HTMLElement => screen.getByRole("textbox", { name: CHAT_BOX_LABEL });

test("the chips sit between the chat's messages and its box, in the server's order and words", async () => {
  await showResults();
  expect(within(followUps()).getAllByRole("button").map((button) => button.textContent)).toEqual([
    QUESTION, EXPLORE, REVIEW]);
  const isBefore = (a: Element, b: Element): boolean =>
    (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;
  expect(isBefore(screen.getByRole("log"), followUps())).toBe(true);
  expect(isBefore(followUps(), box())).toBe(true);
});

test("a run with no suggestions has no Follow-ups list", async () => {
  await showResults({ raw: { ...rawRunDetail(), suggestions: [] } });
  expect(screen.queryByRole("list", { name: "Follow-ups" })).toBeNull();
});

test("a chat chip asks its question and keeps the typed text", async () => {
  // Arrange
  let release = (): void => undefined;
  const { posts, user } = await showResults({ routes: { [`POST ${CHAT_PATH}`]: { status: 200, json: answered } },
    beforeRender: () => { release = holdRoute(CHAT_PATH); } });
  await user.type(box(), "half a thought");

  // Act
  await user.click(chip(QUESTION));

  // Assert: off with the reason and still focused; a second press asks nothing
  expect(chip(QUESTION)).toHaveAttribute("aria-disabled", "true");
  expect(chip(QUESTION)).toHaveAccessibleDescription(CHAT_SENDING);
  expect(chip(QUESTION)).toHaveFocus();
  await user.keyboard("{Enter}");
  act(release);
  expect(await within(screen.getByRole("log")).findByText(QUESTION)).toBeInTheDocument();
  expect(posts().map(({ path, body }) => ({ path, body }))).toEqual([{ path: CHAT_PATH, body: { message: QUESTION } }]);
  expect(box()).toHaveValue("half a thought");
  expect(chip(QUESTION)).toHaveFocus();
  expect(chip(QUESTION)).not.toHaveAttribute("aria-disabled");
});

test("a chat chip keeps typed text that is the same as its question", async () => {
  const { user } = await showResults({ routes: { [`POST ${CHAT_PATH}`]: { status: 200, json: answered } } });
  await user.type(box(), QUESTION);
  await user.click(chip(QUESTION));
  await within(screen.getByRole("log")).findByText(QUESTION);
  expect(box()).toHaveValue(QUESTION);
});

test("with no LLM the chat chips are off with the reason; explore and review chips work", async () => {
  const { onOpenRerun, posts, user } = await showResults({ llm: META_HOST.llm, routes: DRAFTS });
  expect(chip(QUESTION)).toHaveAttribute("aria-disabled", "true");
  expect(chip(QUESTION)).toHaveAccessibleDescription(noLlmText());
  expect(followUps()).toHaveAccessibleDescription(noLlmText());
  await user.click(chip(QUESTION));
  expect(posts()).toHaveLength(0);

  await user.click(chip(REVIEW));
  await waitFor(() => expect(onOpenRerun).toHaveBeenCalledTimes(1));
  await user.click(chip(EXPLORE));
  const [review] = rawRunDetail().suggestions.filter((s: { kind: string }) => s.kind === "review");
  expect(posts().map(({ path, body }) => ({ path, body }))).toEqual([
    { path: DRAFT_PATH, body: { source: "option", change: review.change } }, { path: EXPLORE_PATH, body: undefined }]);
});

test("a chat that is closed turns its chips off with the same reason as the box", async () => {
  const raw = rawRunDetail();
  await showResults({ raw: { ...raw, chat_info: { ...raw.chat_info, closed_reason: CLOSED } } });
  expect(chip(QUESTION)).toHaveAccessibleDescription(CLOSED);
  expect(chip(REVIEW)).not.toHaveAttribute("aria-disabled");
});

test("a proposal's Review this change opens the draft with source chat and its change", async () => {
  // Arrange: the model's own label is not what the button is called by
  let release = (): void => undefined;
  const raw = rawRunDetail();
  raw.chat.at(-1).proposal.label = "Trust me";
  const { onOpenRerun, posts, user } = await showResults({ raw, routes: DRAFTS,
    beforeRender: () => { release = holdRoute(DRAFT_PATH); } });
  const review = within(screen.getByRole("log")).getByRole("button", { name: `${REVIEW_CHANGE}: ${PROPOSAL}` });
  expect(review).toHaveTextContent(new RegExp(`^${REVIEW_CHANGE}$`));

  // Act
  await user.click(review);

  // Assert: every opener waits for the one in flight
  expect(review).toHaveAttribute("aria-disabled", "true");
  expect(review).toHaveFocus();
  expect(review).toHaveAccessibleDescription(OPENING_TEXT);
  for (const other of [editButton(), chip(REVIEW)]) {
    expect(other).toHaveAttribute("aria-disabled", "true");
    expect(other).toHaveAccessibleDescription(OTHER_OPENING_TEXT);
  }
  await user.click(editButton());
  await user.click(chip(REVIEW));
  // The log is a live region: what is added beside the button must not be read out by it too.
  const opening = within(screen.getByRole("log")).getByText(OPENING_TEXT);
  expect(opening.closest("[aria-live]")).toHaveAttribute("aria-live", "off");

  act(release);
  await waitFor(() => expect(onOpenRerun).toHaveBeenCalledWith(RERUN_DRAFT));
  const change = rawRunDetail().chat.at(-1).proposal.change;
  expect(posts().map(({ path, body }) => ({ path, body }))).toEqual([
    { path: DRAFT_PATH, body: { source: "chat", change } }]);
  expect(editButton()).not.toHaveAttribute("aria-disabled");
});

test("Edit and re-run opens a manual draft; a refusal is shown and spoken once", async () => {
  // Arrange: refused first
  const message = "This run cannot be re-run.";
  const refusal = `${message} Endurance (h): too long`;
  let isRefused = true;
  const { onOpenRerun, posts, user } = await showResults({ routes: { [`POST ${DRAFT_PATH}`]: () => (isRefused
    ? { status: 422, json: { error: "invalid", message, field_errors: ["Endurance (h): too long"] } }
    : { status: 200, json: rawManualDraft() }) } });
  const actions = editButton().closest("header") as HTMLElement;
  expect(within(actions).getAllByRole("button")[0]).toBe(editButton()); // before the download

  // Act
  await user.click(editButton());

  // Assert: beside the button, and once in the status region
  await waitFor(() => expect(editButton()).toHaveAccessibleDescription(refusal));
  expect(screen.getAllByText(refusal)).toHaveLength(2);
  expect(spokenText()).toBe(refusal);
  expect(editButton()).toHaveFocus();
  expect(onOpenRerun).not.toHaveBeenCalled();

  isRefused = false;
  const release = holdRoute(DRAFT_PATH);
  await user.click(editButton());
  expect(spokenText()).toBe(""); // emptied first, so the same refusal would be said again
  act(release);
  await waitFor(() => expect(onOpenRerun).toHaveBeenCalledWith(MANUAL_DRAFT));
  expect(posts().map(({ body }) => body)).toEqual([{ source: "manual" }, { source: "manual" }]);
});

test("a refused review is explained beside its own chip only", async () => {
  const message = "This run is still being designed.";
  const { user } = await showResults({ raw: rawRunDetail(),
    routes: { [`POST ${DRAFT_PATH}`]: { status: 409, json: { error: "busy", message } } } });
  await user.click(chip(REVIEW));
  await waitFor(() => expect(chip(REVIEW)).toHaveAccessibleDescription(message));
  expect(editButton()).not.toHaveAccessibleDescription();
});

test("a refused proposal keeps its reason when a new answer replaces the chat", async () => {
  const chat = rawRunDetail().chat;
  const { user } = await showResults({ routes: { [`POST ${CHAT_PATH}`]: { status: 200, json: { chat, warning: null } },
    [`POST ${DRAFT_PATH}`]: { status: 409, json: { error: "busy", message: "Not now." } } } });
  const review = (): HTMLElement => screen.getByRole("button", { name: `${REVIEW_CHANGE}: ${PROPOSAL}` });
  await user.click(review());
  await waitFor(() => expect(review()).toHaveAccessibleDescription("Not now."));
  await user.click(chip(QUESTION));
  await waitFor(() => expect(chip(QUESTION)).not.toHaveAttribute("aria-disabled"));
  expect(review()).toHaveAccessibleDescription("Not now.");
});

test("the outcome is not said again when a follow-up empties the status region", async () => {
  // Opened without focus on the results, so the outcome is said; then a refusal, and a second try.
  const { user } = await showResults({ run: { ...FINISHED_RUN, shouldTakeFocus: false },
    routes: { [`POST ${DRAFT_PATH}`]: { status: 409, json: { error: "busy", message: "Not now." } } } });
  expect(spokenText()).toBe("Design finished: Works.");
  await user.click(editButton());
  await waitFor(() => expect(spokenText()).toBe("Not now."));
  holdRoute(DRAFT_PATH);
  await user.click(editButton());
  expect(spokenText()).toBe("");
});

test("keyboard alone reaches every chip in order", async () => {
  const { user } = await showResults();
  chip(QUESTION).focus();
  await user.tab();
  expect(chip(EXPLORE)).toHaveFocus();
  await user.tab();
  expect(chip(REVIEW)).toHaveFocus();
  await user.tab();
  expect(box()).toHaveFocus();
});

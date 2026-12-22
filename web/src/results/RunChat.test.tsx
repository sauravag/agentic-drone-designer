import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import { afterEach, expect, test, vi } from "vitest";

import type { ChatEntry } from "../api/types";
import { fakeFetch } from "../test/fakeFetch";
import { META_DOCKER, META_HOST, RUN_DETAIL } from "../test/fixtures";
import { CHAT_BOX_LABEL, CHAT_SENDING, chatCapText, noLlmText, REVIEW_LATER, whatIfsRegionLabel } from "./chatCopy";
import chatCss from "./Chat.css?raw";
import { RunChat } from "./RunChat";

const RUN_ID = RUN_DETAIL.run_id;
const CHAT_PATH = `POST /api/runs/${encodeURIComponent(RUN_ID)}/chat`;
const MAX_CHARS = 2000;
const QUESTION: ChatEntry = { role: "designer", text: "Could it fly 3 h?", what_ifs: null, stray_text: null,
  rounds_text: null, proposal: null };
const ANSWER: ChatEntry = { role: "agent", text: "Yes, at 4.2 kg.", what_ifs: null, stray_text: null,
  rounds_text: null, proposal: null };

afterEach(() => {
  vi.unstubAllGlobals();
});

type RunChatProps = ComponentProps<typeof RunChat>;

function renderChat(overrides: Partial<RunChatProps> = {}) {
  const user = userEvent.setup();
  render(<RunChat runId={RUN_ID} initial={[]} info={RUN_DETAIL.chat_info} llm={META_DOCKER.llm} maxChars={MAX_CHARS}
    {...overrides} />);
  return { user, box: screen.getByLabelText(CHAT_BOX_LABEL) };
}

test("answers render as text with their table, warnings and proposal", () => {
  render(<RunChat runId={RUN_ID} initial={RUN_DETAIL.chat} info={RUN_DETAIL.chat_info} llm={META_HOST.llm} maxChars={MAX_CHARS} />);

  const log = screen.getByRole("log");
  expect(within(log).getByText(/<img src=x onerror=alert\(1\)>/)).toBeInTheDocument();
  expect(log.querySelector("img, a")).toBeNull();
  expect(within(log).getByRole("table", { name: "What-ifs checked" })).toBeInTheDocument();
  expect(within(log).getByText("Warning: numbers in this answer that no solver result backs: 6.5")).toBeInTheDocument();
  expect(within(log).getByText("2 LLM rounds · what-ifs checked with sizing + catalog only")).toBeInTheDocument();
  expect(within(log).getByText("Proposed: Endurance (h) 2 → 3")).toBeInTheDocument();
  expect(within(log).getByText(REVIEW_LATER)).toBeInTheDocument();
  expect(within(log).queryByRole("button", { name: /review/i })).toBeNull();
  expect(within(log).getByText("A 2 h patrol drone")).toHaveClass("chat-designer");
});

test("the chat has its heading and the log is polite", () => {
  renderChat();

  expect(screen.getByRole("region", { name: "Design chat" })).toBeInTheDocument();
  expect(screen.getByRole("log")).toHaveAttribute("aria-live", "polite");
});

test("the opening shows only while the chat is empty", () => {
  const { unmount } = render(<RunChat runId={RUN_ID} initial={[]} info={RUN_DETAIL.chat_info} llm={META_DOCKER.llm}
    maxChars={MAX_CHARS} />);

  expect(screen.getByText("This design did not pass these checks:")).toBeInTheDocument();
  expect(screen.getByText("reserve: 20 % short")).toBeInTheDocument();
  expect(screen.getByText("stall: margin 4 %")).toBeInTheDocument();
  expect(screen.getByText(/I can propose changes to the airframe knobs/)).toBeInTheDocument();
  unmount();

  render(<RunChat runId={RUN_ID} initial={[QUESTION]} info={RUN_DETAIL.chat_info} llm={META_DOCKER.llm}
    maxChars={MAX_CHARS} />);
  expect(screen.queryByText("This design did not pass these checks:")).toBeNull();
});

test("sending posts the question, shows the check, and replaces the chat with the server's", async () => {
  // Arrange
  let answer: (route: { status: number; json: unknown }) => void = () => undefined;
  const calls: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn((_path: string, init: RequestInit) => {
    calls.push(JSON.parse(String(init.body)));
    return new Promise<Response>((resolve) => {
      answer = (route) => resolve(new Response(JSON.stringify(route.json), { status: route.status,
        headers: { "Content-Type": "application/json" } }));
    });
  }));
  const { user, box } = renderChat();

  // Act
  await user.type(box, "  Could it fly 3 h?  {Enter}");

  // Assert: the check shows, busy and outside the log; Send is off
  const busy = screen.getByText(CHAT_SENDING);
  expect(busy).toHaveAttribute("aria-busy", "true");
  expect(within(screen.getByRole("log")).queryByText(CHAT_SENDING)).toBeNull();
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  expect(calls).toEqual([{ message: "Could it fly 3 h?" }]);

  answer({ status: 200, json: { chat: [QUESTION, ANSWER], warning: null } });
  expect(await within(screen.getByRole("log")).findByText("Yes, at 4.2 kg.")).toBeInTheDocument();
  expect(screen.queryByText(CHAT_SENDING)).toBeNull();
  expect(box).toHaveValue("");
  expect(box).toHaveFocus();
});

test.each([
  { status: 409, error: "busy", message: "This run is already answering a question; wait for it to finish." },
  { status: 429, error: "rate_limited", message: "Too many questions at once; wait a minute and ask again." },
  { status: 502, error: "llm_failed", message: "The design assistant could not answer: down" },
])("a failed send ($status) keeps the text and says why once", async ({ status, error, message }) => {
  // Arrange
  fakeFetch({ [CHAT_PATH]: { status, json: { error, message } } });
  const { user, box } = renderChat();

  // Act
  await user.type(box, "Could it fly 3 h?{Enter}");

  // Assert
  expect(await screen.findByRole("status")).toHaveTextContent(message);
  expect(screen.getAllByText(message)).toHaveLength(1);
  expect(box).toHaveValue("Could it fly 3 h?");
  expect(box).toHaveFocus();
});

test("text typed while the question is answered survives the answer", async () => {
  // Arrange
  let answer: () => void = () => undefined;
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => {
    answer = () => resolve(new Response(JSON.stringify({ chat: [QUESTION, ANSWER], warning: null }),
      { status: 200, headers: { "Content-Type": "application/json" } }));
  })));
  const { user, box } = renderChat();
  await user.type(box, "Could it fly 3 h?{Enter}");

  // Act
  await user.type(box, " And 4 h?");
  answer();

  // Assert
  expect(await within(screen.getByRole("log")).findByText("Yes, at 4.2 kg.")).toBeInTheDocument();
  expect(box).toHaveValue("Could it fly 3 h? And 4 h?");
});

test("the log holds a list of messages", () => {
  renderChat({ initial: [QUESTION, ANSWER] });

  const list = within(screen.getByRole("log")).getByRole("list");
  expect(within(list).getAllByRole("listitem")).toHaveLength(2);
});

test("each answer's what-ifs have their own region name", () => {
  const table = { columns: ["What-if"], rows: [["Endurance (h) 2 → 3"]] };
  const answers = [{ ...ANSWER, what_ifs: table }, QUESTION, { ...ANSWER, text: "Or 4 h.", what_ifs: table }];
  renderChat({ initial: answers });

  expect(screen.getByRole("region", { name: whatIfsRegionLabel(1) })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: whatIfsRegionLabel(2) })).toBeInTheDocument();
  expect(screen.getAllByRole("table", { name: "What-ifs checked" })).toHaveLength(2);
});

test("with no LLM the box is off and says why", () => {
  const { box } = renderChat({ llm: META_HOST.llm });

  expect(box).toBeDisabled();
  expect(screen.getByText(noLlmText())).toBeInTheDocument();
  expect(noLlmText()).toBe("The design chat needs an LLM. See “Choosing the LLM” in the README.");
  expect(box).toHaveAccessibleDescription(`0 / ${MAX_CHARS} ${noLlmText()}`);
});

test("a run that cannot chat says why", () => {
  const reason = "This run was interrupted, so the design chat is closed.";
  const { box } = renderChat({ info: { opening: null, closed_reason: reason } });

  expect(box).toBeDisabled();
  expect(screen.getByText(reason)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
});

test("the box stops at the cap and counts", async () => {
  const { user, box } = renderChat({ maxChars: 10 });

  await user.type(box, "abcdefghijkl");

  expect(box).toHaveValue("abcdefghij");
  expect(screen.getByText("10 / 10")).toBeInTheDocument();
  expect(box).toHaveAccessibleDescription("10 / 10");
  expect(screen.getByRole("status")).toHaveTextContent(chatCapText(10));

  await user.type(box, "{Backspace}");
  expect(screen.getByRole("status")).toHaveTextContent("");
});

test("Shift+Enter adds a line and a blank box does not send", async () => {
  const { calls } = fakeFetch({});
  const { user, box } = renderChat();

  await user.type(box, "   {Enter}");
  expect(calls).toHaveLength(0);
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();

  await user.clear(box);
  await user.type(box, "one{Shift>}{Enter}{/Shift}two");
  expect(box).toHaveValue("one\ntwo");
  expect(calls).toHaveLength(0);
});

test("a save warning shows under the answer", async () => {
  // Arrange
  const warning = "The chat could not be saved to the run folder; details are in the server log.";
  fakeFetch({ [CHAT_PATH]: { status: 200, json: { chat: [QUESTION, ANSWER], warning } } });
  const { user, box } = renderChat();

  // Act
  await user.type(box, "Could it fly 3 h?{Enter}");

  // Assert
  const shown = await screen.findByText(warning);
  expect(within(screen.getByRole("log")).queryByText(warning)).toBeNull();
  expect(screen.getByRole("status")).toHaveTextContent(warning);
  expect(screen.getAllByText(warning)).toHaveLength(1);
  const answer = screen.getByText("Yes, at 4.2 kg.");
  expect(answer.compareDocumentPosition(shown) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

/** A fetch whose every answer the test gives in turn, so the status can be read while a question is in flight. */
function answeredInTurn(): (route: { status: number; json: unknown }) => void {
  let answer: (route: { status: number; json: unknown }) => void = () => undefined;
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => {
    answer = (route) => resolve(new Response(JSON.stringify(route.json), { status: route.status,
      headers: { "Content-Type": "application/json" } }));
  })));
  return (route) => answer(route);
}

const NOT_SAVED = "The chat could not be saved to the run folder; details are in the server log.";

test("after a failed send, the next send does not say the old answer's warning again", async () => {
  // Arrange: an answer with a warning, then a failed send
  const answer = answeredInTurn();
  const { user, box } = renderChat();
  await user.type(box, "one{Enter}");
  answer({ status: 200, json: { chat: [QUESTION, ANSWER], warning: NOT_SAVED } });
  expect(await screen.findByRole("status")).toHaveTextContent(NOT_SAVED);
  await user.type(box, "two{Enter}");
  answer({ status: 502, json: { error: "llm_failed", message: "The design assistant could not answer: down" } });
  await screen.findByText("The design assistant could not answer: down");

  // Act: ask again; the question is in flight
  await user.type(box, "{Enter}");

  // Assert
  expect(screen.getByText(CHAT_SENDING)).toBeInTheDocument();
  expect(screen.getByRole("status")).toBeEmptyDOMElement();
});

test("the same warning on two answers in a row is said both times", async () => {
  // Arrange
  const answer = answeredInTurn();
  const { user, box } = renderChat();
  await user.type(box, "one{Enter}");
  answer({ status: 200, json: { chat: [QUESTION, ANSWER], warning: NOT_SAVED } });
  expect(await screen.findByRole("status")).toHaveTextContent(NOT_SAVED);

  // Act
  await user.type(box, "two{Enter}");

  // Assert: the status empties while the question is in flight, so the second warning is a change it announces
  expect(screen.getByRole("status")).toBeEmptyDOMElement();
  answer({ status: 200, json: { chat: [QUESTION, ANSWER, QUESTION, ANSWER], warning: NOT_SAVED } });
  await screen.findByText(NOT_SAVED);
  expect(screen.getByRole("status")).toHaveTextContent(NOT_SAVED);
});

test("the what-if table keeps whole words in the dock, so it scrolls in its region instead of breaking letters", () => {
  // The shared table cells break anywhere, which in the ~240 px dock shrinks every column to one letter
  // ("Wh / at- / if"). In the chat the cells break only between words, so the table is wider than the dock
  // and its own region scrolls sideways (found in the Phase 5a manual check).
  const rule = /\.chat-log \.data-table th,\s*\.chat-log \.data-table td\s*{([^}]*)}/.exec(chatCss)?.[1] ?? "";
  expect(rule).toMatch(/overflow-wrap:\s*normal/);
});

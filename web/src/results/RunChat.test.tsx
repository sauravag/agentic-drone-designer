import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import { afterEach, expect, test, vi } from "vitest";

import type { ChatEntry } from "../api/types";
import { fakeFetch } from "../test/fakeFetch";
import { META_DOCKER, META_HOST, RUN_DETAIL } from "../test/fixtures";
import { CHAT_BOX_LABEL, CHAT_SENDING, noLlmText, REVIEW_LATER } from "./chatCopy";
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

test("a failed send keeps the text and says why once", async () => {
  // Arrange
  fakeFetch({ [CHAT_PATH]: { status: 502, json: { error: "llm_failed", message: "The design assistant could not answer: down" } } });
  const { user, box } = renderChat();

  // Act
  await user.type(box, "Could it fly 3 h?{Enter}");

  // Assert
  const status = await screen.findByRole("status");
  expect(status).toHaveTextContent("The design assistant could not answer: down");
  expect(screen.getAllByText("The design assistant could not answer: down")).toHaveLength(1);
  expect(box).toHaveValue("Could it fly 3 h?");
  expect(box).toHaveFocus();
});

test("with no LLM the box is off and says why", () => {
  const { box } = renderChat({ llm: META_HOST.llm });

  expect(box).toBeDisabled();
  expect(screen.getByText(noLlmText())).toBeInTheDocument();
  expect(noLlmText()).toBe("The design chat needs an LLM. See “Choosing the LLM” in the README.");
  expect(box).toHaveAccessibleDescription(noLlmText());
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
  const answer = screen.getByText("Yes, at 4.2 kg.");
  expect(answer.compareDocumentPosition(shown) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

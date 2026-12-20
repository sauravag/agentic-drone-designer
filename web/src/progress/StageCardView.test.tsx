import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";

import { JOB_EVENTS } from "../test/fixtures";
import type { CardView } from "./progressState";
import { StageCardView, TONE_WORDS } from "./StageCardView";

const cardAt = (seq: number): CardView => {
  const event = JOB_EVENTS.find((e) => e.seq === seq);
  if (event?.kind !== "stage" || event.data.card === null) throw new Error(`no card at ${seq}`);
  return { ...event.data.card, seq };
};

test("a failed card says so in words and lists its lines and notes", () => {
  render(<StageCardView card={cardAt(11)} />);
  const article = screen.getByRole("article", { name: "Design check 1" });
  expect(within(article).getByRole("heading", { level: 3, name: "Design check 1" })).toBeInTheDocument();
  expect(article).toHaveTextContent("Did not pass");
  expect(within(article).getByText("1 of 5 checks failed: Endurance")).toBeInTheDocument();
  expect(within(article).getByText("fail: 1.4 h against the 2.0 h asked")).toBeInTheDocument();
  const notes = within(article).getByRole("list", { name: "What changed" });
  expect(notes).toHaveTextContent("Add 0.3 kg of battery");
});

test("a passed card says Passed; an information card says no tone word", () => {
  const ok = { ...cardAt(11), tone: "ok" as const, notes: [] };
  const { rerender } = render(<StageCardView card={ok} />);
  expect(screen.getByRole("article")).toHaveTextContent(TONE_WORDS.ok ?? "");
  expect(screen.queryByRole("list", { name: "What changed" })).toBeNull();
  rerender(<StageCardView card={{ ...ok, tone: "info" }} />);
  expect(screen.getByRole("article")).not.toHaveTextContent(/Passed|Did not pass/);
});

test("card text renders literally", () => {
  const hostile = { ...cardAt(11), headline: "<img src=x onerror=alert(1)>", notes: ["<b>bold</b>"] };
  const { container } = render(<StageCardView card={hostile} />);
  expect(container.querySelector("img")).toBeNull();
  expect(container.querySelector("b")).toBeNull();
  expect(screen.getByText("<b>bold</b>")).toBeInTheDocument();
});

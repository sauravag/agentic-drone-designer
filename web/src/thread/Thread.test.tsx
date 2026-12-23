import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import { expect, test, vi } from "vitest";

import type { ThreadEntry } from "../mission/missionState";
import { buildSheetModel } from "../sheet/sheetModel";
import { SCHEMA } from "../test/fixtures";
import { Thread } from "./Thread";

const MODEL = buildSheetModel(SCHEMA);
const WELCOME_TEXT =
  "Three ways to start: describe the mission below, pick a reference design, or fill in the mission sheet on the right. They stay in sync, so mix them freely.";

const ENDURANCE_EDIT: ThreadEntry = {
  id: 7,
  kind: "edit",
  undone: false,
  changes: [{ key: "endurance_hours", from: 2, to: 3, fromOrigin: "default", fromWriter: null, fromChatParse: null }],
};

type ThreadProps = ComponentProps<typeof Thread>;

function renderThread(entries: ThreadEntry[], overrides: Partial<ThreadProps> = {}) {
  const onUndo = vi.fn();
  const user = userEvent.setup();
  render(
    <Thread
      entries={entries}
      model={MODEL}
      canUndo={() => true}
      onUndo={onUndo}
      welcome={<p>gallery here</p>}
      {...overrides}
    />,
  );
  return { onUndo, user };
}

test("an edit note names the field, both values and offers Undo", async () => {
  // Arrange
  const { onUndo, user } = renderThread([ENDURANCE_EDIT]);

  // Act + Assert
  expect(screen.getByText("You set Endurance (h) to 3.0 (was 2.0)")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Undo: put back Endurance (h)" }));
  expect(onUndo).toHaveBeenCalledWith(7);
});

test("an edit note says a typed number as typed and a long one short, but never two that look the same", () => {
  const note = (id: number, from: number, to: number): ThreadEntry => ({ id, kind: "edit", undone: false, changes: [
    { key: "cruise_speed_ms", from, to, fromOrigin: "chat", fromWriter: 1, fromChatParse: 1 }] });
  renderThread([note(2, 27.77777777777778, 20.1234567), note(3, 27.77777777777778, 27.7778)]);
  expect(screen.getByText("You set Cruise speed (m/s) to 20.1234567 (was 27.7778)")).toBeInTheDocument();
  expect(screen.getByText("You set Cruise speed (m/s) to 27.7778 (was 27.77778)")).toBeInTheDocument();
});

test("a multi-field edit joins its changes and falls back to the key for an unknown field", () => {
  const entry: ThreadEntry = {
    id: 3,
    kind: "edit",
    undone: false,
    changes: [
      { key: "endurance_hours", from: 2, to: 3, fromOrigin: "default", fromWriter: null, fromChatParse: null },
      { key: "mystery_key", from: null, to: "x", fromOrigin: "default", fromWriter: null, fromChatParse: null },
    ],
  };
  renderThread([entry]);

  expect(screen.getByText("You set Endurance (h) to 3.0 (was 2.0); mystery_key to x (was —)")).toBeInTheDocument();
});

test("Undo is disabled once the field changed again", () => {
  renderThread([ENDURANCE_EDIT], { canUndo: () => false });

  expect(screen.getByRole("button", { name: "Undo: put back Endurance (h)" })).toBeDisabled();
});

test("an undone note says so and has no Undo button", () => {
  renderThread([{ ...ENDURANCE_EDIT, undone: true } as ThreadEntry]);

  expect(screen.getByText("Undone")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Undo/ })).toBeNull();
});

test("chips and notes render as text, never HTML", () => {
  renderThread([
    {
      id: 1,
      kind: "understood",
      chips: [{ field: "endurance_hours", label: "Endurance (h)", text: "<b>6</b>" }],
      notes: ["**bold** [x](http://evil)"],
    },
  ]);

  expect(screen.getByText("Understood · filled in on the sheet")).toBeInTheDocument();
  expect(screen.getByText("Endurance (h)")).toBeInTheDocument();
  expect(screen.getByText("<b>6</b>")).toBeInTheDocument();
  expect(screen.getByText("Notes from reading the description")).toBeInTheDocument();
  expect(screen.getByText("**bold** [x](http://evil)")).toBeInTheDocument();
  expect(document.querySelector(".thread b, .thread a")).toBeNull();
});

test("an understood card without notes has no notes heading", () => {
  renderThread([{ id: 1, kind: "understood", chips: [{ field: "a", label: "A", text: "1" }], notes: [] }]);

  expect(screen.queryByText("Notes from reading the description")).toBeNull();
});

test("the thread is a polite live log", () => {
  renderThread([]);

  expect(screen.getByRole("log", { name: "Conversation" })).toHaveAttribute("aria-live", "polite");
});

test("the welcome line and its node come before every entry", () => {
  renderThread([{ id: 1, kind: "user", text: "carry a camera" }]);

  const text = screen.getByRole("log").textContent ?? "";
  expect(text.indexOf(WELCOME_TEXT)).toBe(0);
  expect(text.indexOf("gallery here")).toBeGreaterThan(0);
  expect(text.indexOf("carry a camera")).toBeGreaterThan(text.indexOf("gallery here"));
});

test("user, agent, reference and defaults entries render their text", () => {
  renderThread([
    { id: 1, kind: "user", text: "<i>survey</i> the ridge" },
    { id: 2, kind: "agent", text: "How long should it stay up?" },
    { id: 3, kind: "reference", name: "G1 electric fixed-wing (reference)" },
    { id: 4, kind: "defaults" },
  ]);

  expect(screen.getByText("<i>survey</i> the ridge")).toBeInTheDocument();
  expect(screen.getByText("How long should it stay up?")).toBeInTheDocument();
  expect(
    screen.getByText("Started from G1 electric fixed-wing (reference). Every field now holds its values."),
  ).toBeInTheDocument();
  expect(screen.getByText("Started from the defaults.")).toBeInTheDocument();
  expect(document.querySelector(".thread i")).toBeNull();
});

test("an error entry lists its field errors", () => {
  renderThread([
    {
      id: 9,
      kind: "error",
      message: "The mission sheet has invalid values.",
      details: ["Endurance (h): must be at most 48."],
    },
  ]);

  expect(screen.getByText("The mission sheet has invalid values.")).toBeInTheDocument();
  const list = screen.getByRole("list");
  expect(within(list).getByText("Endurance (h): must be at most 48.")).toBeInTheDocument();
});

const TWO_FIELD_EDIT: ThreadEntry = {
  id: 11,
  kind: "edit",
  undone: false,
  changes: [
    { key: "endurance_hours", from: 2, to: 3, fromOrigin: "default", fromWriter: null, fromChatParse: null },
    { key: "cruise_speed_ms", from: 18, to: 20, fromOrigin: "default", fromWriter: null, fromChatParse: null },
  ],
};

test("Undo on a multi-field edit names how many fields it puts back", async () => {
  const { onUndo, user } = renderThread([TWO_FIELD_EDIT]);

  await user.click(screen.getByRole("button", { name: "Undo: put back 2 fields" }));

  expect(onUndo).toHaveBeenCalledWith(11);
});

test("a disabled Undo says why", () => {
  renderThread([ENDURANCE_EDIT], { canUndo: () => false });

  const undo = screen.getByRole("button", { name: "Undo: put back Endurance (h)" });
  expect(undo).toBeDisabled();
  expect(undo).toHaveAccessibleDescription("Changed since this edit");
  expect(undo).toHaveAttribute("title", "Changed since this edit");
});

test("an available Undo has no reason attached", () => {
  renderThread([ENDURANCE_EDIT]);

  const undo = screen.getByRole("button", { name: "Undo: put back Endurance (h)" });
  expect(undo).toHaveAccessibleDescription("");
  expect(undo).not.toHaveAttribute("title");
});

test("hostile text in an error and a reference name renders literally", () => {
  renderThread([
    { id: 1, kind: "reference", name: "<img src=x onerror=alert(1)>" },
    { id: 2, kind: "error", message: "<script>alert(1)</script>", details: ["<a href='http://evil'>x</a>"] },
  ]);

  expect(
    screen.getByText("Started from <img src=x onerror=alert(1)>. Every field now holds its values."),
  ).toBeInTheDocument();
  expect(screen.getByText("<script>alert(1)</script>")).toBeInTheDocument();
  expect(screen.getByText("<a href='http://evil'>x</a>")).toBeInTheDocument();
  expect(document.querySelector(".thread img, .thread script, .thread a")).toBeNull();
});

test("error entries are not alerts: the polite log announces them once", () => {
  renderThread([{ id: 9, kind: "error", message: "Server unreachable.", details: [] }]);

  expect(screen.getByText("Server unreachable.")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("each new entry is scrolled into view, newest last", () => {
  const scrolled: Element[] = [];
  const original = Element.prototype.scrollIntoView;
  Element.prototype.scrollIntoView = vi.fn(function (this: Element) {
    scrolled.push(this);
  });
  try {
    const { rerender } = render(
      <Thread entries={[]} model={MODEL} canUndo={() => true} onUndo={vi.fn()} welcome={null} />,
    );
    expect(scrolled).toHaveLength(0);

    const entries: ThreadEntry[] = [{ id: 1, kind: "user", text: "first" }, { id: 2, kind: "agent", text: "newest" }];
    rerender(<Thread entries={entries} model={MODEL} canUndo={() => true} onUndo={vi.fn()} welcome={null} />);

    expect(scrolled).toHaveLength(1);
    const thread = screen.getByRole("log");
    expect(thread.lastElementChild).toBe(scrolled[0]);
    expect(screen.getByText("newest").compareDocumentPosition(scrolled[0]!) & Node.DOCUMENT_POSITION_FOLLOWING)
      .toBeTruthy();
  } finally {
    Element.prototype.scrollIntoView = original;
  }
});

import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import type { FakeRoutes } from "../test/fakeFetch";
import { rawExploreResponse, rawRunDetail } from "../test/fixtures";
import {
  chip, DRAFT_PATH, EXPLORE_PATH, optionsPanel, outcomeHeading, RUN_ID, showResults, spokenText, unexploredRun,
} from "../test/resultsHarness";
import { holdRoute } from "../test/shellHarness";
import { CHAT_BOX_LABEL } from "./chatCopy";
import {
  ALTERNATIVES_HEADING, droppedCardsText, EXPLORE_BUSY_TEXT, EXPLORE_HELP, EXPLORE_LABEL,
} from "./optionsCopy";

vi.mock("./LazyAircraftView", () => ({ LazyAircraftView: () => null }));

afterEach(() => { vi.unstubAllGlobals(); });

const CHIP = "Explore lighter alternatives";
const EXPLORED = rawExploreResponse();
const EXPLORES: FakeRoutes = { [`POST ${EXPLORE_PATH}`]: { status: 200, json: EXPLORED } };
const FAILURE = "Exploring alternatives failed unexpectedly; details are in the server log.";
const FAILS: FakeRoutes = { [`POST ${EXPLORE_PATH}`]: { status: 500, json: { error: "internal", message: FAILURE } } };
const exploreButton = (): HTMLElement => within(optionsPanel()).getByRole("button", { name: EXPLORE_LABEL });
const alternatives = (): HTMLElement => screen.getByRole("heading", { name: ALTERNATIVES_HEADING });

/** The planted run with these options; the rest of the block says nothing. */
function withOptions(options: object) {
  return { ...rawRunDetail(), suggestions: [],
    options: { note: null, explanation: null, closure: null, alternatives: null, can_explore: false, ...options } };
}

test("closing options are cards with the server's words; the rest are lines", async () => {
  // Arrange
  const hostile = "Endurance (h) 2 → 1.5 <img src=x onerror=alert(1)>";
  const [card] = rawRunDetail().options.alternatives.cards;
  const closure = { heading: "Options that would close the design",
    cards: [{ ...card, title: hostile, detail: "MTOW 4.2 kg" }],
    others_heading: "Other options (checked and not closing, or not checked):",
    others: ["Range (km): not checked (ran out of time)"], empty: null };

  // Act
  await showResults({ raw: withOptions({ note: "Checked 2 changes.",
    explanation: "First line.\nSecond line.", closure }) });

  // Assert
  const panel = optionsPanel();
  expect(within(panel).getByText("Checked 2 changes.")).toBeInTheDocument();
  expect(within(panel).getByText(/First line\./).textContent).toBe("First line.\nSecond line.");
  const cards = within(panel).getByRole("list", { name: "Options that would close the design" });
  expect(within(cards).getAllByRole("listitem")).toHaveLength(1);
  expect(within(cards).getByText(hostile)).toBeInTheDocument();
  expect(within(cards).getByText("MTOW 4.2 kg")).toBeInTheDocument();
  expect(panel.querySelector("img")).toBeNull();
  expect(within(cards).getByRole("button", { name: `Select: ${hostile}` })).toHaveTextContent(/^Select$/);
  const others = within(panel).getByRole("list", { name: closure.others_heading });
  expect(within(others).getByText("Range (km): not checked (ran out of time)")).toBeInTheDocument();
  expect(within(panel).queryByRole("button", { name: EXPLORE_LABEL })).toBeNull();
  // The options answer the verdict, so they come right after it.
  expect(screen.getByRole("region", { name: "Verdict" }).nextElementSibling).toBe(panel);
});

test("a run with no options shows no panel", async () => {
  await showResults({ raw: withOptions({}) });
  expect(screen.queryByRole("region", { name: "Options" })).toBeNull();
});

test("cards the page could not read are counted in words, also when none is left", async () => {
  const [card] = rawRunDetail().options.alternatives.cards;
  const panel = { heading: "Options that would close the design", others_heading: null, others: [], empty: null };
  const { unmount } = await showResults({ raw: withOptions({ closure: { ...panel, cards: [card, { title: 3 }] } }) });
  expect(within(optionsPanel()).getByText("1 option couldn't be shown.")).toBeInTheDocument();
  expect(within(optionsPanel()).getAllByRole("button")).toHaveLength(1);
  unmount();

  await showResults({ raw: withOptions({ closure: { ...panel, cards: [{}, { title: 3 }] } }) });
  expect(within(optionsPanel()).getByText(droppedCardsText(2))).toHaveTextContent("2 options couldn't be shown.");
  expect(within(optionsPanel()).queryByRole("list")).toBeNull();
});

test("an explore that found nothing says so in the server's words", async () => {
  const empty = "No alternative within the explored ranges makes this design lighter.";
  await showResults({ raw: withOptions({ can_explore: true, alternatives: { heading: "Alternatives", cards: [],
    others_heading: null, others: [], empty } }) });
  expect(within(optionsPanel()).getByText(empty)).toBeInTheDocument();
  expect(exploreButton()).toBeInTheDocument();
});

test("exploring shows the busy text, then the alternatives, and says so once", async () => {
  // Arrange
  let release = (): void => undefined;
  const { posts, user } = await showResults({ raw: unexploredRun(), routes: EXPLORES,
    beforeRender: () => { release = holdRoute(EXPLORE_PATH); } });
  expect(exploreButton()).toHaveAccessibleDescription(EXPLORE_HELP);

  // Act
  await user.click(exploreButton());

  // Assert: busy, said once, focus still on the button
  expect(within(optionsPanel()).getByText(EXPLORE_BUSY_TEXT)).toBeInTheDocument();
  expect(exploreButton()).toHaveAttribute("aria-disabled", "true");
  expect(exploreButton()).toHaveAccessibleDescription(EXPLORE_BUSY_TEXT);
  expect(exploreButton()).toHaveFocus();
  expect(chip(CHIP)).toHaveAttribute("aria-disabled", "true");
  const saying = screen.getAllByRole("status").filter((region) => region.textContent?.includes(EXPLORE_BUSY_TEXT));
  expect(saying).toHaveLength(1);
  expect(spokenText()).toBe(EXPLORE_BUSY_TEXT);

  act(release);
  await waitFor(() => expect(alternatives()).toHaveFocus());
  expect(posts()).toHaveLength(1);
  expect(within(optionsPanel()).getByText(EXPLORED.options.alternatives.cards[0].title)).toBeInTheDocument();
  expect(spokenText()).toBe(EXPLORED.spoken);
  expect(within(optionsPanel()).queryByText(EXPLORE_BUSY_TEXT)).toBeNull();
  expect(screen.queryByRole("button", { name: CHIP })).toBeNull(); // the offer goes once the run is explored
  expect(chip(EXPLORED.suggestions[0].text)).toBeInTheDocument();
});

test("a second press sends nothing", async () => {
  let release = (): void => undefined;
  const { posts, user } = await showResults({ raw: unexploredRun(), routes: EXPLORES,
    beforeRender: () => { release = holdRoute(EXPLORE_PATH); } });
  await user.dblClick(exploreButton());
  await user.click(chip(CHIP));
  await user.keyboard("{Enter}");
  act(release);
  await waitFor(() => expect(spokenText()).toBe(EXPLORED.spoken));
  expect(posts()).toHaveLength(1);
});

test("explore from a chip on the Report tab ends on the Alternatives heading", async () => {
  const { user } = await showResults({ raw: unexploredRun(), routes: EXPLORES });
  await user.click(screen.getByRole("tab", { name: "Report" }));

  chip(CHIP).focus();
  await user.keyboard("{Enter}");

  await waitFor(() => expect(alternatives()).toHaveFocus());
  expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
});

test("explore that ends while the user types in the chat leaves focus there", async () => {
  let release = (): void => undefined;
  const { user } = await showResults({ raw: unexploredRun(), routes: EXPLORES,
    beforeRender: () => { release = holdRoute(EXPLORE_PATH); } });
  await user.click(screen.getByRole("tab", { name: "Report" }));
  await user.click(chip(CHIP));
  const box = screen.getByRole("textbox", { name: CHAT_BOX_LABEL });
  await user.type(box, "What about");

  act(release);

  await waitFor(() => expect(spokenText()).toBe(EXPLORED.spoken));
  expect(box).toHaveFocus();
  expect(box).toHaveValue("What about");
  expect(screen.getByRole("tab", { name: "Report" })).toHaveAttribute("aria-selected", "true");
  // Changing tabs keeps the result.
  await user.click(screen.getByRole("tab", { name: "Overview" }));
  expect(alternatives()).toBeInTheDocument();
});

test("alternatives that cannot be shown are explained on Overview in the server's words", async () => {
  // The offer stays, as the server sends it for a result with nothing to show; no other option is left either.
  const spoken = "Alternatives were found but cannot be shown; details are in the server log.";
  const lost = { ...EXPLORED, options: { ...EXPLORED.options, alternatives: null, can_explore: false },
    suggestions: [{ kind: "explore", text: CHIP }], spoken };
  const { user } = await showResults({ raw: unexploredRun(),
    routes: { [`POST ${EXPLORE_PATH}`]: { status: 200, json: lost } } });
  await user.click(screen.getByRole("tab", { name: "Report" }));
  await user.click(chip(CHIP));

  await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true"));
  expect(within(optionsPanel()).getByText(spoken)).toBeVisible();
  expect(spokenText()).toBe(spoken);
  expect(chip(CHIP)).toHaveFocus();
});

/** An explore's answer with these endurance alternatives, each with its review chip. */
function exploredTo(...hours: number[]) {
  const [card] = EXPLORED.options.alternatives.cards;
  const change = (h: number) => ({ ...card.change, requirements: { endurance_hours: h } });
  const cards = hours.map((h) => ({ ...card, title: `Endurance ${h}`, change: change(h) }));
  return { ...EXPLORED, options: { ...EXPLORED.options, alternatives: { ...EXPLORED.options.alternatives, cards } },
    suggestions: hours.map((h) => ({ kind: "review", text: `Review: ${h}`, source: "option", change: change(h) })) };
}

test.each([
  ["a card", () => within(optionsPanel()), "Select: Endurance"],
  ["a chip", () => within(document.body), "Review:"],
])("after a second explore, focus on %s stays with its own option, or goes to the Alternatives",
  async (_what, inside, name) => {
    const button = (hours: number): HTMLElement => inside().getByRole("button", { name: `${name} ${hours}` });
    let answer = exploredTo(1.5, 1.2);
    let release = (): void => undefined;
    const { user } = await showResults({ raw: unexploredRun(),
      routes: { [`POST ${EXPLORE_PATH}`]: () => ({ status: 200, json: answer }) } });
    await user.click(exploreButton());
    await waitFor(() => expect(alternatives()).toHaveFocus());

    // 1.2 moves to the first place: focus moves with it.
    answer = exploredTo(1.2, 1);
    release = holdRoute(EXPLORE_PATH);
    await user.click(exploreButton());
    button(1.2).focus();
    act(release);
    await waitFor(() => expect(button(1)).toBeInTheDocument());
    expect(button(1.2)).toHaveFocus();

    // 1.2 goes: focus is caught by the heading, not given to the option in its place.
    answer = exploredTo(1, 0.5);
    release = holdRoute(EXPLORE_PATH);
    await user.click(exploreButton());
    button(1.2).focus();
    act(release);
    await waitFor(() => expect(alternatives()).toHaveFocus());
  });

test("two options with the same change are both listed", async () => {
  const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
  const { user } = await showResults({ raw: unexploredRun(),
    routes: { [`POST ${EXPLORE_PATH}`]: { status: 200, json: exploredTo(1.5, 1.5) } } });
  await user.click(exploreButton());
  await waitFor(() => expect(within(optionsPanel()).getAllByText("Endurance 1.5")).toHaveLength(2));
  expect(error).not.toHaveBeenCalled(); // no duplicate keys
  error.mockRestore();
});

test("a refused option keeps its reason when an explore sends the options again", async () => {
  const refusal = "Not now.";
  const { user } = await showResults({ raw: unexploredRun(), routes: { ...EXPLORES,
    [`POST ${DRAFT_PATH}`]: { status: 409, json: { error: "busy", message: refusal } } } });
  await user.click(exploreButton());
  const select = await within(optionsPanel()).findByRole("button", { name: /^Select: / });
  await user.click(select);
  await waitFor(() => expect(select).toHaveAccessibleDescription(refusal));

  await user.click(exploreButton());
  await waitFor(() => expect(spokenText()).toBe(EXPLORED.spoken));
  expect(within(optionsPanel()).getByRole("button", { name: /^Select: / })).toHaveAccessibleDescription(refusal);
});

test("alternatives the page cannot read leave focus on the results, never on the page", async () => {
  const lost = { ...EXPLORED, options: { ...EXPLORED.options, alternatives: { cards: 3 } }, suggestions: [],
    spoken: "Alternatives were found but cannot be shown; details are in the server log." };
  const { user } = await showResults({ raw: unexploredRun(),
    routes: { [`POST ${EXPLORE_PATH}`]: { status: 200, json: lost } } });
  await user.click(chip(CHIP));
  await waitFor(() => expect(spokenText()).toBe(lost.spoken));
  await waitFor(() => expect(outcomeHeading()).toHaveFocus());
});

test("a failed explore says why once and can be pressed again", async () => {
  // Arrange
  const { posts, user } = await showResults({ raw: unexploredRun(), routes: FAILS });

  // Act
  await user.click(exploreButton());

  // Assert: once in the status region, once beside the button that was pressed, and not beside the chip
  expect(await within(optionsPanel()).findByText(FAILURE)).toBeInTheDocument();
  expect(spokenText()).toBe(FAILURE);
  expect(screen.getAllByText(FAILURE)).toHaveLength(2);
  expect(exploreButton()).toHaveFocus();
  expect(exploreButton()).not.toHaveAttribute("aria-disabled");
  expect(exploreButton()).toHaveAccessibleDescription(`${EXPLORE_HELP} ${FAILURE}`);

  // The same failure again is said again: the region changes in between.
  const release = holdRoute(EXPLORE_PATH);
  await user.click(exploreButton());
  expect(spokenText()).toBe(EXPLORE_BUSY_TEXT);
  expect(within(optionsPanel()).queryByText(FAILURE)).toBeNull();
  act(release);
  await waitFor(() => expect(spokenText()).toBe(FAILURE));
  expect(posts()).toHaveLength(2);
});

test("a failed explore from a chip is explained beside the chip", async () => {
  const { user } = await showResults({ raw: unexploredRun(), routes: FAILS });
  await user.click(chip(CHIP));
  await waitFor(() => expect(chip(CHIP)).toHaveAccessibleDescription(FAILURE));
  expect(chip(CHIP)).toHaveFocus();
  expect(exploreButton()).toHaveAccessibleDescription(EXPLORE_HELP);
});

test("a failure shows at the control that started the explore, not at one pressed meanwhile", async () => {
  let release = (): void => undefined;
  const { user } = await showResults({ raw: unexploredRun(), routes: FAILS,
    beforeRender: () => { release = holdRoute(EXPLORE_PATH); } });
  await user.click(exploreButton());
  await user.click(chip(CHIP));
  act(release);
  await waitFor(() => expect(exploreButton()).toHaveAccessibleDescription(`${EXPLORE_HELP} ${FAILURE}`));
  expect(chip(CHIP)).not.toHaveAccessibleDescription();
});

test("focus on the chip that the result replaces goes to the Alternatives, not to the chip in its place", async () => {
  let release = (): void => undefined;
  const { user } = await showResults({ raw: unexploredRun(), routes: { [`POST ${EXPLORE_PATH}`]: { status: 200,
    json: { ...EXPLORED, suggestions: [unexploredRun().suggestions[0], ...EXPLORED.suggestions] } } },
    beforeRender: () => { release = holdRoute(EXPLORE_PATH); } });
  await user.click(exploreButton());
  chip(CHIP).focus();
  act(release);
  await waitFor(() => expect(spokenText()).toBe(EXPLORED.spoken));
  await waitFor(() => expect(alternatives()).toHaveFocus());
});

test("alternatives that could not be saved are shown with the warning", async () => {
  const warning = "The alternatives could not be saved to the run folder; details are in the server log.";
  const { user } = await showResults({ raw: unexploredRun(),
    routes: { [`POST ${EXPLORE_PATH}`]: { status: 200, json: { ...EXPLORED, warning } } } });
  await user.click(exploreButton());
  expect(await within(optionsPanel()).findByText(warning)).toBeInTheDocument();
  expect(spokenText()).toBe(`${EXPLORED.spoken} ${warning}`);
});

test("two notices of the same text are both shown", async () => {
  const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
  const text = "Details are in the server log.";
  const { user } = await showResults({ raw: unexploredRun(), routes: { [`POST ${EXPLORE_PATH}`]: { status: 200,
    json: { ...EXPLORED, options: { ...EXPLORED.options, alternatives: null }, spoken: text, warning: text } } } });
  await user.click(exploreButton());
  await waitFor(() => expect(within(optionsPanel()).getAllByText(text)).toHaveLength(2));
  expect(error).not.toHaveBeenCalled(); // no duplicate keys
  error.mockRestore();
});

test("leaving the results drops the explore's answer", async () => {
  const { unmount, user } = await showResults({ raw: unexploredRun() });
  let signal: AbortSignal | null | undefined;
  vi.stubGlobal("fetch", (_path: string, init: RequestInit) => {
    signal = init.signal;
    return new Promise<Response>(() => undefined);
  });
  await user.click(exploreButton());
  expect(signal?.aborted).toBe(false);
  unmount();
  expect(signal?.aborted).toBe(true);
});

test("Select opens the option's draft and runs nothing", async () => {
  const raw = rawRunDetail();
  const [card] = raw.options.alternatives.cards;
  const { posts, user } = await showResults({ raw });
  await user.click(within(optionsPanel()).getByRole("button", { name: `Select: ${card.title}` }));
  expect(posts().map(({ path, body }) => ({ path, body }))).toEqual([
    { path: DRAFT_PATH, body: { source: "option", change: card.change } }]);
  expect(posts().some(({ path }) => path === `/api/runs/${RUN_ID}/rerun`)).toBe(false);
});

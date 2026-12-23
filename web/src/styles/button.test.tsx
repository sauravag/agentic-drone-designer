import { render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { ConnectionNotice } from "../progress/ConnectionNotice";
import { RunEnded } from "../progress/RunEnded";
import { TRY_AGAIN } from "../results/resultsCopy";
import { ResultsScreen } from "../results/ResultsScreen";
import { fakeFetch } from "../test/fakeFetch";
import { META_DOCKER } from "../test/fixtures";
import { FINISHED_RUN, showResults } from "../test/resultsHarness";
import baseCss from "./base.css?raw";

vi.mock("../results/LazyAircraftView", () => ({ LazyAircraftView: () => null }));

afterEach(() => { vi.unstubAllGlobals(); });

const looksShared = (): boolean => screen.getAllByRole("button").every((button) => button.classList.contains("button"));

test("the plain buttons share one rule instead of the browser's own look", async () => {
  expect(baseCss).toMatch(/^\.button {/m);

  const ended = render(<RunEnded onBackToSheet={vi.fn()} ended={{ progress: null, shouldTakeFocus: false,
    outcome: { kind: "lost", jobId: "j1", runId: null, message: "Gone." } }} />);
  expect(looksShared()).toBe(true);
  ended.unmount();

  const notice = render(<ConnectionNotice state={{ kind: "gave_up", message: "Lost." }} onReconnect={vi.fn()} />);
  expect(looksShared()).toBe(true);
  notice.unmount();

  fakeFetch({});
  const failed = render(<ResultsScreen run={FINISHED_RUN} missionName="Demo" llm={META_DOCKER.llm} chatMaxChars={2000}
    onBackToSheet={vi.fn()} onOpenRerun={vi.fn()} />);
  await screen.findByRole("button", { name: TRY_AGAIN });
  expect(looksShared()).toBe(true);
  failed.unmount();

  await showResults();
  const actions = document.querySelectorAll(".results-actions button");
  expect(actions).toHaveLength(3);
  expect([...actions].every((button) => button.classList.contains("button"))).toBe(true);
});

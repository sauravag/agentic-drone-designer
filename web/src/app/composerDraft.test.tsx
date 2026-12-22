/** The describe box's unsent text is part of the draft: it outlives the results screen and goes with New design. */
import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";

import { BACK_TO_SHEET } from "../progress/RunEnded";
import { META_DOCKER } from "../test/fixtures";
import { COAST_RESULTS, finishedHeading, renderShell, sheetDesign, STARTED, useShellTestSetup } from "../test/shellHarness";

useShellTestSetup();

const BOX = "Describe the mission";
const UNSENT = "Six hours on station";
const PREVIEW_FAILED = "The LLM is down.";
const box = (): HTMLElement => screen.getByRole("textbox", { name: BOX });

test("unsent text survives a run that finishes and comes back after Back", async () => {
  const { user } = renderShell(META_DOCKER, STARTED);
  await user.type(box(), UNSENT);

  await user.click(sheetDesign());
  await finishedHeading();
  expect(screen.queryByRole("textbox", { name: BOX })).toBeNull();
  await user.click(screen.getByRole("button", { name: BACK_TO_SHEET }));

  expect(box()).toHaveValue(UNSENT);
});

test("unsent text survives opening an earlier run and coming back", async () => {
  const { user } = renderShell(META_DOCKER, COAST_RESULTS);
  await user.type(box(), UNSENT);

  await user.click(await screen.findByRole("button", { name: /Coast watch/ }));
  await finishedHeading();
  await user.click(screen.getByRole("button", { name: BACK_TO_SHEET }));

  expect(box()).toHaveValue(UNSENT);
});

test("New design clears the unsent text", async () => {
  const { user } = renderShell(META_DOCKER, COAST_RESULTS);
  await user.type(box(), UNSENT);

  await user.click(screen.getByRole("button", { name: "New design" }));

  expect(box()).toHaveValue("");
});

test("a failed preview is not said again after the run and Back", async () => {
  const { user } = renderShell(META_DOCKER, { ...STARTED,
    "POST /api/parse": { status: 502, json: { error: "llm_failed", message: PREVIEW_FAILED } } });
  await user.type(box(), UNSENT);
  await user.click(screen.getByRole("button", { name: "Preview" }));
  expect(await screen.findByText(PREVIEW_FAILED)).toBeInTheDocument();

  await user.click(sheetDesign());
  await finishedHeading();
  await user.click(screen.getByRole("button", { name: BACK_TO_SHEET }));

  await waitFor(() => expect(box()).toHaveValue(UNSENT));
  expect(screen.queryByText(PREVIEW_FAILED)).toBeNull();
  const form = box().closest("form") as HTMLElement;
  expect(within(form).getByRole("status")).toBeEmptyDOMElement();
});

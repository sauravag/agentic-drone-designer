import { screen } from "@testing-library/react";
import { expect, test } from "vitest";

import type { Schema } from "../api/types";
import { META_HOST, SCHEMA } from "../test/fixtures";
import { renderShell, sheet, sheetDesign, STARTED, useShellTestSetup } from "../test/shellHarness";

const DAMAGED = "The laser kit settings can't be shown: their description didn't read. New designs use the default settings.";

useShellTestSetup();

const withoutForm = (is_form_damaged: boolean): Schema =>
  ({ ...SCHEMA, fabrication: { ...SCHEMA.fabrication, form: null, is_form_damaged } });

test("a damaged kit form costs only the kit settings: the sheet says so and Design still works", async () => {
  const { calls, user } = renderShell(META_HOST, STARTED, withoutForm(true));

  expect(sheet()).toHaveTextContent(DAMAGED);
  await user.click(sheetDesign());

  const body = calls.find((call) => call.method === "POST" && call.path === "/api/runs")!.body;
  expect(body).toMatchObject({ requirements: SCHEMA.defaults });
  expect(body).not.toHaveProperty("kit");
});

test("an older server's schema, without the kit form, says nothing about it", () => {
  renderShell(META_HOST, STARTED, withoutForm(false));
  expect(screen.queryByText(DAMAGED)).not.toBeInTheDocument();
});

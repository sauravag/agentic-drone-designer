/** What is on screen is what runs: the box, the thread's note and the request hold the same number. */
import { screen, within } from "@testing-library/react";
import { expect, test } from "vitest";

import type { RunRequestBody } from "../api/types";
import { META_HOST } from "../test/fixtures";
import { renderShell, setField, sheetDesign, STARTED, useShellTestSetup } from "../test/shellHarness";

useShellTestSetup();

test("a number with more digits than its field usually shows is shown, noted and sent whole", async () => {
  const { calls, user } = renderShell(META_HOST, STARTED);
  await setField(user, "Range: radius from base (km)", "15.4");
  await setField(user, "Endurance (h)", "2.04");
  await setField(user, "Li-ion max discharge rate (C)", "3.0625");

  expect(screen.getByLabelText("Range: radius from base (km)")).toHaveValue("15.4");
  expect(screen.getByLabelText("Endurance (h)")).toHaveValue("2.04");
  expect(screen.getByLabelText("Li-ion max discharge rate (C)")).toHaveValue("3.0625");
  expect(within(screen.getByRole("log")).getByText("You set Range: radius from base (km) to 15.4 (was 15)")).toBeInTheDocument();
  expect(within(screen.getByRole("log")).getByText("You set Endurance (h) to 2.04 (was 2.0)")).toBeInTheDocument();

  await user.click(sheetDesign());
  const body = calls.find(({ method, path }) => method === "POST" && path === "/api/runs")!.body as RunRequestBody;
  expect(body.requirements).toMatchObject({ combat_radius_km: 15.4, endurance_hours: 2.04 });
  expect(body.design_assumptions).toMatchObject({ liion_max_c_rate: 3.0625 });
});

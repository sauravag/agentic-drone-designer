/** What is on screen is what runs: the box, the thread's note and the request hold the same number. */
import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";

import type { RunRequestBody } from "../api/types";
import { META_DOCKER, META_HOST, parseResponse, SCHEMA } from "../test/fixtures";
import { renderShell, setField, sheetDesign, STARTED, useShellTestSetup } from "../test/shellHarness";

useShellTestSetup();

test("a number with more digits than its field usually shows is shown, noted and sent whole", async () => {
  const { calls, user } = renderShell(META_HOST, STARTED);
  await setField(user, "Range: radius from base (km)", "15.4");
  await setField(user, "Endurance (h)", "2.0400001");
  await setField(user, "Li-ion power-cell max discharge (C)", "3.0625");

  expect(screen.getByLabelText("Range: radius from base (km)")).toHaveValue("15.4");
  expect(screen.getByLabelText("Endurance (h)")).toHaveValue("2.0400001");
  expect(screen.getByLabelText("Li-ion power-cell max discharge (C)")).toHaveValue("3.0625");
  expect(within(screen.getByRole("log")).getByText("You set Range: radius from base (km) to 15.4 (was 15)")).toBeInTheDocument();
  expect(within(screen.getByRole("log")).getByText("You set Endurance (h) to 2.0400001 (was 2.0)")).toBeInTheDocument();

  await user.click(sheetDesign());
  const body = calls.find(({ method, path }) => method === "POST" && path === "/api/runs")!.body as RunRequestBody;
  expect(body.requirements).toMatchObject({ combat_radius_km: 15.4, endurance_hours: 2.0400001 });
  expect(body.design_assumptions).toMatchObject({ liion_power_cell_max_c_rate: 3.0625 });
});

test("a long number from the description shows as the card says it, and is sent whole", async () => {
  const speed = 27.77777777777778;
  const parsed = parseResponse({ fields: { cruise_speed_ms: speed },
    chips: [{ field: "cruise_speed_ms", label: "Cruise speed (m/s)", text: "27.7778" }] });
  const { calls, user } = renderShell(META_DOCKER,
    { "POST /api/parse": { status: 200, json: parsed }, ...STARTED });
  await user.type(screen.getByLabelText("Describe the mission"), "Cruise at 100 km/h{Enter}");
  const box = screen.getByLabelText("Cruise speed (m/s)");
  await waitFor(() => expect(box).toHaveValue("27.7778"));
  await user.click(box);
  await user.tab();

  await user.click(sheetDesign());
  const body = calls.find(({ method, path }) => method === "POST" && path === "/api/runs")!.body as RunRequestBody;
  expect(body.requirements.cruise_speed_ms).toBe(speed);
});

test("a hand limit the server takes as its default goes back to it on leaving the box", async () => {
  const limit = "Max stall speed for a hand launch (m/s)";
  const { calls, user } = renderShell(META_HOST, STARTED);
  await setField(user, limit, "8.338");
  expect(screen.getByLabelText(limit)).toHaveValue("8.33");
  await setField(user, limit, "9");
  await setField(user, limit, "8.331");
  expect(screen.getByLabelText(limit)).toHaveValue("8.33");
  expect(within(screen.getByRole("log")).getByText(`You set ${limit} to 8.33 (was 9.00)`)).toBeInTheDocument();
  await setField(user, "Max take-off mass for a hand launch (kg)", "9.074"); // over the bound, but it runs as 9.07
  expect(screen.getByLabelText("Max take-off mass for a hand launch (kg)")).toHaveValue("9.07");

  await user.click(sheetDesign());
  const body = calls.find(({ method, path }) => method === "POST" && path === "/api/runs")!.body as RunRequestBody;
  expect(body.requirements).toEqual(SCHEMA.defaults);
});

test("a hand limit in a description that would run as the default reaches the sheet as the default", async () => {
  const parsed = parseResponse({ fields: { hand_launch_max_stall_speed_ms: 8.338, hand_launch_max_mtow_kg: 9.06 } });
  const { calls, user } = renderShell(META_DOCKER,
    { "POST /api/parse": { status: 200, json: parsed }, ...STARTED });
  await user.type(screen.getByLabelText("Describe the mission"), "Thrown by hand{Enter}");
  await waitFor(() => expect(screen.getByLabelText("Max take-off mass for a hand launch (kg)")).toHaveValue("9.06"));
  expect(screen.getByLabelText("Max stall speed for a hand launch (m/s)")).toHaveValue("8.33");

  await user.click(sheetDesign());
  const body = calls.find(({ method, path }) => method === "POST" && path === "/api/runs")!.body as RunRequestBody;
  expect(body.requirements).toMatchObject({ hand_launch_max_mtow_kg: 9.06,
    hand_launch_max_stall_speed_ms: SCHEMA.defaults.hand_launch_max_stall_speed_ms });
});

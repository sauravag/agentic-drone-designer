import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { OPEN_FILES_LABEL, VIEW_FAILED_TEXT } from "../viewer3d/viewerCopy";
import { LazyAircraftView } from "./LazyAircraftView";

vi.mock("../viewer3d/AircraftView", () => {
  throw new Error("Failed to fetch dynamically imported module");
});

test("a 3D chunk that cannot load says so in words and offers the Files tab", async () => {
  // React logs the caught error, and in development rethrows it for jsdom to report: keep the output clean.
  const consoleError = vi.spyOn(console, "error").mockImplementation(() => undefined);
  const silence = (event: ErrorEvent): void => event.preventDefault();
  window.addEventListener("error", silence);
  const onOpenFiles = vi.fn();
  const user = userEvent.setup();
  render(<LazyAircraftView sceneUrl="/api/runs/r/scene" missionName="M" size="tall" onOpenFiles={onOpenFiles} />);
  expect(await screen.findByRole("status")).toHaveTextContent(VIEW_FAILED_TEXT);
  await user.click(screen.getByRole("button", { name: OPEN_FILES_LABEL }));
  expect(onOpenFiles).toHaveBeenCalledTimes(1);
  window.removeEventListener("error", silence);
  consoleError.mockRestore();
});

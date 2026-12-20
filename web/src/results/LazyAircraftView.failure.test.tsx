import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { OPEN_FILES_LABEL, VIEW_CODE_FAILED_TEXT } from "../viewer3d/viewerCopy";
import { LazyAircraftView } from "./LazyAircraftView";

vi.mock("../viewer3d/AircraftView", () => {
  throw new Error("Failed to fetch dynamically imported module");
});

test("a 3D chunk that cannot load says so in words and offers the Files tab", async () => {
  const consoleError = vi.spyOn(console, "error").mockImplementation(() => undefined); // React logs caught errors
  const onOpenFiles = vi.fn();
  const user = userEvent.setup();
  render(<LazyAircraftView sceneUrl="/api/runs/r/scene" missionName="M" size="tall" onOpenFiles={onOpenFiles} />);
  expect(await screen.findByRole("alert")).toHaveTextContent(VIEW_CODE_FAILED_TEXT);
  await user.click(screen.getByRole("button", { name: OPEN_FILES_LABEL }));
  expect(onOpenFiles).toHaveBeenCalledTimes(1);
  consoleError.mockRestore();
});

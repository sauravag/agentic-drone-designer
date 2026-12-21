import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { LOADING_3D_TEXT, OPEN_FILES_LABEL, VIEW_FAILED_TEXT } from "../viewer3d/viewerCopy";
import { LazyAircraftView } from "./LazyAircraftView";

const BROKEN_URL = "/api/runs/broken/scene";

vi.mock("../viewer3d/AircraftView", () => ({
  default: ({ sceneUrl, missionName }: { sceneUrl: string; missionName: string }) => {
    if (sceneUrl === BROKEN_URL) throw new Error("render failed");
    return <p>{`The view of ${missionName}`}</p>;
  },
}));

// The lazy chunk loads once per test file: only this first test sees the fallback.
test("shows Loading the 3D view in a box of the final size while the chunk loads, then the view", async () => {
  render(<LazyAircraftView sceneUrl="/api/runs/r/scene" missionName="M" size="compact" onOpenFiles={vi.fn()} />);
  const box = screen.getByText(LOADING_3D_TEXT).closest("[aria-busy='true']");
  expect(box).toHaveClass("viewer-stage", "viewer-compact");
  expect(await screen.findByText("The view of M")).toBeInTheDocument();
  expect(screen.queryByText(LOADING_3D_TEXT)).toBeNull();
});

test("a view that fails to render says so in words, and a new scene tries again", async () => {
  // React logs the caught error, and in development rethrows it for jsdom to report: keep the output clean.
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  const silence = (event: ErrorEvent): void => event.preventDefault();
  window.addEventListener("error", silence);
  const props = { missionName: "M", size: "tall" as const, onOpenFiles: vi.fn() };
  const { rerender } = render(<LazyAircraftView sceneUrl={BROKEN_URL} {...props} />);
  expect(await screen.findByRole("status")).toHaveTextContent(VIEW_FAILED_TEXT);
  expect(screen.getByRole("button", { name: OPEN_FILES_LABEL })).toBeInTheDocument();
  rerender(<LazyAircraftView sceneUrl="/api/runs/r/scene" {...props} />);
  expect(await screen.findByText("The view of M")).toBeInTheDocument();
  expect(screen.queryByRole("status")).toBeNull();
  window.removeEventListener("error", silence);
  vi.restoreAllMocks();
});

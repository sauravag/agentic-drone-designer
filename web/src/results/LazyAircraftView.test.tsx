import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { LOADING_3D_TEXT } from "../viewer3d/viewerCopy";
import { LazyAircraftView } from "./LazyAircraftView";

vi.mock("../viewer3d/AircraftView", () => ({
  default: ({ missionName }: { missionName: string }) => <p>{`The view of ${missionName}`}</p>,
}));

test("shows Loading the 3D view while the chunk loads, then the view", async () => {
  render(<LazyAircraftView sceneUrl="/api/runs/r/scene" missionName="M" size="compact" onOpenFiles={vi.fn()} />);
  expect(screen.getByText(LOADING_3D_TEXT)).toBeInTheDocument();
  expect(await screen.findByText("The view of M")).toBeInTheDocument();
  expect(screen.queryByText(LOADING_3D_TEXT)).toBeNull();
});

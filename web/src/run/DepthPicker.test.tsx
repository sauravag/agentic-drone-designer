import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";

import { META_DOCKER, META_HOST } from "../test/fixtures";
import { DepthPicker } from "./DepthPicker";

test("unavailable depths are disabled and say why", () => {
  render(<DepthPicker depths={META_HOST.depths} value="quick" onChange={vi.fn()} />);

  expect(screen.getByRole("group", { name: "How thorough?" })).toBeInTheDocument();
  const full = screen.getByRole("radio", { name: "Full design (minutes)" });
  expect(full).toBeDisabled();
  expect(full).toHaveAccessibleDescription("Needs the Docker image: docker compose up ui");
  const quick = screen.getByRole("radio", { name: "Quick check (seconds)" });
  expect(quick).toBeEnabled();
  expect(quick).toBeChecked();
  expect(quick).not.toHaveAttribute("aria-describedby");
});

test("choosing a depth calls onChange", async () => {
  const onChange = vi.fn();
  render(<DepthPicker depths={META_DOCKER.depths} value="full" onChange={onChange} />);

  await userEvent.click(screen.getByRole("radio", { name: "Full design (minutes)" }));

  expect(onChange).toHaveBeenCalledWith("full_no_flight");
});

test("the depth can be chosen with the keyboard", async () => {
  const onChange = vi.fn();
  render(<DepthPicker depths={META_DOCKER.depths} value="full" onChange={onChange} />);

  await userEvent.tab();
  expect(screen.getByRole("radio", { name: "Full design with simulated flight (minutes)" })).toHaveFocus();
  await userEvent.keyboard("{ArrowUp}");

  expect(onChange).toHaveBeenCalledWith("full_no_flight");
});

test("no depth chosen leaves every radio unchecked", () => {
  const none = META_HOST.depths.map((d) => ({ ...d, available: false }));
  render(<DepthPicker depths={none} value={null} onChange={vi.fn()} />);
  for (const radio of screen.getAllByRole("radio")) expect(radio).not.toBeChecked();
});

test("hostile labels and hints render as text", () => {
  const depths = [{ id: "quick" as const, label: "<b>Quick</b>", available: false, hint: "<img src=x>" }];
  render(<DepthPicker depths={depths} value={null} onChange={vi.fn()} />);
  expect(screen.getByRole("radio", { name: "<b>Quick</b>" })).toHaveAccessibleDescription("<img src=x>");
  expect(document.querySelector("b, img")).toBeNull();
});

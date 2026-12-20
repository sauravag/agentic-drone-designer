import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";

import { DesignButton } from "./DesignButton";

const DESIGN = { name: "Design aircraft" };

test("Design aircraft is disabled with the reason in words", async () => {
  const onStart = vi.fn();
  const onBlocked = vi.fn();
  render(<DesignButton blocker="Fix 2 fields on the sheet first." busy={false} onStart={onStart}
    onBlocked={onBlocked} />);

  const button = screen.getByRole("button", DESIGN);
  expect(button).toHaveAttribute("aria-disabled", "true");
  expect(button).toHaveAccessibleDescription("Fix 2 fields on the sheet first.");
  expect(screen.getByText("Fix 2 fields on the sheet first.")).toBeVisible();

  // Still reachable and pressable, so the person can be taken to the problem; it never starts a run.
  await userEvent.tab();
  expect(button).toHaveFocus();
  await userEvent.keyboard("{Enter}");
  await userEvent.click(button);
  expect(onStart).not.toHaveBeenCalled();
  expect(onBlocked).toHaveBeenCalledTimes(2);
});

test("a ready button starts the run", async () => {
  const onStart = vi.fn();
  render(<DesignButton blocker={null} busy={false} onStart={onStart} />);

  const button = screen.getByRole("button", DESIGN);
  expect(button).toBeEnabled();
  expect(button).not.toHaveAttribute("aria-disabled");
  expect(button).not.toHaveAttribute("aria-describedby");
  await userEvent.click(button);

  expect(onStart).toHaveBeenCalledOnce();
});

test("while starting it reads Starting…, is aria-disabled and keeps focus", async () => {
  const onStart = vi.fn();
  const { rerender } = render(<DesignButton blocker={null} busy={false} onStart={onStart} />);
  const button = screen.getByRole("button", DESIGN);
  button.focus();

  rerender(<DesignButton blocker={null} busy onStart={onStart} />);

  expect(button).toHaveAccessibleName("Starting…");
  expect(button).toHaveAttribute("aria-disabled", "true");
  expect(button).not.toBeDisabled();
  expect(button).toHaveFocus();
  await userEvent.click(button);
  expect(onStart).not.toHaveBeenCalled();
});

test("two buttons on one page describe themselves with their own ids", () => {
  render(
    <>
      <DesignButton blocker="No depth can run on this machine." busy={false} onStart={vi.fn()} />
      <DesignButton blocker="No depth can run on this machine." busy={false} onStart={vi.fn()} />
    </>,
  );
  const ids = screen.getAllByRole("button", DESIGN).map((b) => b.getAttribute("aria-describedby"));
  expect(ids.every((id) => id !== null && document.getElementById(id) !== null)).toBe(true);
  expect(new Set(ids).size).toBe(2);
});

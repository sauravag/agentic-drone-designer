import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";

import { TechnicalLog } from "./TechnicalLog";

test("counts its lines in words: 1 line, 2 lines, and the hidden ones the same way", () => {
  const { rerender } = render(<TechnicalLog lines={[{ seq: 0, text: "a", isStepLine: false }]} dropped={1} />);
  expect(screen.getByText("Technical log (1 line)")).toBeInTheDocument();
  expect(screen.getByText("1 earlier line not shown.")).toBeInTheDocument();

  rerender(<TechnicalLog lines={[{ seq: 0, text: "a", isStepLine: false }, { seq: 1, text: "b", isStepLine: true }]} dropped={3} />);
  expect(screen.getByText("Technical log (2 lines)")).toBeInTheDocument();
  expect(screen.getByText("3 earlier lines not shown.")).toBeInTheDocument();
});

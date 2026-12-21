import { afterEach, expect, test, vi } from "vitest";
import tokensCss from "../styles/tokens.css?raw";
import { DEFAULT_VIEWER_COLORS, readViewerColors } from "./viewerEnvironment";

afterEach(() => {
  vi.restoreAllMocks();
  document.head.querySelectorAll("style").forEach((style) => style.remove());
  delete document.documentElement.dataset.theme;
});

test("reads the scene colours from the page's tokens without a warning", () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
  const style = document.createElement("style");
  style.textContent = tokensCss;
  document.head.append(style);
  document.documentElement.dataset.theme = "light";
  expect(readViewerColors().scaleBar).toBe("#c2410c");
  expect(warn).not.toHaveBeenCalled();
});

test("a missing token falls back to the default colour and warns in development", () => {
  const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
  expect(readViewerColors()).toEqual(DEFAULT_VIEWER_COLORS);
  expect(warn).toHaveBeenCalledTimes(1);
  expect(warn.mock.calls[0]?.[0]).toContain("--viewer-bg");
});

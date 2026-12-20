import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { NETWORK_ERROR_MESSAGE } from "../api/client";
import { fakeFetch, type FakeRoutes } from "../test/fakeFetch";
import { META_HOST, REFERENCES, RUN_PAGE, SCHEMA } from "../test/fixtures";
import { App } from "./App";

const BOOT_ROUTES: FakeRoutes = {
  "GET /api/meta": { status: 200, json: META_HOST },
  "GET /api/schema": { status: 200, json: SCHEMA },
  "GET /api/references": { status: 200, json: REFERENCES },
  "GET /api/runs?page=1": { status: 200, json: RUN_PAGE },
  "GET /api/jobs": { status: 200, json: { jobs: [] } },
};

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

test("shows loading, then the shell", async () => {
  fakeFetch(BOOT_ROUTES);

  render(<App />);

  const loading = screen.getByRole("status");
  expect(loading).toHaveTextContent("Loading ISR-Forge…");
  expect(loading).toHaveAttribute("aria-busy", "true");
  expect(await screen.findByRole("complementary", { name: "Mission sheet" })).toBeInTheDocument();
  expect(screen.queryByText("Loading ISR-Forge…")).not.toBeInTheDocument();
});

test("a server that is down shows a message and Try again", async () => {
  fakeFetch({});
  const user = userEvent.setup();
  render(<App />);

  expect(await screen.findByText(NETWORK_ERROR_MESSAGE)).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent(NETWORK_ERROR_MESSAGE);
  fakeFetch(BOOT_ROUTES);
  await user.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByRole("complementary", { name: "Mission sheet" })).toBeInTheDocument();
});

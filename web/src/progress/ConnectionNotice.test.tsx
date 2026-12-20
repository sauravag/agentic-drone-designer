import { render } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import { ConnectionNotice } from "./ConnectionNotice";

test("closed, live, gone and a first connect render nothing", () => {
  for (const state of [
    { kind: "closed" },
    { kind: "live" },
    { kind: "gone", status: 404, message: "x" },
    { kind: "connecting", attempt: 1 },
  ] as const) {
    const { container, unmount } = render(<ConnectionNotice state={state} onReconnect={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
    unmount();
  }
});

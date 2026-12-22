import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState, type ComponentProps } from "react";
import { expect, test, vi } from "vitest";

import { META_DOCKER, META_HOST, parseResponse } from "../test/fixtures";
import { Composer, descriptionCapText } from "./Composer";
import composerCss from "./Composer.css?raw";

const MAX_CHARS = 2000;
const BOX_LABEL = "Describe the mission";

type ComposerProps = ComponentProps<typeof Composer>;
/** Everything but the text, which the harness holds as the shell does (in the mission draft). */
type HarnessProps = Omit<ComposerProps, "text" | "onTextChange"> & { initialText?: string };

/** The composer with its text held outside it, as the shell holds it. */
function ComposerHarness({ initialText = "", ...props }: HarnessProps) {
  const [text, setText] = useState(initialText);
  return <Composer {...props} text={text} onTextChange={setText} />;
}

function harnessProps(overrides: Partial<HarnessProps>, onSend: ComposerProps["onSend"], onPreview: ComposerProps["onPreview"]) {
  return { maxChars: MAX_CHARS, llm: META_DOCKER.llm, busy: false, preview: null, previewError: null, onPreview, onSend,
    ...overrides };
}

function renderComposer(overrides: Partial<HarnessProps> = {}) {
  const onSend = vi.fn<(text: string) => Promise<boolean>>().mockResolvedValue(true);
  const onPreview = vi.fn<(text: string) => void>();
  const user = userEvent.setup();
  const view = render(<ComposerHarness {...harnessProps(overrides, onSend, onPreview)} />);
  const rerender = (next: Partial<HarnessProps>): void => {
    view.rerender(<ComposerHarness {...harnessProps({ ...overrides, ...next }, onSend, onPreview)} />);
  };
  return { onSend, onPreview, user, view, rerender, box: screen.getByLabelText(BOX_LABEL) };
}

test("Enter sends the trimmed text and clears the box on success", async () => {
  const { onSend, user, box } = renderComposer();

  await user.type(box, "  carry 1 kg for 2 h  {Enter}");

  expect(onSend).toHaveBeenCalledWith("carry 1 kg for 2 h");
  expect(box).toHaveValue("");
});

test("the Send button sends too", async () => {
  const { onSend, user, box } = renderComposer();

  await user.type(box, "carry 1 kg");
  await user.click(screen.getByRole("button", { name: "Send" }));

  expect(onSend).toHaveBeenCalledWith("carry 1 kg");
});

test("Shift+Enter adds a new line", async () => {
  const { onSend, user, box } = renderComposer();

  await user.type(box, "line one{Shift>}{Enter}{/Shift}line two");

  expect(onSend).not.toHaveBeenCalled();
  expect(box).toHaveValue("line one\nline two");
});

test("a failed send keeps the text", async () => {
  const onSend = vi.fn<(text: string) => Promise<boolean>>().mockResolvedValue(false);
  const { user, box } = renderComposer({ onSend });

  await user.type(box, "carry 1 kg{Enter}");

  expect(onSend).toHaveBeenCalledWith("carry 1 kg");
  expect(box).toHaveValue("carry 1 kg");
});

test("Send and Preview are disabled for blank text", async () => {
  const { onSend, user, box } = renderComposer();

  await user.type(box, "   {Enter}");

  expect(onSend).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Preview" })).toBeDisabled();
});

test("a busy composer does not send", async () => {
  const { onSend, user, box } = renderComposer({ busy: true });

  await user.type(box, "carry 1 kg{Enter}");

  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  expect(onSend).not.toHaveBeenCalled();
});

test("no LLM: the box is disabled with the reason and the README pointer", () => {
  renderComposer({ llm: META_HOST.llm });

  expect(screen.getByLabelText(BOX_LABEL)).toBeDisabled();
  expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Preview" })).toBeDisabled();
  expect(screen.getByText("No LLM key is set. See “Choosing the LLM” in the README.")).toBeInTheDocument();
});

test("no LLM and no stated problem: a default reason", () => {
  renderComposer({ llm: { available: false, label: null, problem: null } });

  expect(screen.getByText("No LLM is configured. See “Choosing the LLM” in the README.")).toBeInTheDocument();
});

test("caps the description at the schema limit and counts characters", async () => {
  const { user, box } = renderComposer();

  fireEvent.change(box, { target: { value: "a".repeat(MAX_CHARS + 5) } });
  expect(box).toHaveValue("a".repeat(MAX_CHARS));
  expect(screen.getByText(`${MAX_CHARS} / ${MAX_CHARS}`)).toBeInTheDocument();
  fireEvent.change(box, { target: { value: "" } });
  expect(box).toHaveAttribute(
    "placeholder",
    "Describe the mission, e.g. carry 1 kg for 2 hours, 15 km out, runway take-off…",
  );
  expect(screen.getByText(`0 / ${MAX_CHARS}`)).toBeInTheDocument();
  await user.type(box, "abc");
  expect(screen.getByText(`3 / ${MAX_CHARS}`)).toBeInTheDocument();
});

test("an emoji counts as one character, and the cap never splits one", () => {
  const { box } = renderComposer({ maxChars: 3 });

  fireEvent.change(box, { target: { value: "a😀" } });
  expect(screen.getByText("2 / 3")).toBeInTheDocument();

  fireEvent.change(box, { target: { value: "😀😀😀😀" } });
  expect(box).toHaveValue("😀😀😀");
  expect(screen.getByText("3 / 3")).toBeInTheDocument();
});

test("Preview shows what would be filled without sending", async () => {
  const { onSend, onPreview, user, box, rerender } = renderComposer();
  await user.type(box, " endurance 6 h ");
  await user.click(screen.getByRole("button", { name: "Preview" }));
  expect(onPreview).toHaveBeenCalledWith("endurance 6 h");
  expect(onSend).not.toHaveBeenCalled();

  const response = parseResponse({ chips: [{ field: "endurance_hours", label: "Endurance (h)", text: "6" }] });
  rerender({ preview: { text: "endurance 6 h", response } });
  expect(screen.getByText("Preview:")).toBeInTheDocument();
  expect(screen.getByText("Endurance (h): 6")).toBeInTheDocument();
  expect(screen.getByText("Send to fill the sheet.")).toBeInTheDocument();
  expect(onSend).not.toHaveBeenCalled();

  await user.type(box, " more");
  expect(screen.queryByText("Preview:")).toBeNull();
  expect(screen.queryByText("Send to fill the sheet.")).toBeNull();
});

test("a preview of other text is not shown", () => {
  const response = parseResponse({ chips: [{ field: "endurance_hours", label: "Endurance (h)", text: "6" }] });
  renderComposer({ preview: { text: "something else", response } });

  expect(screen.queryByText("Endurance (h): 6")).toBeNull();
  expect(screen.queryByText("Send to fill the sheet.")).toBeNull();
});

test("a preview error shows as a status line while the box holds the text it was for", async () => {
  const { user, box } = renderComposer({ initialText: "six hours", previewError: { text: "six hours", message: "The LLM call failed." } });

  expect(screen.getByRole("status")).toHaveTextContent("The LLM call failed.");
  await user.type(box, " more");
  expect(screen.getByRole("status")).toBeEmptyDOMElement();
});

test("a preview error for other text is not shown", () => {
  renderComposer({ initialText: "six hours", previewError: { text: "something else", message: "The LLM call failed." } });

  expect(screen.queryByText("The LLM call failed.")).toBeNull();
});

test("the box shows the text it is given, and a successful send asks for it to be cleared", async () => {
  const { onSend, user, box } = renderComposer({ initialText: "kept from before" });
  expect(box).toHaveValue("kept from before");

  await user.type(box, "{Enter}");

  expect(onSend).toHaveBeenCalledWith("kept from before");
  expect(box).toHaveValue("");
});

test("chip text renders literally, never as HTML", () => {
  const response = parseResponse({ chips: [{ field: "x", label: "<b>L</b>", text: "<img src=x>" }] });
  const { view, box } = renderComposer({ preview: { text: "hostile", response } });
  fireEvent.change(box, { target: { value: "hostile" } });

  expect(screen.getByText("<b>L</b>: <img src=x>")).toBeInTheDocument();
  expect(view.container.querySelector("img, b")).toBeNull();
});

test("a locked composer shows its one-line reason instead of the LLM note", () => {
  const { box } = renderComposer({ llm: META_HOST.llm, lockedReason: "A design is running." });

  expect(box).toBeDisabled();
  expect(box).toHaveAccessibleDescription(`0 / ${MAX_CHARS} A design is running.`);
  expect(screen.queryByText(/No LLM key is set/)).not.toBeInTheDocument();
});

test("with no LLM the box is described by the note that says why", () => {
  const { box } = renderComposer({ llm: META_HOST.llm });

  expect(box).toHaveAccessibleDescription(new RegExp(`^0 / ${MAX_CHARS} No LLM key is set\\.`));
});

test("the box is described by its count, and the note follows when there is one", () => {
  const { box } = renderComposer();
  expect(box).toHaveAccessibleDescription(`0 / ${MAX_CHARS}`);
});

test("reaching the cap is said once in the one status region, and clears below it", async () => {
  const { user, box } = renderComposer({ maxChars: 10 });

  await user.type(box, "abcdefghijkl");

  expect(box).toHaveValue("abcdefghij");
  expect(screen.getAllByRole("status")).toHaveLength(1);
  expect(screen.getByRole("status")).toHaveTextContent(descriptionCapText(10));
  expect(descriptionCapText(10)).toBe("Descriptions stop at 10 characters.");

  await user.type(box, "{Backspace}");
  expect(screen.getByRole("status")).toBeEmptyDOMElement();
});

test("a preview error is said before the cap", () => {
  renderComposer({ maxChars: 3, initialText: "abc", previewError: { text: "abc", message: "The LLM call failed." } });
  expect(screen.getByRole("status")).toHaveTextContent("The LLM call failed.");
});

test("the empty status region takes back exactly the form's gap, from one shared value", () => {
  expect(composerCss).toMatch(/\.composer\s*{[^}]*--composer-gap:\s*8px;[^}]*gap:\s*var\(--composer-gap\)/);
  expect(composerCss).toMatch(/\.composer-status:empty\s*{[^}]*margin-top:\s*calc\(-1 \* var\(--composer-gap\)\)/);
});

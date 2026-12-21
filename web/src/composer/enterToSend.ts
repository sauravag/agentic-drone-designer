import type { KeyboardEvent } from "react";

/**
 * The text boxes' key rule, shared by the mission composer and the design chat: Enter sends, Shift+Enter adds a line,
 * and an Enter that confirms an IME composition is left to the IME.
 */
export function enterToSend(event: KeyboardEvent<HTMLTextAreaElement>, submit: () => void): void {
  if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
  event.preventDefault();
  submit();
}

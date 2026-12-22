/**
 * The design chat's words. The first four mirror Streamlit's `src/ui/chat_text.py` and are pinned to it by
 * `tests/test_web_chat_constants.py`, so the two UIs cannot drift apart silently.
 */
import { LLM_DOCS_POINTER } from "../composer/llmCopy";
import { capReachedText } from "../composer/textCap";

export const CHAT_HEADING = "Design chat";
export const CHAT_PLACEHOLDER = "Ask about this design, e.g. what would close it while staying electric?";
export const CHAT_SENDING = "Checking what-ifs with sizing + catalog…";
export const CHAT_NO_LLM = "The design chat needs an LLM";

export const CHAT_BOX_LABEL = "Ask about this design";
export const WHAT_IFS_CAPTION = "What-ifs checked";
/** Under a proposal until 5b adds "Review this change". */
export const REVIEW_LATER = "Reviewing and re-running a proposed change comes in a later version.";

/** Why the box is off when no LLM is configured, and where to read how to set one. */
export function noLlmText(): string {
  return `${CHAT_NO_LLM}. ${LLM_DOCS_POINTER}`;
}

/** The what-if table's scroll region, named per answer so each region is told apart. */
export function whatIfsRegionLabel(answerNumber: number): string {
  return `${WHAT_IFS_CAPTION} for answer ${answerNumber}`;
}

/** Said once when the question reaches the cap. */
export function chatCapText(maxChars: number): string {
  return capReachedText("Questions", maxChars);
}

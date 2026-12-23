/**
 * The words of the options, the explore and "Edit and re-run". Those that mirror `src/ui/option_text.py` and
 * `src/ui/edit_change.py` are pinned to them by `tests/test_web_rerun_constants.py`; every option's own text is the
 * server's.
 */
import { countOf } from "../format/text";

export const EXPLORE_LABEL = "Explore alternatives";
export const EXPLORE_HELP = "What would make this design lighter (sizing + catalog checks, no full run)";
export const EXPLORE_BUSY_TEXT = "Checking alternatives with sizing + catalog…";
export const ALTERNATIVES_HEADING = "Alternatives";
export const SELECT_LABEL = "Select";
export const EDIT_LABEL = "Edit and re-run";

export const OPTIONS_REGION = "Options";
export const FOLLOW_UPS_LABEL = "Follow-ups";

/** Said for the cards the page could not read, so that fewer options never show silently. */
export function droppedCardsText(count: number): string {
  return `${countOf(count, "option")} couldn't be shown.`;
}

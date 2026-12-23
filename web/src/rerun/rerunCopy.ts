/**
 * The words of the re-run screen. Those that mirror `src/ui/edit_change.py` are pinned to it by
 * `tests/test_web_rerun_constants.py`; the caption, the rows and every refusal are the server's.
 */
import { nameOrUntitled } from "../format/text";

export const REVIEW_HEADING = "Review the change";
export const RERUN_LABEL = "Re-run";
export const CANCEL_LABEL = "Cancel";
export const RERUN_NOT_STARTED = "Re-run not started";

export const REVIEW_LABEL = "Review changes";
export const EDIT_VALUES_LABEL = "Edit the values";
export const EDIT_POINTER =
  "Change any value in the mission sheet, then review the changes. Nothing runs until you press Re-run.";
export const PROBLEMS_HEADING = "Fix these first";
export const KNOBS_TITLE = "Solver settings";
export const CHANGES_CAPTION = "What changes";
export const REVIEWING_TEXT = "Reviewing the changes…";
export const STARTING_TEXT = "Starting the re-run…";
export const REVIEW_BUSY_LABEL = "Reviewing…";
export const RERUN_BUSY_LABEL = "Starting…";
export const CHANGED_SINCE_REVIEW = "The sheet changed, so that review no longer applies. Review the changes again.";

export const editHeading = (missionName: string): string => `Edit and re-run: ${nameOrUntitled(missionName)}`;
export const depthLine = (depth: string): string => `How thorough: ${depth}`;
export const notStartedText = (message: string): string => `${RERUN_NOT_STARTED}: ${message}`;
export const knobsBlocker = (fields: string): string => `Fix ${fields} under ${KNOBS_TITLE} first.`;

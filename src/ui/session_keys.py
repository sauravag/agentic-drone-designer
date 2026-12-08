"""The session-state keys more than one UI module reads or writes. One owner, so no module imports another just to
reach a key (design_loop imports edit_panel and review_widgets, which need these keys too)."""

from typing import Final

RUNS_KEY: Final[str] = "runs"  # the session's AgentRunViews, newest last
LAST_RUN_KEY: Final[str] = "last_run"  # the AgentRunView shown in the results area
PENDING_KEY: Final[str] = "pending_change"  # (ChangeSet, source) the review / edit panel shows, or None
PRESET_KEY: Final[str] = "preset"  # the example picker
RERUN_KEY: Final[str] = "rerun"  # the review / edit panel's Re-run button (True in the pass it was pressed)

import { useId } from "react";
import { DOWNLOADING_TEXT, type DownloadState } from "./download";
import type { Downloads } from "./useDownloads";

interface Props {
  label: string;
  state: DownloadState;
  onClick: () => void;
}

/**
 * A button plus the words for its state. While it runs it is aria-disabled (not disabled), so focus stays put and
 * the state text is read as its description; `start` ignores repeat clicks.
 */
export function DownloadButton({ label, state, onClick }: Props) {
  const stateId = useId();
  const isBusy = state.kind === "downloading";
  const stateText = state.kind === "downloading" ? DOWNLOADING_TEXT : state.kind === "failed" ? state.message : null;
  return (
    <>
      <button type="button" className="button" onClick={onClick} aria-disabled={isBusy ? "true" : undefined}
        aria-describedby={stateText === null ? undefined : stateId}>{label}</button>
      {stateText !== null && (
        <>
          <span aria-hidden="true"> — </span>
          <span id={stateId} className={state.kind === "failed" ? "download-state download-failed" : "download-state"}>
            {stateText}
          </span>
        </>
      )}
    </>
  );
}

/** One polite live region for the latest failure; its words are the visible ones. */
export function SpokenStatus({ downloads }: { downloads: Downloads }) {
  return <p role="status" className="visually-hidden">{downloads.spoken}</p>;
}

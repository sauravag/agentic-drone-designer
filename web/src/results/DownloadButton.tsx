import type { DownloadState } from "./download";
import { DOWNLOADING_TEXT } from "./download";

interface Props {
  label: string;
  state: DownloadState;
  onClick: () => void;
}

/** A button plus the words for its state: disabled and "Downloading…" while it runs, the failure after. */
export function DownloadButton({ label, state, onClick }: Props) {
  return (
    <>
      <button type="button" onClick={onClick} disabled={state.kind === "downloading"}>{label}</button>
      {state.kind === "downloading" && <span className="download-state">{DOWNLOADING_TEXT}</span>}
      {state.kind === "failed" && <span className="download-state download-failed">{state.message}</span>}
    </>
  );
}

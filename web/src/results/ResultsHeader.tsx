/** The results' heading with what can be done with the whole run, and where the run came from. */
import type { RefObject } from "react";

import type { RunDetail } from "../api/types";
import { BACK_TO_SHEET } from "../progress/RunEnded";
import { OpenRerunButton } from "../rerun/OpenRerunButton";
import type { OpenRerun } from "../rerun/useOpenRerun";
import { ARCHIVE_LABEL } from "./download";
import { DownloadButton } from "./DownloadButton";
import { EDIT_LABEL } from "./optionsCopy";
import type { Downloads } from "./useDownloads";

interface ResultsHeaderProps {
  heading: string;
  headingId: string;
  headingRef: RefObject<HTMLHeadingElement>;
  /** Null until the run has loaded: then only Back is offered. */
  detail: RunDetail | null;
  downloads: Downloads;
  rerun: OpenRerun;
  onBackToSheet: () => void;
}

function ArchiveButton({ detail, downloads }: { detail: RunDetail; downloads: Downloads }) {
  const url = detail.archive_url;
  if (url === null) return null;
  return (
    <DownloadButton label={ARCHIVE_LABEL} state={downloads.stateOf(url)}
      onClick={() => { downloads.start(url, `${detail.run_id}.zip`); }} />
  );
}

export function ResultsHeader(props: ResultsHeaderProps) {
  const { heading, headingId, headingRef, detail, downloads, rerun, onBackToSheet } = props;
  return (
    <>
      <header className="results-header">
        <h2 id={headingId} ref={headingRef} tabIndex={-1}>{heading}</h2>
        <div className="results-actions">
          {detail !== null && <OpenRerunButton rerun={rerun} source="manual" change={null} label={EDIT_LABEL} />}
          {detail !== null && <ArchiveButton detail={detail} downloads={downloads} />}
          <button type="button" className="button" onClick={onBackToSheet}>{BACK_TO_SHEET}</button>
        </div>
      </header>
      {detail !== null && detail.lineage !== null && <p className="results-lineage">{detail.lineage.text}</p>}
    </>
  );
}

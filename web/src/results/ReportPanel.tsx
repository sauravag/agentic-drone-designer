import type { RunDetail } from "../api/types";
import { NO_REPORT_TEXT } from "./download";
import { DownloadButton, SpokenStatus } from "./DownloadButton";
import { ReportView } from "./ReportView";
import { useDownloads } from "./useDownloads";

const REPORT_FILES = ["design_report.md", "design_report.pdf"] as const;

export function ReportPanel({ detail }: { detail: RunDetail }) {
  const downloads = useDownloads();
  const offered = REPORT_FILES.flatMap((path) => detail.files.filter((f) => f.path === path));
  if (detail.report_markdown === null && offered.length === 0) {
    return <p>{NO_REPORT_TEXT}</p>;
  }
  return (
    <div className="overview">
      {offered.length > 0 && (
        <p>
          {offered.map((file) => (
            <DownloadButton key={file.path} label={`Download ${file.name}`} state={downloads.stateOf(file.url)}
              onClick={() => { downloads.start(file.url, file.name); }} />
          ))}
        </p>
      )}
      {detail.report_markdown === null ? <p>{NO_REPORT_TEXT}</p> : <ReportView markdown={detail.report_markdown} />}
      <SpokenStatus downloads={downloads} />
    </div>
  );
}

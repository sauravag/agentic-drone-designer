import type { RunDetail, RunFileLink } from "../api/types";
import { ARCHIVE_LABEL, NO_FILES_TEXT } from "./download";
import { DownloadButton } from "./DownloadButton";
import { useDownloads, type Downloads } from "./useDownloads";

/** First match wins; the last entry catches everything else. */
export const FILE_GROUPS: readonly { prefix: string; title: string }[] = [
  { prefix: "kit/", title: "Laser-cut kit" },
  { prefix: "electrical/", title: "Electrical" },
  { prefix: "", title: "Run folder" },
];
const SPOKEN_PREFIX = "Download problem. ";
const RUN_FOLDER_TITLE = "Run folder";

function groupTitle(file: RunFileLink): string {
  return FILE_GROUPS.find((g) => g.prefix !== "" && file.path.startsWith(g.prefix))?.title ?? RUN_FOLDER_TITLE;
}

/** Only non-empty groups, run folder first. */
function groupFiles(files: readonly RunFileLink[]): { title: string; files: RunFileLink[] }[] {
  const order = [RUN_FOLDER_TITLE, ...FILE_GROUPS.map((g) => g.title).filter((t) => t !== RUN_FOLDER_TITLE)];
  return order
    .map((title) => ({ title, files: files.filter((f) => groupTitle(f) === title) }))
    .filter((group) => group.files.length > 0);
}

export function SpokenStatus({ downloads }: { downloads: Downloads }) {
  // The prefix keeps the announcement distinct from the visible failure text beside the button.
  return (
    <p role="status" className="visually-hidden">
      {downloads.spoken === "" ? "" : `${SPOKEN_PREFIX}${downloads.spoken}`}
    </p>
  );
}

export function FilesPanel({ detail }: { detail: RunDetail }) {
  const downloads = useDownloads();
  const { archive_url: archiveUrl, files } = detail;
  const hasNothing = files.length === 0 && archiveUrl === null;
  return (
    <div className="overview files-panel">
      {archiveUrl !== null && (
        <p>
          <DownloadButton label={ARCHIVE_LABEL} state={downloads.stateOf(archiveUrl)}
            onClick={() => { downloads.start(archiveUrl, `${detail.run_id}.zip`); }} />
        </p>
      )}
      {hasNothing && <p>{NO_FILES_TEXT}</p>}
      {groupFiles(files).map((group) => (
        <section key={group.title} className="overview-panel">
          <h3>{group.title}</h3>
          <ul className="file-list">
            {group.files.map((file) => (
              <li key={file.path}>
                <DownloadButton label={`Download ${file.name}`} state={downloads.stateOf(file.url)}
                  onClick={() => { downloads.start(file.url, file.name); }} />
                {file.size_text !== null && <span className="file-size">{file.size_text}</span>}
              </li>
            ))}
          </ul>
        </section>
      ))}
      <SpokenStatus downloads={downloads} />
    </div>
  );
}

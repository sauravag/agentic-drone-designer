import type { RunDetail, RunFileLink } from "../api/types";
import { ARCHIVE_LABEL, NO_FILES_TEXT } from "./download";
import { DownloadButton } from "./DownloadButton";
import type { Downloads } from "./useDownloads";

const RUN_FOLDER_TITLE = "Run folder";
/** A file under one of these prefixes is listed in that group; every other file is in the run folder. */
export const FILE_GROUPS: readonly { prefix: string; title: string }[] = [
  { prefix: "kit/", title: "Laser-cut kit" },
  { prefix: "electrical/", title: "Electrical" },
];

function groupTitle(file: RunFileLink): string {
  return FILE_GROUPS.find((g) => file.path.startsWith(g.prefix))?.title ?? RUN_FOLDER_TITLE;
}

/** Only non-empty groups, run folder first. */
function groupFiles(files: readonly RunFileLink[]): { title: string; files: RunFileLink[] }[] {
  const titles = [RUN_FOLDER_TITLE, ...FILE_GROUPS.map((g) => g.title)];
  return titles
    .map((title) => ({ title, files: files.filter((f) => groupTitle(f) === title) }))
    .filter((group) => group.files.length > 0);
}

/** `downloads` is the results screen's own, so a download outlives a tab switch and is spoken by its status. */
export function FilesPanel({ detail, downloads }: { detail: RunDetail; downloads: Downloads }) {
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
                {file.size_text !== null && <span className="file-size"> · {file.size_text}</span>}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

/** Saving a file from the API without leaving the page: fetch it, so a failure can be said in words. */
import { errorFromResponse, readJson, send } from "../api/client";

export const ARCHIVE_LABEL = "Download all files (.zip)";
export const DOWNLOADING_TEXT = "Downloading…";
export const NO_FILES_TEXT = "This run has no files to download.";
export const NO_REPORT_TEXT = "No report is available for this run.";

export type DownloadState =
  | { kind: "idle" }
  | { kind: "downloading" }
  | { kind: "failed"; message: string };

/** Fetches `url` and saves the body as `fileName` (never a name the server suggests). A non-2xx answer throws its error envelope's words and saves nothing. */
export async function downloadFile(url: string, fileName: string, signal?: AbortSignal): Promise<void> {
  const response = await send(url, { credentials: "same-origin", cache: "no-store", signal });
  if (!response.ok) {
    throw errorFromResponse(response.status, await readJson(response));
  }
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = fileName;
    anchor.click();
  } finally {
    // Deferred so the browser has taken the blob before it is released.
    setTimeout(() => { URL.revokeObjectURL(objectUrl); }, 0);
  }
}

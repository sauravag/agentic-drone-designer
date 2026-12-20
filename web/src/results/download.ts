/** Saving a file from the API without leaving the page: fetch it, so a failure can be said in words. */
import { ApiRequestError, errorFromResponse, NETWORK_ERROR_MESSAGE, readJson } from "../api/client";

export const ARCHIVE_LABEL = "Download all files (.zip)";
export const DOWNLOADING_TEXT = "Downloading…";
export const NO_FILES_TEXT = "This run has no files to download.";
export const NO_REPORT_TEXT = "No report is available for this run.";

export type DownloadState =
  | { kind: "idle" }
  | { kind: "downloading" }
  | { kind: "failed"; message: string };

const FILENAME_PATTERN = /filename\s*=\s*(?:"([^"]*)"|([^;\s]+))/i;
// Control characters, path separators: a server name with either is never used as a save name.
// eslint-disable-next-line no-control-regex
const UNSAFE_NAME = /[\u0000-\u001f\u007f/\\]/;
const MAX_NAME_LENGTH = 200;

/** The name from Content-Disposition when it is plain and safe, else null. */
export function safeServerName(header: string | null): string | null {
  const match = header === null ? null : FILENAME_PATTERN.exec(header);
  const name = (match?.[1] ?? match?.[2] ?? "").trim();
  const isSafe = name !== "" && name !== "." && name !== ".." && name.length <= MAX_NAME_LENGTH
    && !UNSAFE_NAME.test(name);
  return isSafe ? name : null;
}

function isAbortError(error: unknown): boolean {
  return typeof error === "object" && error !== null && (error as { name?: unknown }).name === "AbortError";
}

async function fetchFile(url: string, signal?: AbortSignal): Promise<Response> {
  try {
    return await fetch(url, { credentials: "same-origin", cache: "no-store", signal });
  } catch (error: unknown) {
    if (isAbortError(error)) throw error;
    throw new ApiRequestError(0, "network", NETWORK_ERROR_MESSAGE);
  }
}

/** Fetches `url` and saves the body as `fileName`. A non-2xx answer throws its error envelope's words and saves nothing. */
export async function downloadFile(url: string, fileName: string, signal?: AbortSignal): Promise<void> {
  const response = await fetchFile(url, signal);
  if (!response.ok) {
    throw errorFromResponse(response.status, await readJson(response));
  }
  const blob = await response.blob();
  const saveName = safeServerName(response.headers.get("Content-Disposition")) ?? fileName;
  const objectUrl = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = saveName;
    anchor.click();
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

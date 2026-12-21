import type { ReactNode } from "react";
import { SpokenStatus } from "../results/DownloadButton";
import { type Downloads, useDownloads } from "../results/useDownloads";

/** A panel under test with its own downloads and status region, as ResultsScreen gives it in the app. */
export function WithDownloads({ children }: { children: (downloads: Downloads) => ReactNode }) {
  const downloads = useDownloads();
  return (
    <>
      {children(downloads)}
      <SpokenStatus downloads={downloads} />
    </>
  );
}

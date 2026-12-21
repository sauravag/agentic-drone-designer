/**
 * The 3D view's frame, without three.js: the loading box at the view's final size and the failure box. Shared by the
 * view and by `results/LazyAircraftView`, whose fallback and error boundary run before the viewer's chunk exists.
 */
import { LOADING_3D_TEXT, OPEN_FILES_LABEL, TRY_AGAIN_LABEL } from "./viewerCopy";
import "./ViewerFrame.css";

export type ViewerSize = "compact" | "tall";

/** Loading: busy, not announced, and the size the stage will have, so nothing shifts when it arrives. */
export function ViewerBusy({ size }: { size: ViewerSize }) {
  return (
    <div className={`viewer-stage viewer-${size} viewer-busy`} aria-busy="true">
      <p>{LOADING_3D_TEXT}</p>
    </div>
  );
}

interface ViewerFailureProps {
  message: string;
  onOpenFiles: () => void;
  /** Offers Try again when given. */
  onRetry?: () => void;
}

/**
 * A failure in words with the way to the Files tab (viewer.html and the STEP files). A polite status, not an alert:
 * it never cuts into the outcome heading, and a remount with the same words is not shouted again.
 */
export function ViewerFailure({ message, onOpenFiles, onRetry }: ViewerFailureProps) {
  return (
    <div className="viewer-failure">
      <p role="status">{message}</p>
      <div className="viewer-actions">
        {onRetry && <button type="button" onClick={onRetry}>{TRY_AGAIN_LABEL}</button>}
        <button type="button" onClick={onOpenFiles}>{OPEN_FILES_LABEL}</button>
      </div>
    </div>
  );
}

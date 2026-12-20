/**
 * The only way from the results to the 3D view: a lazy chunk, so three.js never weighs on the main bundle. While the
 * chunk loads it says so; if the chunk cannot load (offline, a stale deploy), it says that in words and offers the
 * Files tab instead of taking the page down.
 */
import { Component, lazy, type ReactNode, Suspense } from "react";
import type { AircraftViewProps } from "../viewer3d/AircraftView";
import { LOADING_3D_TEXT, OPEN_FILES_LABEL, VIEW_CODE_FAILED_TEXT } from "../viewer3d/viewerCopy";

const AircraftView = lazy(() => import("../viewer3d/AircraftView"));

interface BoundaryProps {
  onOpenFiles: () => void;
  children: ReactNode;
}

class ViewCodeBoundary extends Component<BoundaryProps, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="viewer-failure">
        <p role="alert">{VIEW_CODE_FAILED_TEXT}</p>
        <div>
          <button type="button" onClick={this.props.onOpenFiles}>{OPEN_FILES_LABEL}</button>
        </div>
      </div>
    );
  }
}

export function LazyAircraftView(props: AircraftViewProps) {
  return (
    <ViewCodeBoundary onOpenFiles={props.onOpenFiles}>
      <Suspense fallback={<p>{LOADING_3D_TEXT}</p>}>
        <AircraftView {...props} />
      </Suspense>
    </ViewCodeBoundary>
  );
}

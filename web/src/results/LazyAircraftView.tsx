/**
 * The only way from the results to the 3D view: a lazy chunk, so three.js never weighs on the main bundle. While the
 * chunk loads it shows the view's busy box at its final size; if the chunk cannot load or the view fails to render, it
 * says so in words and offers the Files tab instead of taking the page down. A new scene gets a fresh try.
 */
import { Component, lazy, type ReactNode, Suspense } from "react";
import type { AircraftViewProps } from "../viewer3d/AircraftView";
import { VIEW_FAILED_TEXT } from "../viewer3d/viewerCopy";
import { ViewerBusy, ViewerFailure } from "../viewer3d/ViewerFrame";

const AircraftView = lazy(() => import("../viewer3d/AircraftView"));

interface BoundaryProps {
  onOpenFiles: () => void;
  children: ReactNode;
}

class ViewBoundary extends Component<BoundaryProps, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return <ViewerFailure message={VIEW_FAILED_TEXT} onOpenFiles={this.props.onOpenFiles} />;
  }
}

export function LazyAircraftView(props: AircraftViewProps) {
  // Keyed by the scene: a different scene starts with a fresh boundary instead of the last one's failure.
  return (
    <ViewBoundary key={props.sceneUrl} onOpenFiles={props.onOpenFiles}>
      <Suspense fallback={<ViewerBusy size={props.size} />}>
        <AircraftView {...props} />
      </Suspense>
    </ViewBoundary>
  );
}

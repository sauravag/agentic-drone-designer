/** Every sentence the 3D view shows of its own. Numbers and part names are the server's; these are the page's words. */
import { nameOrUntitled } from "../format/text";

export const LOADING_3D_TEXT = "Loading the 3D view…";
export const NO_WEBGL_TEXT = "This browser cannot show the 3D view (WebGL is off or unavailable). "
  + "viewer.html and the STEP files are in the Files tab.";
export const SCENE_FAILED_PREFIX = "The 3D view could not load:";
export const OPEN_FILES_LABEL = "Open the Files tab";
export const KEY_HELP = "Arrow keys rotate, + and − zoom, Home resets the view.";
export const SITL_FAILED_BADGE = "Simulated flight: failed";
export const CONTEXT_LOST_TEXT = "The 3D view stopped because the browser lost its graphics context. "
  + "Reload the page to show it again.";
export const TRY_AGAIN_LABEL = "Try again";
/** The compact (Overview) view folds its camera moves and replay under this. */
export const MORE_VIEW_CONTROLS = "More view controls";
/** The 3D view's code could not be fetched, or it failed while drawing the page: true for either. */
export const VIEW_FAILED_TEXT = "The 3D view could not be shown. viewer.html and the STEP files are in the Files tab.";

/** The 3D stage's accessible name. */
export function viewerLabel(name: string): string {
  return `3D model: ${nameOrUntitled(name)}`;
}

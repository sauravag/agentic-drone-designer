/** Why the 3D view cannot show, in words, and whether trying again might help. */
import { ApiRequestError, readableMessage } from "../api/client";
import { WebGLUnavailableError } from "./sceneEngine";
import { NO_WEBGL_TEXT, SCENE_FAILED_PREFIX } from "./viewerCopy";

export interface ViewFailure {
  message: string;
  canRetry: boolean;
}

/** Answers that trying again cannot fix: no model, or one too large to draw. Only the Files tab helps. */
const FILES_ONLY_CODES: ReadonlySet<string> = new Set(["not_found", "too_large"]);

function prefixed(error: unknown): ViewFailure {
  return { message: `${SCENE_FAILED_PREFIX} ${readableMessage(error)}`, canRetry: true };
}

/** A failed scene load: the server's own sentence, with Try again only when it might help. */
export function loadFailure(error: unknown): ViewFailure {
  if (error instanceof ApiRequestError && FILES_ONLY_CODES.has(error.code)) {
    return { message: error.message, canRetry: false };
  }
  return prefixed(error);
}

/** An engine that could not start: no WebGL says so plainly; anything else is a load failure. */
export function engineFailure(error: unknown): ViewFailure {
  if (error instanceof WebGLUnavailableError) return { message: NO_WEBGL_TEXT, canRetry: false };
  return prefixed(error);
}

import { expect, test, vi } from "vitest";
import { ApiRequestError } from "../api/client";
import { engineFailure, loadFailure } from "./viewFailure";
import { WebGLUnavailableError } from "./sceneEngine";
import { NO_WEBGL_TEXT, SCENE_FAILED_PREFIX } from "./viewerCopy";

test("no model or one too large offers only the Files tab, in the server's words", () => {
  expect(loadFailure(new ApiRequestError(404, "not_found", "This run has no 3D model.")))
    .toEqual({ message: "This run has no 3D model.", canRetry: false });
  expect(loadFailure(new ApiRequestError(0, "too_large", "Too many triangles.")))
    .toEqual({ message: "Too many triangles.", canRetry: false });
});

test("any other load failure is prefixed and can be tried again", () => {
  expect(loadFailure(new ApiRequestError(409, "busy", "Still writing.")))
    .toEqual({ message: `${SCENE_FAILED_PREFIX} Still writing.`, canRetry: true });
});

test("an engine that cannot start says why", () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined); // readableMessage logs a non-API error
  expect(engineFailure(new WebGLUnavailableError(new Error("x")))).toEqual({ message: NO_WEBGL_TEXT, canRetry: false });
  expect(engineFailure(new Error("bug")).canRetry).toBe(true);
  vi.restoreAllMocks();
});

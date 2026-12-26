/** The uploaded drawing as pictures: /drawings/{id}/preview. */

import { request, requestBlob } from "./request";
import type { components } from "./schema";

export type Preview = components["schemas"]["PreviewOut"];

export function getPreview(drawingId: string): Promise<Preview> {
  return request(`/drawings/${drawingId}/preview`);
}

/** One page, counted from 1. */
export function getPreviewPage(drawingId: string, page: number): Promise<Blob> {
  return requestBlob(`/drawings/${drawingId}/preview/pages/${page}`);
}

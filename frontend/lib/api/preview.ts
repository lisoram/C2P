/** The uploaded drawing as pictures: /drawings/{id}/preview. */

import { request, requestBlob } from "./request";
import type { components } from "./schema";

export type Preview = components["schemas"]["PreviewOut"];

export function getPreview(drawingId: string): Promise<Preview> {
  return request(`/drawings/${drawingId}/preview`);
}

/** A part of a page as fractions of it, measured from the top left corner. */
export type Region = { x: number; y: number; w: number; h: number };

/** The server draws no picture with a longer side, nor finer than this (services/preview.py). */
export const MAX_SIDE_PX = 2400;
export const MAX_DPI = 1200;

/** One page, counted from 1. For a PDF: how wide to draw it, and only which part. */
export function getPreviewPage(
  drawingId: string,
  page: number,
  { region, width, signal }: { region?: Region; width?: number; signal?: AbortSignal } = {},
): Promise<Blob> {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(region ?? {})) query.set(name, value.toFixed(5));
  if (width) query.set("width", String(width));
  return requestBlob(`/drawings/${drawingId}/preview/pages/${page}?${query}`, { signal });
}

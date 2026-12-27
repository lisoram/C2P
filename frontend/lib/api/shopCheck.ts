/**
 * The shop check: the user checked their tools and machines for the drawing's newest part model
 * before planning (GET / POST /drawings/{id}/shop-check). A screen rule of the step lock.
 */

import { json, request } from "./request";
import type { components } from "./schema";

export type ShopCheck = components["schemas"]["ShopCheckOut"];

export function getShopCheck(drawingId: string): Promise<ShopCheck> {
  return request(`/drawings/${encodeURIComponent(drawingId)}/shop-check`);
}

/** 409 PART_MODEL_NOT_LATEST (a newer version was made meanwhile), PART_MODEL_NOT_CONFIRMED, SHOP_EMPTY. */
export function saveShopCheck(drawingId: string, partModelVersion: number): Promise<ShopCheck> {
  return request(`/drawings/${encodeURIComponent(drawingId)}/shop-check`, json("POST", { part_model_version: partModelVersion }));
}

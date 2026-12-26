/**
 * Module 2.5 (part model): every call the part-model review screen makes. Interim UI, kept
 * separate from lib/api.ts (like lib/api/shop.ts) so it can be replaced without touching
 * Modules 1–3.
 *
 * Types come from schema.d.ts (`npm run gen:api`). The backend owns every rule (the confirm
 * gate, value checks, stock fit); this file only moves data.
 */

import type { PatchOperation } from "@/lib/api";

import { ApiError, json, request } from "./request";
import type { components } from "./schema";

type S = components["schemas"];
export type PartModel = S["PartModelOut"];
export type PartModelGenerated = S["PartModelGenerated"];
export type PartModelWithSuggestion = S["PartModelWithSuggestion"];
export type PartFeatures = S["PartFeatures"];
export type Feature = S["Feature"];
export type FeatureTolerance = S["FeatureTolerance"];
export type FeatureFinish = S["FeatureFinish"];
export type GateIssue = S["GateIssue"];
export type GateCode = GateIssue["code"];
export type RejectedFeature = S["RejectedFeature"];
export type Stock = S["Stock"];
export type StockSuggestion = S["StockSuggestion"];
export type StockCatalogItem = S["StockCatalogItemOut"];
export type Vocabulary = S["PartModelVocabulary"];
export type FeatureTypeInfo = S["FeatureTypeInfo"];
export type Face = Vocabulary["faces"][number];
export type BoundingBox = S["BoundingBox"];
export type Recess = S["Recess"];

export { ApiError };

/** The backend's generation limit (PART_MODEL_TIMEOUT_S); the screen waits a little longer. */
export const GENERATION_LIMIT_S = 180;

const base = (id: string) => `/drawings/${id}/part-model`;

export function getPartModel(id: string): Promise<PartModel> {
  return request(base(id));
}

/** Synchronous: resolves when Gemini has answered and the version is stored (up to 180 s). */
export function generatePartModel(id: string): Promise<PartModelGenerated> {
  return request(base(id), json("POST", {}));
}

export function patchPartModel(
  id: string,
  expectedRevision: number,
  operations: PatchOperation[],
  expectedVersion?: number,
): Promise<PartModel> {
  return request(
    base(id),
    json("PATCH", { expected_revision: expectedRevision, expected_version: expectedVersion, operations }),
  );
}

export function suggestStock(
  id: string,
  expectedRevision: number,
  allowancePerSideMm?: number,
  expectedVersion?: number,
): Promise<PartModelWithSuggestion> {
  return request(
    `${base(id)}/stock-suggestion`,
    json("POST", {
      expected_revision: expectedRevision,
      expected_version: expectedVersion,
      ...(allowancePerSideMm != null ? { allowance_per_side_mm: allowancePerSideMm } : {}),
    }),
  );
}

export function confirmPartModel(id: string, expectedRevision: number): Promise<PartModel> {
  return request(
    `${base(id)}/confirm`,
    json("POST", { expected_revision: expectedRevision }),
  );
}

export function listStock(materialCode?: string): Promise<StockCatalogItem[]> {
  const q = materialCode ? `?material_code=${encodeURIComponent(materialCode)}` : "";
  return request(`/stock${q}`);
}

export function getVocabulary(): Promise<Vocabulary> {
  return request("/part-model/vocabulary");
}

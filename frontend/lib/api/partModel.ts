/**
 * Module 2.5 (part model): every call the part-model review screen makes. Interim UI, kept
 * separate from lib/api.ts (like lib/api/shop.ts) so it can be replaced without touching
 * Modules 1–3.
 *
 * Types come from schema.d.ts (`npm run gen:api`). The backend owns every rule (the confirm
 * gate, value checks, stock fit); this file only moves data.
 */

import { ApiError, type PatchOperation } from "@/lib/api";

import type { components } from "./schema";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
const API = `${BASE_URL}/api/v1`;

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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API}${path}`, { cache: "no-store", ...init });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", `Cannot reach the backend at ${BASE_URL}.`);
  }
  if (res.ok) return (await res.json()) as T;
  let body: Partial<S["ErrorEnvelope"]> = {};
  try {
    body = await res.json();
  } catch {
    /* not JSON: a proxy or gateway error */
  }
  const err = body.error;
  throw new ApiError(
    res.status,
    err?.code ?? `HTTP_${res.status}`,
    err?.message ?? `Request failed with HTTP ${res.status}`,
    err?.details ?? {},
  );
}

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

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
): Promise<PartModel> {
  return request(base(id), json("PATCH", { expected_revision: expectedRevision, operations }));
}

export function suggestStock(
  id: string,
  expectedRevision: number,
  allowancePerSideMm?: number,
): Promise<PartModelWithSuggestion> {
  return request(
    `${base(id)}/stock-suggestion`,
    json("POST", {
      expected_revision: expectedRevision,
      ...(allowancePerSideMm != null ? { allowance_per_side_mm: allowancePerSideMm } : {}),
    }),
  );
}

export function confirmPartModel(
  id: string,
  expectedRevision: number,
  confirmedBy?: string,
): Promise<PartModel> {
  return request(
    `${base(id)}/confirm`,
    json("POST", { expected_revision: expectedRevision, ...(confirmedBy ? { confirmed_by: confirmedBy } : {}) }),
  );
}

export function listStock(materialCode?: string): Promise<StockCatalogItem[]> {
  const q = materialCode ? `?material_code=${encodeURIComponent(materialCode)}` : "";
  return request(`/stock${q}`);
}

export function getVocabulary(): Promise<Vocabulary> {
  return request("/part-model/vocabulary");
}

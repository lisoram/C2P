/**
 * Typed fetch wrapper for all backend API calls.
 * Base URL is read from NEXT_PUBLIC_API_URL (set in .env.local).
 *
 * Types come from lib/api/schema.d.ts, generated from the backend's OpenAPI
 * schema (`npm run gen:api` after `scripts/export_openapi.py` in the backend).
 */

import type { components } from "./api/schema";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
const API = `${BASE_URL}/api/v1`;

type Schemas = components["schemas"];
export type ServiceStatuses = Schemas["ServiceStatuses"];
export type ServiceState = ServiceStatuses[keyof ServiceStatuses];
export type HealthResponse = Schemas["HealthResponse"];
export type Drawing = Schemas["DrawingOut"];
export type Extraction = Schemas["ExtractionOut"];
export type ExtractionResult = Schemas["ExtractionResult"];
export type Verification = Schemas["VerificationOut"];
export type PatchOperation = Schemas["PatchOperation"];
export type BotProposal = Schemas["BotProposal"];
export type BotClarification = Schemas["BotClarification"];
export type BotResponse = BotProposal | BotClarification;
export type UploadConfig = Schemas["UploadConfigOut"];
export type DanglingReference = Schemas["DanglingReference"];
/** A Module 1 check re-run on the current draft; `blocking` ones prevent confirming. */
export type ReviewCheck = Schemas["ReviewCheck"];
export type VerifiedDrawing = Schemas["VerifiedDrawing"];
export type VersionSummary = Schemas["VersionSummary"];
export type Version = Schemas["VersionOut"];

/** Any non-2xx response, carrying the backend's error envelope. */
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API}${path}`, { cache: "no-store", ...init });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", `Cannot reach the backend at ${BASE_URL}.`);
  }
  if (res.ok) return (await res.json()) as T;

  let body: Partial<Schemas["ErrorEnvelope"]> = {};
  try {
    body = await res.json();
  } catch {
    /* not JSON: fall through to a generic error */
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

// ── Module 0 ─────────────────────────────────────────────────────────────────
export function fetchHealth(): Promise<HealthResponse> {
  return request("/health");
}

// ── Module 1: upload and extraction ──────────────────────────────────────────
export function getUploadConfig(): Promise<UploadConfig> {
  return request("/upload-config");
}

export function uploadDrawing(file: File): Promise<Drawing> {
  const form = new FormData();
  form.append("file", file);
  return request("/drawings", { method: "POST", body: form });
}

export function getDrawing(id: string): Promise<Drawing> {
  return request(`/drawings/${id}`);
}

export function getExtraction(id: string): Promise<Extraction> {
  return request(`/drawings/${id}/extraction`);
}

// ── Module 2: verification ───────────────────────────────────────────────────
const verification = (id: string) => `/drawings/${id}/verification`;

export function getVerification(id: string): Promise<Verification> {
  return request(verification(id));
}

export function patchVerification(
  id: string,
  expectedRevision: number,
  operations: PatchOperation[],
): Promise<Verification> {
  return request(
    verification(id),
    json("PATCH", { expected_revision: expectedRevision, operations }),
  );
}

export function askBot(id: string, instruction: string, revision: number): Promise<BotResponse> {
  return request(`${verification(id)}/bot`, json("POST", { instruction, revision }));
}

export function confirmVerification(id: string, expectedRevision: number): Promise<Verification> {
  return request(`${verification(id)}/confirm`, json("POST", { expected_revision: expectedRevision }));
}

// ── Module 2: after confirmation ─────────────────────────────────────────────
export function reopenVerification(id: string, expectedRevision: number): Promise<Verification> {
  return request(`${verification(id)}/reopen`, json("POST", { expected_revision: expectedRevision }));
}

export function discardEdits(id: string, expectedRevision: number): Promise<Verification> {
  return request(`${verification(id)}/discard`, json("POST", { expected_revision: expectedRevision }));
}

export function listVersions(id: string): Promise<VersionSummary[]> {
  return request(`${verification(id)}/versions`);
}

export function getVersion(id: string, version: number): Promise<Version> {
  return request(`${verification(id)}/versions/${version}`);
}

export function listVerifications(): Promise<VerifiedDrawing[]> {
  return request("/verifications");
}

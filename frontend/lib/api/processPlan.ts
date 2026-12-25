/**
 * Module 4 (process plan): every call the process plan screen makes. Interim UI, kept
 * separate from lib/api.ts (like lib/api/partModel.ts) so it can be replaced without touching
 * Modules 1–3.
 *
 * Types come from schema.d.ts (`npm run gen:api`). The backend owns every rule (the plan,
 * edit warnings, the approval gate, the PDF); this file only moves data.
 */

import { ApiError } from "@/lib/api";

import type { components } from "./schema";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
const API = `${BASE_URL}/api/v1`;

type S = components["schemas"];
export type ProcessPlan = S["ProcessPlanOut"];
export type PlanStep = S["PlanStep"];
export type PlanSetup = S["Setup"];
export type PlanFeature = S["PlanFeature"];
export type ReviewItem = S["ReviewItem"];
export type VersionSummary = S["PlanVersionSummary"];
export type ToolOptions = S["ToolOptions"];
export type ToolOption = S["ToolOption"];
export type PlanEdit = S["ChangeToolEdit"] | S["MoveEdit"] | S["DeleteEdit"];
export type ChatAsk = S["ChatAsk"];
export type ChatQuestion = ChatAsk["question"];
export type ChatPreference = NonNullable<ChatAsk["prefer"]>;
export type ChatAnswer = S["ChatAnswer"];
export type ChatProposal = S["ChatProposal"];
export type ProposalRow = S["ProposalRow"];
export type ChatClarification = S["ChatClarification"];
export type ChatUnderstood = S["ChatUnderstood"];
export type ChatAccepted = S["ChatAccepted"];
export type ChatConversed = S["ChatConversed"];
export type ChatTurn = S["ChatTurn"];

export { ApiError };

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

const base = (id: string) => `/drawings/${id}/process-plan`;

/** The latest version that is not discarded (404 PROCESS_PLAN_NOT_FOUND: none yet). */
export function getPlan(id: string): Promise<ProcessPlan> {
  return request(base(id));
}

export function getPlanVersion(id: string, version: number): Promise<ProcessPlan> {
  return request(`${base(id)}/versions/${version}`);
}

export function listPlanVersions(id: string): Promise<VersionSummary[]> {
  return request(`${base(id)}/versions`);
}

/** Plans a new draft from the latest confirmed part model, in the default shop. */
export function createPlan(id: string, createdBy?: string): Promise<ProcessPlan> {
  return request(base(id), json("POST", createdBy ? { created_by: createdBy } : {}));
}

/** One edit; on the latest approved version the backend makes the next draft first. */
export function editPlan(
  id: string,
  plan: ProcessPlan,
  edit: PlanEdit,
  editedBy?: string,
): Promise<ProcessPlan> {
  return request(
    base(id),
    json("PATCH", {
      version: plan.version,
      expected_revision: plan.revision,
      ...(editedBy ? { edited_by: editedBy } : {}),
      edits: [edit],
    }),
  );
}

export function approvePlan(
  id: string,
  plan: ProcessPlan,
  approvedBy: string,
  acknowledged: string[],
): Promise<ProcessPlan> {
  return request(
    `${base(id)}/approve`,
    json("POST", {
      version: plan.version,
      expected_revision: plan.revision,
      approved_by: approvedBy,
      acknowledged,
    }),
  );
}

export function discardPlan(id: string, plan: ProcessPlan, discardedBy?: string): Promise<ProcessPlan> {
  return request(
    `${base(id)}/discard`,
    json("POST", {
      version: plan.version,
      expected_revision: plan.revision,
      ...(discardedBy ? { discarded_by: discardedBy } : {}),
    }),
  );
}

export function getToolOptions(id: string, version: number, stepKey: string): Promise<ToolOptions> {
  return request(`${base(id)}/versions/${version}/steps/${encodeURIComponent(stepKey)}/tool-options`);
}

/** The process sheet of an approved version: a link the browser downloads. */
export function sheetUrl(id: string, version: number): string {
  return `${API}${base(id)}/versions/${version}/pdf`;
}

// ── constraints chat (Phase F) ───────────────────────────────────────────

/** One fixed question about one plan version. Nothing is changed. */
export function askChat(id: string, ask: ChatAsk): Promise<ChatAnswer> {
  return request(`${base(id)}/chat`, json("POST", ask));
}

/** A message in the user's own words (at most 300 characters): read as one fixed question and
 * answered, or a clarification. Nothing is changed. */
export function understandChat(id: string, version: number, message: string): Promise<ChatUnderstood> {
  return request(`${base(id)}/chat/understand`, json("POST", { version, message }));
}

/** A message to the plan assistant (Phase F5), with the earlier exchanges of this chat (at most
 * 6, oldest first: only to work out what the message means). Nothing is changed; a proposal
 * comes back as `ask` + `answer`, accepted with acceptChat. */
export function converseChat(
  id: string,
  version: number,
  message: string,
  history: ChatTurn[],
): Promise<ChatConversed> {
  return request(`${base(id)}/chat/converse`, json("POST", { version, message, history }));
}

/** Saves a proposal's edits together. 409 PROPOSAL_CHANGED / STALE_REVISION: the plan or the
 * shop changed since the proposal was made; nothing was saved. */
export function acceptChat(
  id: string,
  ask: ChatAsk,
  proposal: ChatProposal,
  editedBy?: string,
  requestText?: string,
): Promise<ChatAccepted> {
  return request(
    `${base(id)}/chat/accept`,
    json("POST", {
      ...ask,
      version: proposal.version,
      expected_revision: proposal.revision,
      proposal_id: proposal.proposal_id,
      ...(editedBy ? { edited_by: editedBy } : {}),
      ...(requestText ? { request_text: requestText } : {}),
    }),
  );
}

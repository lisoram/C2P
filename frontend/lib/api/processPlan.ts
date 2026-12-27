/**
 * Module 4 (process plan): every call the process plan screen makes. Interim UI, kept
 * separate from lib/api.ts (like lib/api/partModel.ts) so it can be replaced without touching
 * Modules 1–3.
 *
 * Types come from schema.d.ts (`npm run gen:api`). The backend owns every rule (the plan,
 * edit warnings, the approval gate, the PDF); this file only moves data.
 */

import { API, ApiError, json, request } from "./request";
import type { components } from "./schema";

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

/** "Version 3", or "Version 3 · Fewer setups" when the user has named it. */
export function versionLabel(v: { version: number; name?: string | null }): string {
  return v.name ? `Version ${v.version} · ${v.name}` : `Version ${v.version}`;
}

/** The longest name the backend takes. */
export const PLAN_NAME_MAX = 60;

/** Names a version of any status; an empty name removes it. The plan itself is not changed. */
export function renamePlan(id: string, version: number, name: string): Promise<ProcessPlan> {
  return request(`${base(id)}/versions/${version}/name`, json("PATCH", { name }));
}

/** Plans a new draft from the latest confirmed part model, in the default shop. */
export function createPlan(id: string): Promise<ProcessPlan> {
  return request(base(id), json("POST", {}));
}

/** One edit; on the latest approved version the backend makes the next draft first. */
export function editPlan(
  id: string,
  plan: ProcessPlan,
  edit: PlanEdit,
): Promise<ProcessPlan> {
  return request(
    base(id),
    json("PATCH", {
      version: plan.version,
      expected_revision: plan.revision,
      edits: [edit],
    }),
  );
}

export function approvePlan(
  id: string,
  plan: ProcessPlan,
  acknowledged: string[],
): Promise<ProcessPlan> {
  return request(
    `${base(id)}/approve`,
    json("POST", {
      version: plan.version,
      expected_revision: plan.revision,
      acknowledged,
    }),
  );
}

export function discardPlan(id: string, plan: ProcessPlan): Promise<ProcessPlan> {
  return request(
    `${base(id)}/discard`,
    json("POST", {
      version: plan.version,
      expected_revision: plan.revision,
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
  requestText?: string,
): Promise<ChatAccepted> {
  return request(
    `${base(id)}/chat/accept`,
    json("POST", {
      ...ask,
      version: proposal.version,
      expected_revision: proposal.revision,
      proposal_id: proposal.proposal_id,
      ...(requestText ? { request_text: requestText } : {}),
    }),
  );
}

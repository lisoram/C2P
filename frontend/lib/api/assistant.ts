/** The drawing assistant of the Verify and Part model pages. */

import { json, request } from "./request";
import type { components } from "./schema";

export type AssistantReply = components["schemas"]["AssistantReply"];
export type AssistantProposal = components["schemas"]["Proposal"];
export type AssistantTurn = components["schemas"]["AssistantTurn"];

export function askVerificationAssistant(
  drawingId: string,
  message: string,
  revision: number,
  history: AssistantTurn[],
): Promise<AssistantReply> {
  return request(
    `/drawings/${drawingId}/verification/assistant`,
    json("POST", { message, revision, history }),
  );
}

export type PartAssistantReply = components["schemas"]["PartAssistantReply"];
export type PartAssistantProposal = components["schemas"]["PartProposal"];

export function askPartModelAssistant(
  drawingId: string,
  message: string,
  version: number,
  revision: number,
  history: AssistantTurn[],
): Promise<PartAssistantReply> {
  return request(
    `/drawings/${drawingId}/part-model/assistant`,
    json("POST", { message, version, revision, history }),
  );
}

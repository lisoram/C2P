/** The assistant of the Verify page: POST /drawings/{id}/verification/assistant. */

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

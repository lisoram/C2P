"use client";

/**
 * Confirm a chat proposal before anything is saved: every row is listed (with its warnings),
 * The edit is saved under the logged-in user's name. On an
 * approved version the dialog says that accepting creates the next version as a draft and
 * leaves the approved one unchanged. All rows are saved together or none.
 */

import type { ChatProposal } from "@/lib/api/processPlan";

import { chat } from "./chatStyle";
import ProposalTable from "./ProposalTable";

export default function AcceptDialog({
  proposal,
  busy,
  onAccept,
  onCancel,
}: {
  proposal: ChatProposal;
  busy: boolean;
  onAccept: () => void;
  onCancel: () => void;
}) {
  const n = proposal.rows.length;
  const changes = `${n} tool change${n === 1 ? "" : "s"}`;
  return (
    <div className={chat.overlay} role="dialog" aria-modal="true" aria-labelledby="accept-title">
      <div className={chat.dialog}>
        <h2 id="accept-title" className={chat.dialogTitle}>
          Accept {changes}?
        </h2>
        <p className={chat.dialogText}>
          {proposal.creates_version != null ? (
            <>
              v{proposal.version} is approved and stays as it is. Accepting creates version{" "}
              {proposal.creates_version} as a draft, with these changes.
            </>
          ) : (
            <>These changes are saved in draft v{proposal.version}.</>
          )}{" "}
          They are saved together or not at all.
        </p>
        <div className="min-h-0 flex-1 overflow-y-auto">
          <ProposalTable rows={proposal.rows} />
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2">
          <div className="flex gap-2">
            <button type="button" className={chat.button} disabled={busy} onClick={onCancel}>
              Cancel
            </button>
            <button type="button" className={chat.primary} disabled={busy} onClick={onAccept}>
              {busy ? "Saving…" : `Accept ${changes}`}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

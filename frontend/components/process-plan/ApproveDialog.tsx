"use client";

/**
 * Approve a draft: every review item is listed with its own checkbox (no "tick all", so each
 * is read), and the approver's name is required. Approve stays disabled until every box is
 * ticked. A tool availability change is shown for information (it is not a review item).
 */

import { useState } from "react";

import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import type { ProcessPlan } from "@/lib/api/processPlan";

import { when, whereText } from "./parts";

export default function ApproveDialog({
  plan,
  name,
  busy,
  onApprove,
  onCancel,
}: {
  plan: ProcessPlan;
  name: string;
  busy: boolean;
  onApprove: (approvedBy: string, acknowledged: string[]) => void;
  onCancel: () => void;
}) {
  const items = plan.review_items;
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [who, setWho] = useState(name);
  const all = items.every((i) => ticked.has(i.id));
  const ok = all && who.trim().length > 0 && !busy;

  function toggle(id: string) {
    setTicked((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return (
    <div className={ui.overlay} role="dialog" aria-modal="true" aria-labelledby="approve-title">
      <div className={ui.dialog}>
        <h2 id="approve-title" className={ui.dialogTitle}>Approve plan v{plan.version}</h2>
        <p className="text-sm text-muted">
          An approved version is locked; a later change makes a new version. The items you tick are saved with
          your name and printed on the process sheet.
        </p>
        {plan.availability_changed_at && (
          <Callout tone="info">
            Tool availability changed on {when(plan.availability_changed_at)}, after this plan was made. The plan keeps
            the statuses it was planned with (steps marked ⟳ would now differ).
          </Callout>
        )}
        <div className="min-h-0 flex-1 overflow-y-auto rounded-xl border border-line bg-canvas">
          {items.length === 0 ? (
            <p className="p-3 text-sm text-ok">Nothing needs review.</p>
          ) : (
            <ul className="divide-y divide-line">
              {items.map((i, n) => (
                <li key={i.id}>
                  <label className="flex cursor-pointer gap-3 px-3 py-2.5 text-sm transition-colors duration-200 ease-out hover:bg-surface">
                    <input type="checkbox" checked={ticked.has(i.id)} onChange={() => toggle(i.id)} className={ui.checkbox} />
                    <span className="w-8 shrink-0 text-xs font-semibold tabular-nums text-muted">R{n + 1}</span>
                    <span className="w-44 shrink-0 text-xs font-medium text-ink">{whereText(i.where, plan)}</span>
                    <span className="whitespace-pre-line text-ink">{i.text}</span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label className={`flex items-center gap-2 ${ui.label}`}>
            Approved by
            <input value={who} maxLength={50} onChange={(e) => setWho(e.target.value)} placeholder="your name" className={`${ui.input} w-48`} />
          </label>
          <span className="text-xs text-muted">
            {items.filter((i) => ticked.has(i.id)).length} of {items.length} acknowledged
          </span>
          <div className="flex gap-2">
            <button type="button" onClick={onCancel} className={ui.secondary} disabled={busy}>
              Cancel
            </button>
            <button
              type="button"
              disabled={!ok}
              onClick={() => onApprove(who.trim(), items.map((i) => i.id))}
              className={ui.primary}
            >
              Approve plan
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

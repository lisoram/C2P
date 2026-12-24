"use client";

/**
 * Approve a draft: every review item is listed with its own checkbox (no "tick all", so each
 * is read), and the approver's name is required. Approve stays disabled until every box is
 * ticked. A tool availability change is shown for information (it is not a review item).
 */

import { useState } from "react";

import type { ProcessPlan } from "@/lib/api/processPlan";

import { buttonCls, inputCls, when, whereText } from "./parts";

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
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
      <div className="flex max-h-[90vh] w-full max-w-3xl flex-col gap-3 rounded-xl bg-white p-5 shadow-xl">
        <h2 className="text-lg font-semibold text-slate-900">Approve plan v{plan.version}</h2>
        <p className="text-sm text-slate-600">
          An approved version is locked; a later change makes a new version. The items you tick are saved with
          your name and printed on the process sheet.
        </p>
        {plan.availability_changed_at && (
          <p className="rounded border border-blue-200 bg-blue-50 p-2 text-xs text-blue-800">
            Tool availability changed on {when(plan.availability_changed_at)}, after this plan was made. The plan keeps
            the statuses it was planned with (steps marked ⟳ would now differ).
          </p>
        )}
        <div className="min-h-0 flex-1 overflow-y-auto rounded border">
          {items.length === 0 ? (
            <p className="p-3 text-sm text-green-800">Nothing needs review.</p>
          ) : (
            <ul className="divide-y">
              {items.map((i, n) => (
                <li key={i.id}>
                  <label className="flex cursor-pointer gap-2 p-2 text-sm hover:bg-slate-50">
                    <input type="checkbox" checked={ticked.has(i.id)} onChange={() => toggle(i.id)} className="mt-1" />
                    <span className="w-8 shrink-0 text-xs font-semibold text-slate-500">R{n + 1}</span>
                    <span className="w-44 shrink-0 text-xs font-medium text-slate-800">{whereText(i.where, plan)}</span>
                    <span className="whitespace-pre-line text-slate-800">{i.text}</span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label className="flex items-center gap-2 text-sm">
            Approved by
            <input value={who} maxLength={50} onChange={(e) => setWho(e.target.value)} placeholder="your name" className={`${inputCls} w-48`} />
          </label>
          <span className="text-xs text-slate-500">
            {items.filter((i) => ticked.has(i.id)).length} of {items.length} acknowledged
          </span>
          <div className="flex gap-2">
            <button type="button" onClick={onCancel} className={buttonCls} disabled={busy}>
              Cancel
            </button>
            <button
              type="button"
              disabled={!ok}
              onClick={() => onApprove(who.trim(), items.map((i) => i.id))}
              className="rounded-md bg-green-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-green-500 disabled:cursor-not-allowed disabled:opacity-40"
            >
              Approve
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

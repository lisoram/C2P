"use client";

/**
 * "Needs review": every review item of the plan (warnings, setup / feature / step reviews,
 * risky edits), always at the top and in red. Items raised by the last edit are marked new.
 * An approved version shows what was acknowledged instead.
 */

import type { ProcessPlan } from "@/lib/api/processPlan";

import { anchorOf, scrollTo, when, whereText } from "./parts";

export default function ReviewPanel({ plan, fresh }: { plan: ProcessPlan; fresh: Set<string> }) {
  if (plan.status === "approved" && plan.approval) {
    const items = plan.approval.acknowledged;
    return (
      <section className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm shadow-sm">
        <h2 className="font-semibold text-amber-900">
          Acknowledged at approval · {items.length} item{items.length === 1 ? "" : "s"}
        </h2>
        <p className="mb-2 text-xs text-amber-800">
          By {plan.approval.approved_by} on {when(plan.approval.approved_at)}. They are printed on the process sheet.
        </p>
        <Items plan={plan} items={items} fresh={new Set()} />
      </section>
    );
  }
  const items = plan.review_items;
  if (items.length === 0) {
    return (
      <section className="rounded-xl border border-green-200 bg-green-50 p-3 text-sm text-green-800">
        Nothing needs review in this plan.
      </section>
    );
  }
  return (
    <section className="rounded-xl border-2 border-red-400 bg-red-50 p-4 text-sm shadow-sm">
      <h2 className="font-bold text-red-800">
        ▲ Needs review · {items.length} item{items.length === 1 ? "" : "s"}
      </h2>
      <p className="mb-2 text-xs text-red-700">
        Each one must be acknowledged to approve the plan. Click an item to see its step.
      </p>
      <Items plan={plan} items={items} fresh={fresh} />
    </section>
  );
}

function Items({
  plan,
  items,
  fresh,
}: {
  plan: ProcessPlan;
  items: { id: string; where: string; text: string }[];
  fresh: Set<string>;
}) {
  return (
    <ol className="space-y-1">
      {items.map((i, n) => {
        const anchor = anchorOf(i.where);
        return (
          <li key={i.id} className="flex gap-2">
            <span className="w-8 shrink-0 text-xs font-semibold text-slate-500">R{n + 1}</span>
            <button
              type="button"
              disabled={!anchor}
              onClick={() => anchor && scrollTo(anchor)}
              className="w-48 shrink-0 truncate text-left text-xs font-medium text-slate-800 enabled:hover:underline"
              title={whereText(i.where, plan)}
            >
              {whereText(i.where, plan)}
            </button>
            <span className="whitespace-pre-line text-slate-800">
              {fresh.has(i.id) && (
                <span className="mr-1 rounded bg-red-600 px-1 text-[10px] font-bold uppercase text-white">new</span>
              )}
              {i.text}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

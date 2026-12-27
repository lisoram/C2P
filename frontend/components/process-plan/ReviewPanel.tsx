"use client";

/**
 * "Needs review": every review item of the plan (warnings, setup / feature / step reviews,
 * risky edits). It is the Figma design's "Check before approving" box, below the steps as in
 * the design, in amber with a warning icon and label (not the brand red); ReviewSummary says
 * at the top how many there are and jumps to it. Items raised by the last edit are marked new.
 * An approved version shows what was acknowledged instead.
 */

import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { OkIcon, WarningIcon } from "@/components/ui/icons";
import type { ProcessPlan } from "@/lib/api/processPlan";

import { anchorOf, scrollTo, when, whereText } from "./parts";

export const REVIEW_LIST = "review-list";

/** At the top of the plan: how many items need review, and a jump to the list. */
export function ReviewSummary({ plan, fresh }: { plan: ProcessPlan; fresh: Set<string> }) {
  const items = plan.review_items;
  if ((plan.status === "approved" && plan.approval) || items.length === 0) return null;
  const n = items.length;
  const added = items.filter((i) => fresh.has(i.id)).length;
  return (
    <Callout tone="warn" label="Needs review">
      {n} item{n === 1 ? "" : "s"} to check before approving{added > 0 ? ` (${added} new from the last edit)` : ""}. Each
      step concerned is marked in the table.{" "}
      <button type="button" className={ui.link} onClick={() => scrollTo(REVIEW_LIST)}>
        Go to the list
      </button>
    </Callout>
  );
}

export default function ReviewPanel({ plan, fresh }: { plan: ProcessPlan; fresh: Set<string> }) {
  if (plan.status === "approved" && plan.approval) {
    const items = plan.approval.acknowledged;
    return (
      <section id={REVIEW_LIST} className="scroll-mt-[calc(var(--app-header-h)+1rem)] rounded-[10px] border border-line bg-surface px-4 py-3 text-sm">
        <h2 className="flex items-center gap-2 font-semibold text-ink">
          <OkIcon className="text-ok" />
          Acknowledged at approval · {items.length} item{items.length === 1 ? "" : "s"}
        </h2>
        <p className="mb-2 mt-0.5 text-xs text-muted">
          By {plan.approval.approved_by} on {when(plan.approval.approved_at)}. They are printed on the process sheet.
        </p>
        <Items plan={plan} items={items} fresh={new Set()} />
      </section>
    );
  }
  const items = plan.review_items;
  if (items.length === 0) {
    return <Callout tone="ok" label="">Nothing needs review in this plan.</Callout>;
  }
  return (
    <section id={REVIEW_LIST} className="scroll-mt-[calc(var(--app-header-h)+1rem)] rounded-[10px] border border-caution/60 bg-caution/[0.06] px-4 py-3 text-sm" aria-label="Needs review">
      <h2 className="flex items-center gap-2 font-semibold text-caution">
        <WarningIcon className="text-base" />
        Needs review · {items.length} item{items.length === 1 ? "" : "s"} to check before approving
      </h2>
      <p className="mb-2 mt-0.5 text-xs text-muted">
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
    <ol className="space-y-1.5">
      {items.map((i, n) => {
        const anchor = anchorOf(i.where);
        return (
          <li key={i.id} className="flex items-start gap-3">
            <span className="w-8 shrink-0 pt-0.5 text-xs font-semibold tabular-nums text-muted">R{n + 1}</span>
            <button
              type="button"
              disabled={!anchor}
              onClick={() => anchor && scrollTo(anchor)}
              className="w-52 shrink-0 truncate pt-0.5 text-left text-xs font-medium text-ink underline-offset-2 enabled:hover:text-accent-light enabled:hover:underline"
              title={whereText(i.where, plan)}
            >
              {whereText(i.where, plan)}
            </button>
            <span className="whitespace-pre-line text-ink">
              {fresh.has(i.id) && (
                <span className="mr-1.5 rounded bg-caution px-1 text-[10px] font-bold uppercase text-canvas">new</span>
              )}
              {i.text}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

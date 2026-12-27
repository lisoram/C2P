/**
 * The step lock: a workflow page of a drawing opens only when the step before it is complete.
 * One place for the rules (`stepLocks`, a pure function: facts in, a lock per step out); the
 * facts for the drawing on screen are loaded by StepLockProvider (AppShell), and the side bar,
 * the next-step buttons, the page guard and the list pages all read from it.
 *
 * This is a screen lock only, not a security rule: the API still accepts direct calls.
 *
 * Rules, for one drawing (a step also needs all the steps before it, except Report):
 * - Upload, Verify: always open.
 * - Part model: the verification is "confirmed" (not while reopened for editing).
 * - Shop setup: the NEWEST part model is confirmed and was made from the confirmed verified version.
 * - Process plan: the shop has at least one tool type and one machine, and the user checked the
 *   shop for the newest part model version (Shop setup's "Tools checked" button; a new part
 *   model version needs a new check, changing tools afterwards does not cancel one).
 * - Report: the drawing has an approved plan, whatever the other steps say.
 * A locked step's reason and button point to the FIRST missing step.
 */

import { STEPS, type StepKey } from "./steps";

export type Facts = {
  /** null: no verification yet (the drawing is not read). */
  verification: { status: string; confirmed_version?: number | null } | null;
  /** The newest part model, null: none. */
  partModel: { status: string; version: number; verification_version: number } | null;
  /** null: not known (a list page), counted as enough. */
  shop: { tools: number; machines: number } | null;
  approvedPlan: boolean;
  /** The part model version the shop was checked for, or null: not checked. Undefined: not
   *  known (a list page), counted as checked. */
  checkedFor?: number | null;
};

/** `skip`: only the shop check is missing; a link to the step leads to Shop setup instead. */
export type Lock = { open: boolean; reason?: string; fixHref?: string; fixLabel?: string; skip?: boolean };

/** Pages call this after an action that can change the facts (confirm, generate, tools, approve). */
export const STEPS_CHANGED = "c2p:steps-changed";
export const stepsChanged = () => window.dispatchEvent(new Event(STEPS_CHANGED));

const step = (key: StepKey) => STEPS.find((s) => s.key === key)!;

function fix(key: StepKey, drawingId: string, reason: string): Lock {
  const s = step(key);
  return { open: false, reason, fixHref: s.forDrawing(encodeURIComponent(drawingId)), fixLabel: `Go to ${s.name}` };
}

export function stepLocks(drawingId: string, f: Facts): Record<StepKey, Lock> {
  const open: Lock = { open: true };
  const v = f.verification;
  const pm = f.partModel;

  const partModel = v?.status === "confirmed" ? open : fix("verify", drawingId, "Confirm the verified data first.");

  let shop = partModel;
  if (shop.open) {
    if (!pm) shop = fix("part-model", drawingId, "Generate and confirm a part model first.");
    else if (pm.verification_version !== v?.confirmed_version)
      shop = fix(
        "part-model",
        drawingId,
        "The verified data changed after this part model was made. Generate and confirm a new part model.",
      );
    else if (pm.status !== "confirmed") shop = fix("part-model", drawingId, `Confirm part model v${pm.version} first.`);
  }

  let plan = shop;
  if (plan.open && f.shop && (f.shop.tools < 1 || f.shop.machines < 1))
    plan = fix("shop", drawingId, "Add at least one tool and one machine first.");
  else if (plan.open && f.checkedFor !== undefined && f.checkedFor !== pm?.version)
    plan = { ...fix("shop", drawingId, "Check your tools and machines for this drawing first."), skip: true };

  let report: Lock = open;
  if (!f.approvedPlan) report = plan.open ? fix("process-plan", drawingId, "Approve a process plan first.") : plan;

  return { upload: open, verify: open, "part-model": partModel, shop, "process-plan": plan, report };
}

/** A list page's row: only what the list already loaded (no call per row); the shop is not known
 *  there (counted as enough, the lock screen still checks it). */
export function rowLock(
  step: StepKey,
  drawingId: string,
  verification: Facts["verification"],
  partModel?: Facts["partModel"] | "error",
  approvedPlan = false,
): Lock {
  const pm = partModel && partModel !== "error" ? partModel : null;
  return stepLocks(drawingId, { verification, partModel: pm, shop: null, approvedPlan })[step];
}

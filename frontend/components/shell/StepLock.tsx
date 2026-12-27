"use client";

/**
 * Loads the step-lock facts for the drawing on screen and shares the locks (stepRules.ts) with the
 * side bar, the next-step buttons and the page guard. Refreshes at once on STEPS_CHANGED, on a new
 * page and when the tab gets the focus again. A refresh keeps the last facts on screen until the
 * new ones arrive, so a page that stays open is never unmounted or reset.
 * Reads only: it never calls anything that generates or changes data.
 */

import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useState } from "react";

import { useCloseDrawingWindow } from "@/components/drawing/DrawingWindow";
import { ui } from "@/components/ui/design";
import { getDrawing, getVerification } from "@/lib/api";
import { getPartModel } from "@/lib/api/partModel";
import { listPlanVersions } from "@/lib/api/processPlan";
import type { ApiError } from "@/lib/api/request";
import { getDefaultShop, getSummary } from "@/lib/api/shop";
import { getShopCheck, type ShopCheck } from "@/lib/api/shopCheck";

import { stepLocks, STEPS_CHANGED, type Facts, type Lock } from "./stepRules";
import type { StepKey } from "./steps";

type State = { drawingId: string; locks?: Record<StepKey, Lock>; facts?: LoadedFacts; error?: string };
type Shared = {
  drawingId: string | null;
  locks: Record<StepKey, Lock> | null;
  facts: LoadedFacts | null;
  error: string | null;
  retry: () => void;
  /** Loads the facts now and resolves once they are on screen (before opening a page they unlock). */
  reload: () => Promise<void>;
};

const Context = createContext<Shared>({ drawingId: null, locks: null, facts: null, error: null, retry: () => undefined, reload: async () => undefined });

const none = (code: string) => (e: ApiError) => {
  if (e.code === code) return null;
  throw e;
};

/** The facts, with the shop check as the server gave it (for Shop setup's button). */
export type LoadedFacts = Facts & { check?: ShopCheck };

async function loadFacts(id: string): Promise<LoadedFacts> {
  const [drawing, shop] = await Promise.all([
    getDrawing(id),
    getDefaultShop().then((s) => getSummary(s.shop_code)),
  ]);
  // anything else answers 409: there is nothing to verify yet
  const read = drawing.status === "extracted" || drawing.status === "verified";
  const [verification, partModel, plans, check] = read
    ? await Promise.all([
        getVerification(id),
        getPartModel(id).catch(none("PART_MODEL_NOT_FOUND")),
        listPlanVersions(id).catch(none("PROCESS_PLAN_NOT_FOUND")),
        getShopCheck(id),
      ])
    : [null, null, null, null];
  return {
    verification,
    partModel,
    shop: { tools: shop.tool_types_owned, machines: shop.machines_owned },
    approvedPlan: !!plans?.some((p) => p.status === "approved"),
    checkedFor: check?.checked ? check.part_model_version : null,
    check: check ?? undefined,
  };
}

export function StepLockProvider({ drawingId, page, children }: { drawingId: string | null; page: string; children: React.ReactNode }) {
  const [state, setState] = useState<State | null>(null);
  const [tick, setTick] = useState(0);
  const refresh = useCallback(() => setTick((n) => n + 1), []);

  useEffect(() => {
    const focus = () => document.visibilityState === "visible" && refresh();
    window.addEventListener(STEPS_CHANGED, refresh);
    document.addEventListener("visibilitychange", focus);
    window.addEventListener("focus", focus);
    return () => {
      window.removeEventListener(STEPS_CHANGED, refresh);
      document.removeEventListener("visibilitychange", focus);
      window.removeEventListener("focus", focus);
    };
  }, [refresh]);

  useEffect(() => {
    if (!drawingId) return;
    let live = true;
    loadFacts(drawingId)
      .then((facts) => live && setState({ drawingId, facts, locks: stepLocks(drawingId, facts) }))
      // a failed background refresh keeps the last facts: an open page is never taken away
      .catch(
        (e: ApiError) =>
          live &&
          setState((old) =>
            old?.drawingId === drawingId && old.locks ? old : { drawingId, error: e.message || "The server could not be reached." },
          ),
      );
    return () => {
      live = false;
    };
  }, [drawingId, page, tick]);

  const reload = useCallback(async () => {
    if (!drawingId) return;
    const facts = await loadFacts(drawingId);
    setState({ drawingId, facts, locks: stepLocks(drawingId, facts) });
  }, [drawingId]);

  const mine = drawingId && state?.drawingId === drawingId ? state : null; // never an older drawing's
  const value: Shared = { drawingId, locks: mine?.locks ?? null, facts: mine?.facts ?? null, error: mine?.error ?? null, retry: refresh, reload };
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

/** The locks for the drawing on screen (null while they load, or with no drawing). */
export const useStepLocks = () => useContext(Context);

/** Whether `step` of `drawingId` may be opened from a link on the page: true / false, or null
 *  while the facts load. A drawing other than the one on screen is not judged here (true). */
export function useStepOpen(step: StepKey, drawingId: string | null | undefined): Lock | null {
  const { drawingId: on, locks } = useStepLocks();
  if (!drawingId || drawingId !== on) return { open: true };
  return locks ? locks[step] : null;
}

/** A small padlock, for locked steps and links. */
export function LockIcon({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 12 12" width="12" height="12" fill="currentColor" aria-hidden="true" className={className}>
      <path d="M3.5 5V3.75a2.5 2.5 0 015 0V5h.25c.41 0 .75.34.75.75v4.5c0 .41-.34.75-.75.75h-5.5a.75.75 0 01-.75-.75v-4.5c0-.41.34-.75.75-.75h.25zm1.25 0h2.5V3.75a1.25 1.25 0 00-2.5 0V5z" />
    </svg>
  );
}

/** A workflow page of a drawing: its content mounts only once the facts say it is open. */
export function StepGuard({ step, children }: { step: StepKey | null; children: React.ReactNode }) {
  const { drawingId, locks, error, retry } = useStepLocks();
  const guarded = !!drawingId && !!step && step !== "upload" && step !== "verify";
  const lock = guarded && locks ? locks[step!] : null;
  const shut = guarded && !!lock && !lock.open;
  const closeWindow = useCloseDrawingWindow();

  // a locked page: the popped-out drawing window closes too
  useEffect(() => {
    if (shut) closeWindow();
  }, [shut, closeWindow]);

  if (!guarded) return <>{children}</>;
  if (lock?.open) return <>{children}</>;
  return (
    <main className={ui.content}>
      <div className={`${ui.card} mx-auto mt-10 flex max-w-xl flex-col items-start gap-4 p-6`}>
        {error ? (
          <>
            <p role="alert" className="text-sm text-error">
              This step could not be checked: {error}
            </p>
            <button onClick={retry} className={ui.secondary}>
              Retry
            </button>
          </>
        ) : !lock ? (
          <p role="status" className="text-sm text-muted">
            Checking the steps before this one…
          </p>
        ) : (
          <>
            <h1 className="flex items-center gap-2 text-lg font-semibold text-ink">
              <LockIcon className="text-muted" /> This step is locked
            </h1>
            <p className="text-sm text-muted">{lock.reason}</p>
            {lock.fixHref && (
              <Link href={lock.fixHref} className={ui.primary}>
                {lock.fixLabel}
              </Link>
            )}
          </>
        )}
      </div>
    </main>
  );
}

/** A link to a later step of the drawing on screen: a plain link when the step is open; locked,
 *  a dimmed, disabled look with the padlock and the reason; nothing clickable while it loads. */
export function StepLink({
  step,
  drawingId,
  href,
  className,
  children,
}: {
  step: StepKey;
  drawingId: string;
  href: string;
  className: string;
  children: React.ReactNode;
}) {
  const lock = useStepOpen(step, drawingId);
  if (lock?.open)
    return (
      <Link href={href} className={className}>
        {children}
      </Link>
    );
  // only the shop check is missing: the link leads to Shop setup, where it is done
  if (lock?.skip && lock.fixHref)
    return (
      <Link href={lock.fixHref} title={lock.reason} className={className}>
        {children}
        <span className="sr-only">: {lock.reason}</span>
      </Link>
    );
  return (
    <span
      role="link"
      aria-disabled="true"
      tabIndex={lock ? 0 : -1}
      title={lock?.reason}
      className={`${className} cursor-not-allowed opacity-50`}
    >
      {lock && <LockIcon />}
      {children}
      {lock && <span className="sr-only">, locked. {lock.reason}</span>}
    </span>
  );
}

/** A list row's "Open" for a step: the link, or the short reason it is locked. */
export function RowOpen({ lock, href, className, children }: { lock: Lock; href: string; className: string; children: React.ReactNode }) {
  if (lock.open)
    return (
      <Link href={href} className={className}>
        {children}
      </Link>
    );
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-muted" title={lock.reason}>
      <LockIcon />
      {lock.reason}
    </span>
  );
}

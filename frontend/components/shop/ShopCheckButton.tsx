"use client";

/**
 * Shop setup opened from a drawing (/shop?drawing=ID): the one button at the top right, and the
 * short line above the page while the shop is not checked. The facts come from the step lock
 * (shell/StepLock.tsx); the rule itself is in shell/stepRules.ts.
 *
 * - Not checked: "Tools checked, go to process plan" saves the check, then opens Process plan.
 * - Checked for the newest part model: "Go to process plan", with who checked it and when.
 * - Shop empty: disabled, "Add at least one tool and one machine first."
 * Plain /shop and Profile's tool collection show none of this.
 */

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { LockIcon, useStepLocks } from "@/components/shell/StepLock";
import { ui } from "@/components/ui/design";
import { ArrowRightIcon } from "@/components/ui/icons";
import type { ApiError } from "@/lib/api/request";
import { saveShopCheck } from "@/lib/api/shopCheck";

function useCheckState(drawingId: string) {
  const { drawingId: on, facts } = useStepLocks();
  if (on !== drawingId || !facts) return null;
  const pm = facts.partModel;
  return {
    pm,
    check: facts.check,
    empty: !!facts.shop && (facts.shop.tools < 1 || facts.shop.machines < 1),
    checked: !!pm && facts.checkedFor === pm.version,
  };
}

export function ShopCheckNote({ drawingId }: { drawingId: string }) {
  const s = useCheckState(drawingId);
  if (!s || s.checked) return null;
  return <p className="text-sm text-muted">Check that the tools and machines you own and have free are right for this part.</p>;
}

export default function ShopCheckButton({ drawingId }: { drawingId: string }) {
  const s = useCheckState(drawingId);
  const { reload } = useStepLocks();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  if (!s || !s.pm) return null;
  const plan = `/drawings/${encodeURIComponent(drawingId)}/process-plan`;
  const when = s.check?.checked_at ? new Date(s.check.checked_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "";

  async function save() {
    if (!s?.pm || busy) return;
    setBusy(true);
    setMessage(null);
    try {
      await saveShopCheck(drawingId, s.pm.version);
      await reload(); // Process plan opens with the check already known: no lock screen on the way
      router.push(plan);
    } catch (err) {
      const e = err as ApiError;
      if (e.code === "PART_MODEL_NOT_LATEST") {
        await reload().catch(() => undefined);
        setMessage(`A newer part model (v${e.details.latest_version}) was made meanwhile. Check the shop for it.`);
      } else setMessage(e.message || "The check could not be saved.");
      setBusy(false);
    }
  }

  return (
    <div className="flex max-w-full flex-col items-end gap-1.5">
      {s.checked ? (
        <>
          <Link href={plan} className={`${ui.primary} min-w-0 max-w-full`}>
            <span className="truncate">Go to process plan</span>
            <ArrowRightIcon />
          </Link>
          <p className="text-xs text-muted">
            Checked for part model v{s.pm.version}
            {s.check?.checked_by ? ` by ${s.check.checked_by}` : ""}
            {when ? `, ${when}` : ""}
          </p>
        </>
      ) : (
        <>
          <button
            type="button"
            onClick={save}
            disabled={busy || s.empty}
            aria-describedby={s.empty ? "shop-check-why" : undefined}
            className={`${ui.primary} min-w-0 max-w-full`}
          >
            {s.empty && <LockIcon />}
            <span className="truncate">{busy ? "Saving…" : "Tools checked, go to process plan"}</span>
            {!s.empty && <ArrowRightIcon />}
          </button>
          {s.empty && (
            <p id="shop-check-why" className="text-xs text-muted">
              Add at least one tool and one machine first.
            </p>
          )}
        </>
      )}
      {message && (
        <p role="alert" className="max-w-sm text-right text-xs text-error">
          {message}
        </p>
      )}
    </div>
  );
}

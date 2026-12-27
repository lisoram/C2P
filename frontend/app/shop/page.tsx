"use client";

/**
 * Module 3 interim UI: set up your shop in two steps.
 *   1 · What we own       tools and machines the shop has (rarely changes)
 *   2 · What's free now    how many of them are usable today (changes often)
 * Everything talks to the backend through lib/api/shop.ts; the backend applies the rules.
 * The data (useShop) and the step-1 cards (ToolCollection) are shared with Profile.
 *
 * Dark Figma design ("Shop setup" frame): title row, the five totals, the two steps as tabs,
 * then the tools and machines tables as cards. Opened from a drawing (?drawing=), the shop
 * check button (components/shop/ShopCheckButton.tsx) saves that the shop was checked for the
 * drawing's newest part model and leads to its process plan.
 */

import { useState } from "react";

import AvailabilityEditor from "@/components/shop/AvailabilityEditor";
import LastUpdated from "@/components/shop/LastUpdated";
import ToolCollection, { ShopToolDetail } from "@/components/shop/ToolCollection";
import { useShop } from "@/components/shop/useShop";
import WarningsBanner from "@/components/shop/WarningsBanner";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { useStepLocks } from "@/components/shell/StepLock";
import ShopCheckButton, { ShopCheckNote } from "@/components/shop/ShopCheckButton";

type Tab = "owned" | "free";

/** One of the design's "Shop totals" cards. */
function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className={`${ui.card} min-w-0 px-4 py-3`}>
      <div className="font-display text-[22px] font-bold text-ink">{value}</div>
      <div className="text-xs text-muted">{label}</div>
    </div>
  );
}

export default function ShopPage() {
  const [tab, setTab] = useState<Tab>("owned");
  const data = useShop();
  const { shop, summary, warnings, tools, machines, error, loading, changed, setOpenTool } = data;
  // opened from a drawing (?drawing=, read by AppShell, also when only the query changes)
  const { drawingId } = useStepLocks();

  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1 basis-80 space-y-1.5">
            <h1 className={ui.title}>Shop setup</h1>
            <p className={ui.subtitle}>
              {shop ? shop.name : "Loading…"}
            </p>
            <LastUpdated summary={summary} />
          </div>
          {drawingId && (
            <div className="ml-auto flex max-w-full flex-wrap items-center justify-end gap-3">
              <ShopCheckButton drawingId={drawingId} />
            </div>
          )}
        </div>

        {drawingId && <ShopCheckNote drawingId={drawingId} />}
        {error && <Callout tone="error">{error}</Callout>}

        {summary && (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <Stat label="tool types" value={summary.tool_types_owned} />
            <Stat label="tools owned" value={summary.tools_owned_qty} />
            <Stat label="tools free now" value={summary.tools_available_qty} />
            <Stat label="machines owned" value={summary.machines_owned} />
            <Stat label="machines free now" value={summary.machines_available} />
          </div>
        )}

        <WarningsBanner warnings={warnings} onOpenTool={setOpenTool} />

        <div className="flex gap-2" role="tablist" aria-label="Shop setup steps">
          {(
            [
              ["owned", "1 · What we own"],
              ["free", "2 · What's free now"],
            ] as [Tab, string][]
          ).map(([key, label]) => (
            <button
              key={key}
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
              className={`rounded-lg border px-4 py-[9px] text-[13px] font-semibold text-ink transition-colors duration-200 ease-out focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light ${
                tab === key ? "border-accent bg-accent" : "border-line hover:border-accent"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {loading && !error && <p className="text-sm text-muted">Loading…</p>}

        {shop && !loading && tab === "owned" && (
          <ToolCollection data={data} />
        )}

        {shop && !loading && tab === "free" && (
          <div className="animate-fade-in">
            <AvailabilityEditor
              tools={tools}
              machines={machines}
              shopCode={shop.shop_code}
              onChanged={changed}
            />
          </div>
        )}

        <ShopToolDetail data={data} />
      </main>
    </div>
  );
}

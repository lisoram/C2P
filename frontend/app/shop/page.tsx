"use client";

/**
 * Module 3 interim UI: set up the shared shop in two steps.
 *   1 · What we own       tools and machines the shop has (rarely changes)
 *   2 · What's free now    how many of them are usable today (changes often)
 * Everything talks to the backend through lib/api/shop.ts; the backend applies the rules.
 *
 * Dark Figma design ("Shop setup" frame): title row, the five totals, the two steps as tabs,
 * then the tools and machines tables as cards. Opened from a drawing (?drawing=), the
 * design's "Plan the process" button leads to that drawing's process plan.
 */

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import AvailabilityEditor from "@/components/shop/AvailabilityEditor";
import CatalogueBrowser from "@/components/shop/CatalogueBrowser";
import LastUpdated from "@/components/shop/LastUpdated";
import NamePrompt, { ANONYMOUS, useUserName } from "@/components/shop/NamePrompt";
import { OwnedMachines, OwnedTools, StarterKitButton } from "@/components/shop/OwnedList";
import ToolDetailPanel from "@/components/shop/ToolDetailPanel";
import WarningsBanner from "@/components/shop/WarningsBanner";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import {
  describeError,
  getAllOwnedTools,
  getCatalogueMachines,
  getDefaultShop,
  getOwnedMachines,
  getStarterKits,
  getSummary,
  getWarnings,
  setToolOwned,
  type CatalogueMachine,
  type OwnedMachine,
  type OwnedTool,
  type Shop,
  type ShopSummary,
  type ShopWarning,
  type StarterKit,
} from "@/lib/api/shop";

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
  const [name, setName, nameLoaded] = useUserName();
  const userName = name ?? ANONYMOUS;
  const [tab, setTab] = useState<Tab>("owned");
  const [shop, setShop] = useState<Shop | null>(null);
  const [summary, setSummary] = useState<ShopSummary | null>(null);
  const [warnings, setWarnings] = useState<ShopWarning[]>([]);
  const [tools, setTools] = useState<OwnedTool[]>([]);
  const [machines, setMachines] = useState<OwnedMachine[]>([]);
  const [kits, setKits] = useState<StarterKit[]>([]);
  const [catalogueMachines, setCatalogueMachines] = useState<CatalogueMachine[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshKey, setRefreshKey] = useState(0);
  const [openTool, setOpenTool] = useState<string | null>(null);
  const [addingTools, setAddingTools] = useState(false);
  const [drawingId, setDrawingId] = useState<string | null>(null);

  // opened from a drawing (the icon bar's Shop setup step): "Plan the process" leads back to it
  useEffect(() => {
    setDrawingId(new URLSearchParams(window.location.search).get("drawing"));
  }, []);

  useEffect(() => {
    getDefaultShop().then(setShop).catch((e) => setError(describeError(e)));
    getStarterKits().then(setKits).catch(() => setKits([]));
  }, []);

  const load = useCallback(async () => {
    if (!shop) return;
    try {
      const [s, w, t, m, cm] = await Promise.all([
        getSummary(shop.shop_code),
        getWarnings(shop.shop_code),
        getAllOwnedTools(shop.shop_code),
        getOwnedMachines(shop.shop_code),
        getCatalogueMachines(),
      ]);
      setSummary(s);
      setWarnings(w);
      setTools(t);
      setMachines(m);
      setCatalogueMachines(cm);
      setError(null);
    } catch (e) {
      setError(describeError(e));
    } finally {
      setLoading(false);
    }
  }, [shop]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const changed = () => setRefreshKey((k) => k + 1);
  const ownedQty = (code: string) => tools.find((t) => t.tool_code === code)?.qty_owned ?? 0;

  async function addTool(code: string, addQty: number, ownedNow: number) {
    if (!shop) return;
    await setToolOwned(shop.shop_code, code, ownedNow + addQty, userName);
    changed();
  }

  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1 space-y-1.5">
            <h1 className={ui.title}>Shop setup</h1>
            <p className={ui.subtitle}>
              {shop ? shop.name : "Loading…"} · everyone works on this shop until logins exist
            </p>
            <LastUpdated summary={summary} />
          </div>
          <NamePrompt name={name} loaded={nameLoaded} onSave={setName} dark />
          {drawingId && (
            <Link href={`/drawings/${encodeURIComponent(drawingId)}/process-plan`} className={ui.primary}>
              Plan the process
            </Link>
          )}
        </div>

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
          <div className="space-y-5 animate-fade-in">
            <StarterKitButton kits={kits} shopCode={shop.shop_code} userName={userName} onChanged={changed} />

            <section className={`${ui.card} overflow-hidden`}>
              <div className={ui.cardHead}>
                <h2 className={ui.cardTitle}>
                  Tools <span className="text-[13px] font-normal text-muted">({tools.length} kinds)</span>
                </h2>
                <button
                  onClick={() => setAddingTools(!addingTools)}
                  aria-expanded={addingTools}
                  className="rounded text-[13px] font-semibold text-ink transition-colors duration-200 ease-out hover:text-accent-light focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light"
                >
                  {addingTools ? "Close catalogue" : "+ Add tools from the catalogue"}
                </button>
              </div>
              {addingTools && (
                <div className="border-b border-line bg-canvas/60 p-4 animate-fade-in">
                  <CatalogueBrowser
                    shopCode={shop.shop_code}
                    refreshKey={refreshKey}
                    onAdd={addTool}
                    onOpenTool={setOpenTool}
                  />
                </div>
              )}
              <OwnedTools
                tools={tools}
                shopCode={shop.shop_code}
                userName={userName}
                onChanged={changed}
                onOpenTool={setOpenTool}
              />
            </section>

            <section className={`${ui.card} overflow-hidden`}>
              <div className={ui.cardHead}>
                <h2 className={ui.cardTitle}>Machines</h2>
              </div>
              <OwnedMachines
                machines={machines}
                catalogue={catalogueMachines}
                shopCode={shop.shop_code}
                userName={userName}
                onChanged={changed}
              />
            </section>
          </div>
        )}

        {shop && !loading && tab === "free" && (
          <div className="animate-fade-in">
            <AvailabilityEditor
              tools={tools}
              machines={machines}
              shopCode={shop.shop_code}
              userName={userName}
              onChanged={changed}
            />
          </div>
        )}

        {openTool && (
          <ToolDetailPanel
            toolCode={openTool}
            ownedQty={ownedQty}
            onAdd={(code) => addTool(code, 1, ownedQty(code))}
            onClose={() => setOpenTool(null)}
          />
        )}
      </main>
    </div>
  );
}

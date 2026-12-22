"use client";

/**
 * Module 3 interim UI: set up the shared shop in two steps.
 *   1 · What we own       tools and machines the shop has (rarely changes)
 *   2 · What's free now    how many of them are usable today (changes often)
 * Everything talks to the backend through lib/api/shop.ts; the backend applies the rules.
 */

import { useCallback, useEffect, useState } from "react";

import AvailabilityEditor from "@/components/shop/AvailabilityEditor";
import CatalogueBrowser from "@/components/shop/CatalogueBrowser";
import LastUpdated from "@/components/shop/LastUpdated";
import NamePrompt, { ANONYMOUS, useUserName } from "@/components/shop/NamePrompt";
import { OwnedMachines, OwnedTools, StarterKitButton } from "@/components/shop/OwnedList";
import ToolDetailPanel from "@/components/shop/ToolDetailPanel";
import WarningsBanner from "@/components/shop/WarningsBanner";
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

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-lg border bg-white px-3 py-2">
      <div className="text-lg font-semibold text-slate-900">{value}</div>
      <div className="text-xs text-slate-500">{label}</div>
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
    <main className="mx-auto max-w-7xl space-y-4 p-6">
      <NamePrompt name={name} loaded={nameLoaded} onSave={setName} />

      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Shop setup</h1>
          <p className="text-sm text-slate-500">
            {shop ? shop.name : "Loading…"} · everyone works on this shop until logins exist
          </p>
        </div>
        <LastUpdated summary={summary} />
      </div>

      {error && <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}

      {summary && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
          <Stat label="tool types" value={summary.tool_types_owned} />
          <Stat label="tools owned" value={summary.tools_owned_qty} />
          <Stat label="tools free now" value={summary.tools_available_qty} />
          <Stat label="machines owned" value={summary.machines_owned} />
          <Stat label="machines free now" value={summary.machines_available} />
        </div>
      )}

      <WarningsBanner warnings={warnings} onOpenTool={setOpenTool} />

      <div className="flex gap-1 border-b">
        {(
          [
            ["owned", "1 · What we own"],
            ["free", "2 · What's free now"],
          ] as [Tab, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={`-mb-px rounded-t-lg border px-4 py-2 text-sm font-medium ${
              tab === key ? "border-b-white bg-white text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {loading && !error && <p className="text-slate-500">Loading…</p>}

      {shop && !loading && tab === "owned" && (
        <div className="space-y-6">
          <StarterKitButton kits={kits} shopCode={shop.shop_code} userName={userName} onChanged={changed} />

          <section className="space-y-2">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold text-slate-900">
                Tools <span className="text-sm font-normal text-slate-400">({tools.length} kinds)</span>
              </h2>
              <button
                onClick={() => setAddingTools(!addingTools)}
                className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700"
              >
                {addingTools ? "Close catalogue" : "+ Add tools from the catalogue"}
              </button>
            </div>
            {addingTools && (
              <div className="rounded-xl border bg-slate-50 p-3">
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

          <section className="space-y-2">
            <h2 className="text-lg font-semibold text-slate-900">Machines</h2>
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
        <AvailabilityEditor
          tools={tools}
          machines={machines}
          shopCode={shop.shop_code}
          userName={userName}
          onChanged={changed}
        />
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
  );
}

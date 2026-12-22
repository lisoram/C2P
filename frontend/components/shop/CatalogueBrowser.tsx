"use client";

/**
 * Step 1, adding tools: category tree on the left, filters on top, a paged table with
 * a qty box and Add. Rows the shop already owns show their count; Add buys more.
 */

import { useEffect, useState } from "react";

import {
  describeError,
  getToolCategories,
  searchTools,
  type ToolCategory,
  type ToolPage,
  type ToolSearch,
} from "@/lib/api/shop";

const PAGE_SIZE = 25;
const ISO_GROUPS = [
  ["", "Any material"],
  ["P", "P · steel"],
  ["M", "M · stainless"],
  ["K", "K · cast iron"],
  ["N", "N · aluminium, non-ferrous"],
  ["S", "S · heat-resistant, titanium"],
  ["H", "H · hardened steel"],
] as const;

type Filters = {
  category: string;
  toolType: string;
  q: string;
  dcMin: string;
  dcMax: string;
  thread: string;
  isoGroup: ToolSearch["iso_group"];
  sandvik: boolean;
};

const EMPTY: Filters = {
  category: "",
  toolType: "",
  q: "",
  dcMin: "",
  dcMax: "",
  thread: "",
  isoGroup: "",
  sandvik: false,
};

/** A typed number box value, or null when empty or not a number. */
function num(text: string): number | null {
  const n = Number(text);
  return text.trim() === "" || Number.isNaN(n) ? null : n;
}

export default function CatalogueBrowser({
  shopCode,
  refreshKey,
  onAdd,
  onOpenTool,
}: {
  shopCode: string;
  refreshKey: number;
  onAdd: (toolCode: string, addQty: number, ownedNow: number) => Promise<void>;
  onOpenTool: (toolCode: string) => void;
}) {
  const [categories, setCategories] = useState<ToolCategory[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [filters, setFilters] = useState<Filters>(EMPTY);
  const [debounced, setDebounced] = useState<Filters>(EMPTY);
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<ToolPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [qty, setQty] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    getToolCategories().then(setCategories).catch((e) => setError(describeError(e)));
  }, []);

  // typing waits 300 ms; everything else applies at once
  useEffect(() => {
    const t = setTimeout(() => setDebounced(filters), 300);
    return () => clearTimeout(t);
  }, [filters]);

  useEffect(() => setPage(1), [debounced]);

  useEffect(() => {
    let stale = false;
    searchTools({
      shop_code: shopCode,
      category: debounced.category || undefined,
      tool_type: debounced.toolType || undefined,
      q: debounced.q.trim() || undefined,
      dc_min: num(debounced.dcMin),
      dc_max: num(debounced.dcMax),
      thread: debounced.thread.trim() || undefined,
      iso_group: debounced.isoGroup || undefined,
      origin: debounced.sandvik ? "all" : "generic_standard",
      page,
      page_size: PAGE_SIZE,
    })
      .then((r) => {
        if (!stale) {
          setResult(r);
          setError(null);
        }
      })
      .catch((e) => !stale && setError(describeError(e)));
    return () => {
      stale = true;
    };
  }, [debounced, page, shopCode, refreshKey]);

  const set = (patch: Partial<Filters>) => setFilters((f) => ({ ...f, ...patch }));
  const pages = result ? Math.max(1, Math.ceil(result.total / PAGE_SIZE)) : 1;

  async function add(code: string, ownedNow: number) {
    const n = Number(qty[code] ?? "1");
    if (!Number.isInteger(n) || n < 1) {
      setError("Enter how many to add (1 or more).");
      return;
    }
    setBusy(code);
    try {
      await onAdd(code, n, ownedNow);
      setQty((q) => ({ ...q, [code]: "1" }));
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="grid gap-4 md:grid-cols-[230px_1fr]">
      {/* category tree */}
      <nav className="max-h-[560px] overflow-y-auto rounded-lg border bg-white p-2 text-sm">
        <button
          onClick={() => set({ category: "", toolType: "" })}
          className={`block w-full rounded px-2 py-1 text-left ${!filters.category ? "bg-slate-900 text-white" : "hover:bg-slate-50"}`}
        >
          All tools
        </button>
        {(categories ?? []).map((c) => (
          <div key={c.category}>
            <button
              onClick={() => {
                setOpen(open === c.category ? null : c.category);
                set({ category: c.category, toolType: "" });
              }}
              className={`mt-1 block w-full rounded px-2 py-1 text-left font-medium ${
                filters.category === c.category && !filters.toolType ? "bg-slate-900 text-white" : "hover:bg-slate-50"
              }`}
            >
              {open === c.category ? "▾" : "▸"} {c.label}
            </button>
            {open === c.category &&
              c.tool_types.map((t) => {
                const count = t.count_generic + (filters.sandvik ? t.count_vendor : 0);
                return (
                  <button
                    key={t.tool_type}
                    onClick={() => set({ category: c.category, toolType: t.tool_type })}
                    className={`block w-full rounded py-0.5 pl-6 pr-2 text-left text-xs ${
                      filters.toolType === t.tool_type ? "bg-slate-200 font-medium" : "hover:bg-slate-50"
                    } ${count === 0 ? "text-slate-400" : "text-slate-700"}`}
                  >
                    {t.name} <span className="text-slate-400">({count})</span>
                  </button>
                );
              })}
          </div>
        ))}
      </nav>

      <div className="min-w-0 space-y-3">
        {/* filters */}
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <input
            value={filters.q}
            onChange={(e) => set({ q: e.target.value })}
            placeholder="Search code or name, e.g. M8 or CNMG"
            className="min-w-[220px] flex-1 rounded-md border px-3 py-1.5"
          />
          <input
            value={filters.dcMin}
            onChange={(e) => set({ dcMin: e.target.value })}
            placeholder="Ø from"
            inputMode="decimal"
            className="w-20 rounded-md border px-2 py-1.5"
          />
          <input
            value={filters.dcMax}
            onChange={(e) => set({ dcMax: e.target.value })}
            placeholder="Ø to"
            inputMode="decimal"
            className="w-20 rounded-md border px-2 py-1.5"
          />
          <input
            value={filters.thread}
            onChange={(e) => set({ thread: e.target.value })}
            placeholder="Thread"
            className="w-20 rounded-md border px-2 py-1.5"
          />
          <select
            value={filters.isoGroup}
            onChange={(e) => set({ isoGroup: e.target.value as Filters["isoGroup"] })}
            className="rounded-md border px-2 py-1.5"
          >
            {ISO_GROUPS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
          <label className="flex items-center gap-1 text-xs text-slate-600">
            <input type="checkbox" checked={filters.sandvik} onChange={(e) => set({ sandvik: e.target.checked })} />
            Show Sandvik products
          </label>
          {JSON.stringify(filters) !== JSON.stringify(EMPTY) && (
            <button onClick={() => setFilters(EMPTY)} className="text-xs text-slate-500 hover:underline">
              Clear filters
            </button>
          )}
        </div>

        {error && <p className="rounded-md bg-red-50 p-2 text-sm text-red-700">{error}</p>}

        {/* results */}
        <div className="overflow-x-auto rounded-lg border bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Tool</th>
                <th className="px-3 py-2">Ø / thread</th>
                <th className="px-3 py-2">Owned</th>
                <th className="px-3 py-2 text-right">Add</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {result?.items.map((t) => (
                <tr key={t.tool_code} className={t.owned_qty > 0 ? "bg-green-50/40" : ""}>
                  <td className="px-3 py-1.5">
                    <button onClick={() => onOpenTool(t.tool_code)} className="text-left hover:underline">
                      <span className="block font-medium text-slate-900">{t.name}</span>
                      <span className="font-mono text-xs text-slate-500">{t.tool_code}</span>
                      {t.origin === "vendor" && (
                        <span className="ml-2 rounded bg-slate-100 px-1 text-xs text-slate-600">{t.vendor}</span>
                      )}
                    </button>
                  </td>
                  <td className="px-3 py-1.5 text-slate-600">
                    {t.thread_designation ?? (t.dc_mm != null ? `Ø${t.dc_mm}` : t.insert_iso_code ?? "—")}
                  </td>
                  <td className="px-3 py-1.5">
                    {t.owned_qty > 0 ? <span className="font-medium text-green-700">{t.owned_qty}</span> : "—"}
                  </td>
                  <td className="px-3 py-1.5">
                    <div className="flex items-center justify-end gap-1">
                      <input
                        type="number"
                        min={1}
                        aria-label={`How many ${t.tool_code} to add`}
                        value={qty[t.tool_code] ?? "1"}
                        onChange={(e) => setQty((q) => ({ ...q, [t.tool_code]: e.target.value }))}
                        className="w-16 rounded-md border px-2 py-1 text-right"
                      />
                      <button
                        onClick={() => add(t.tool_code, t.owned_qty)}
                        disabled={busy !== null}
                        className="rounded-md bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-700 disabled:opacity-40"
                      >
                        {busy === t.tool_code ? "…" : "Add"}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {result && result.items.length === 0 && (
            <p className="p-4 text-sm text-slate-400">No tools match these filters.</p>
          )}
          {!result && !error && <p className="p-4 text-sm text-slate-400">Loading…</p>}
        </div>

        {result && result.total > 0 && (
          <div className="flex items-center justify-between text-xs text-slate-500">
            <span>
              {result.total.toLocaleString("en-IN")} tool{result.total === 1 ? "" : "s"}
            </span>
            <span className="flex items-center gap-2">
              <button disabled={page <= 1} onClick={() => setPage(page - 1)} className="rounded border px-2 py-0.5 disabled:opacity-40">
                ← Prev
              </button>
              page {page} of {pages}
              <button disabled={page >= pages} onClick={() => setPage(page + 1)} className="rounded border px-2 py-0.5 disabled:opacity-40">
                Next →
              </button>
            </span>
          </div>
        )}
      </div>
    </div>
  );
}

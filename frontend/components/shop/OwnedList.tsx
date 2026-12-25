"use client";

/**
 * Step 1, what the shop owns: owned tools and machines with an editable owned count and
 * Remove, plus "Apply starter kit". The backend applies the rules (free follows owned,
 * clamping); this only shows what it answers.
 */

import { useMemo, useState } from "react";

import QtyInput from "@/components/shop/QtyInput";
import {
  addCustomMachine,
  applyKit,
  describeError,
  removeMachine,
  removeTool,
  setMachineOwned,
  setToolOwned,
  type CatalogueMachine,
  type OwnedMachine,
  type OwnedTool,
  type StarterKit,
} from "@/lib/api/shop";

import CustomMachineForm from "./CustomMachineForm";

type Common = { shopCode: string; userName: string; onChanged: () => void };

function Notice({ notice, onClose }: { notice: { ok: boolean; text: string } | null; onClose: () => void }) {
  if (!notice) return null;
  return (
    <div
      className={`flex items-start justify-between gap-2 rounded-md p-2 text-sm ${
        notice.ok ? "bg-green-50 text-green-800" : "bg-red-50 text-red-700"
      }`}
    >
      <span>{notice.text}</span>
      <button onClick={onClose} className="leading-none opacity-60 hover:opacity-100">
        ×
      </button>
    </div>
  );
}

function FreeCell({ owned, free }: { owned: number; free: number }) {
  return (
    <span className={free < owned ? "text-amber-700" : "text-slate-500"}>
      {free} of {owned} free
    </span>
  );
}

// ── starter kit ──────────────────────────────────────────────────────────────
export function StarterKitButton({ kits, shopCode, userName, onChanged }: Common & { kits: StarterKit[] }) {
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const kit = kits[0];
  if (!kit) return null;

  async function apply() {
    const sure = window.confirm(
      `Apply "${kit.name}"?\n\n${kit.description}\n\nIt adds what you don't have yet (${kit.tool_count} tools, ` +
        `${kit.machine_count} machines in the kit) and raises counts below the kit's. ` +
        "It never lowers a count you've set. You can remove things afterwards.",
    );
    if (!sure) return;
    setBusy(true);
    try {
      const r = await applyKit(shopCode, kit.kit_code, userName);
      const changed = r.tools_added + r.tools_updated + r.machines_added + r.machines_updated;
      setNotice({
        ok: true,
        text: changed
          ? `Kit applied: ${r.tools_added} tools added, ${r.tools_updated} raised; ` +
            `${r.machines_added} machines added, ${r.machines_updated} raised.`
          : "Nothing to change: the shop already has everything in the kit.",
      });
      onChanged();
    } catch (e) {
      setNotice({ ok: false, text: describeError(e) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2">
      <button
        onClick={apply}
        disabled={busy}
        className="rounded-md border border-slate-900 px-3 py-1.5 text-sm font-medium hover:bg-slate-50 disabled:opacity-40"
        title={kit.description}
      >
        {busy ? "Applying…" : `Apply starter kit: ${kit.name}`}
      </button>
      <Notice notice={notice} onClose={() => setNotice(null)} />
    </div>
  );
}

// ── owned tools ──────────────────────────────────────────────────────────────
const PAGE_SIZE = 50;

export function OwnedTools({
  tools,
  shopCode,
  userName,
  onChanged,
  onOpenTool,
}: Common & { tools: OwnedTool[]; onOpenTool: (code: string) => void }) {
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);

  const categories = useMemo(() => [...new Set(tools.map((t) => t.category))].sort(), [tools]);
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return tools.filter(
      (t) =>
        (!category || t.category === category) &&
        (!needle || t.tool_code.toLowerCase().includes(needle) || t.name.toLowerCase().includes(needle)),
    );
  }, [tools, q, category]);
  const pages = Math.max(1, Math.ceil(shown.length / PAGE_SIZE));
  const current = Math.min(page, pages);

  async function run(code: string, action: () => Promise<string | null>) {
    setBusy(code);
    try {
      const text = await action();
      setNotice(text ? { ok: true, text } : null);
      onChanged();
    } catch (e) {
      setNotice({ ok: false, text: describeError(e) });
    } finally {
      setBusy(null);
    }
  }

  const setOwned = (t: OwnedTool, qty: number) =>
    run(t.tool_code, async () => {
      const row = await setToolOwned(shopCode, t.tool_code, qty, userName);
      return row.clamped
        ? `${t.tool_code}: you now own ${row.qty_owned}, so the free count was lowered to ${row.qty_available}.`
        : null;
    });

  const remove = (t: OwnedTool) => {
    if (!window.confirm(`Remove ${t.name} (${t.tool_code}) from the shop?`)) return;
    run(t.tool_code, async () => {
      await removeTool(shopCode, t.tool_code, userName);
      return `Removed ${t.tool_code}.`;
    });
  };

  if (tools.length === 0) {
    return <p className="rounded-lg border bg-white p-4 text-sm text-slate-400">No tools yet. Add some from the catalogue below, or apply the starter kit.</p>;
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <input
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setPage(1);
          }}
          placeholder="Search owned tools"
          className="min-w-[200px] flex-1 rounded-md border px-3 py-1.5"
        />
        <select
          value={category}
          onChange={(e) => {
            setCategory(e.target.value);
            setPage(1);
          }}
          className="rounded-md border px-2 py-1.5"
        >
          <option value="">All categories</option>
          {categories.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
      </div>
      <Notice notice={notice} onClose={() => setNotice(null)} />
      <div className="overflow-x-auto rounded-lg border bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-3 py-2">Tool</th>
              <th className="px-3 py-2">Owned</th>
              <th className="px-3 py-2">Free now</th>
              <th className="px-3 py-2" />
            </tr>
          </thead>
          <tbody className="divide-y">
            {shown.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE).map((t) => (
              <tr key={t.tool_code}>
                <td className="px-3 py-1.5">
                  <button onClick={() => onOpenTool(t.tool_code)} className="text-left hover:underline">
                    <span className="block text-slate-900">{t.name}</span>
                    <span className="font-mono text-xs text-slate-500">{t.tool_code}</span>
                  </button>
                </td>
                <td className="px-3 py-1.5">
                  <QtyInput
                    label={`Owned ${t.tool_code}`}
                    value={t.qty_owned}
                    disabled={busy === t.tool_code}
                    onCommit={(n) => setOwned(t, n)}
                  />
                </td>
                <td className="px-3 py-1.5 text-xs">
                  <FreeCell owned={t.qty_owned} free={t.qty_available} />
                </td>
                <td className="px-3 py-1.5 text-right">
                  <button
                    onClick={() => remove(t)}
                    disabled={busy === t.tool_code}
                    className="text-xs text-red-600 hover:underline disabled:opacity-40"
                  >
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {shown.length === 0 && <p className="p-4 text-sm text-slate-400">No owned tools match.</p>}
      </div>
      {shown.length > PAGE_SIZE && (
        <div className="flex items-center justify-end gap-2 text-xs text-slate-500">
          <button disabled={current <= 1} onClick={() => setPage(current - 1)} className="rounded border px-2 py-0.5 disabled:opacity-40">
            ← Prev
          </button>
          page {current} of {pages}
          <button disabled={current >= pages} onClick={() => setPage(current + 1)} className="rounded border px-2 py-0.5 disabled:opacity-40">
            Next →
          </button>
        </div>
      )}
    </div>
  );
}

// ── owned machines ───────────────────────────────────────────────────────────
export function OwnedMachines({
  machines,
  catalogue,
  shopCode,
  userName,
  onChanged,
}: Common & { machines: OwnedMachine[]; catalogue: CatalogueMachine[] }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [pick, setPick] = useState("");
  const [pickQty, setPickQty] = useState("1");
  const [custom, setCustom] = useState(false);
  const owned = new Map(machines.map((m) => [m.machine_code, m.qty_owned]));

  async function run(code: string, action: () => Promise<string | null>) {
    setBusy(code);
    try {
      const text = await action();
      setNotice(text ? { ok: true, text } : null);
      onChanged();
    } catch (e) {
      setNotice({ ok: false, text: describeError(e) });
    } finally {
      setBusy(null);
    }
  }

  const label = (m: { make?: string | null; model?: string | null; machine_code: string }) =>
    [m.make, m.model].filter(Boolean).join(" ") || m.machine_code;

  const setOwned = (m: OwnedMachine, qty: number) =>
    run(m.machine_code, async () => {
      const row = await setMachineOwned(shopCode, m.machine_code, qty, userName);
      return row.clamped
        ? `${label(m)}: you now own ${row.qty_owned}, so the free count was lowered to ${row.qty_available}.`
        : null;
    });

  const remove = (m: OwnedMachine) => {
    if (!window.confirm(`Remove ${label(m)} from the shop?`)) return;
    run(m.machine_code, async () => {
      await removeMachine(shopCode, m.machine_code, userName);
      return `Removed ${label(m)}.`;
    });
  };

  const addFromCatalogue = () => {
    const n = Number(pickQty);
    if (!pick || !Number.isInteger(n) || n < 1) return;
    run(pick, async () => {
      // "add 2 more" of a machine already owned raises its count
      const row = await setMachineOwned(shopCode, pick, (owned.get(pick) ?? 0) + n, userName);
      setPick("");
      setPickQty("1");
      return `${label(row)}: the shop now owns ${row.qty_owned}.`;
    });
  };

  return (
    <div className="space-y-3">
      <Notice notice={notice} onClose={() => setNotice(null)} />
      {machines.length === 0 ? (
        <p className="rounded-lg border bg-white p-4 text-sm text-slate-400">No machines yet.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border bg-white">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Machine</th>
                <th className="px-3 py-2">Type</th>
                <th className="px-3 py-2">Owned</th>
                <th className="px-3 py-2">Free now</th>
                <th className="px-3 py-2" />
              </tr>
            </thead>
            <tbody className="divide-y">
              {machines.map((m) => (
                <tr key={m.machine_code}>
                  <td className="px-3 py-1.5">
                    <span className="block text-slate-900">{label(m)}</span>
                    <span className="font-mono text-xs text-slate-500">{m.machine_code}</span>
                    {m.origin === "user_entered" && (
                      <span className="ml-2 rounded bg-amber-100 px-1 text-xs text-amber-800" title="Rocetri hasn't verified these specs">
                        user entered
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-1.5 text-xs text-slate-600">{m.machine_type_name}</td>
                  <td className="px-3 py-1.5">
                    <QtyInput
                      label={`Owned ${m.machine_code}`}
                      value={m.qty_owned}
                      disabled={busy === m.machine_code}
                      onCommit={(n) => setOwned(m, n)}
                    />
                  </td>
                  <td className="px-3 py-1.5 text-xs">
                    <FreeCell owned={m.qty_owned} free={m.qty_available} />
                  </td>
                  <td className="px-3 py-1.5 text-right">
                    <button
                      onClick={() => remove(m)}
                      disabled={busy === m.machine_code}
                      className="text-xs text-red-600 hover:underline disabled:opacity-40"
                    >
                      Remove
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2 rounded-lg border bg-white p-3 text-sm">
        <span className="text-slate-600">Add a machine:</span>
        <select value={pick} onChange={(e) => setPick(e.target.value)} className="min-w-[240px] rounded-md border px-2 py-1.5">
          <option value="">Choose from the list…</option>
          {catalogue.map((m) => (
            <option key={m.machine_code} value={m.machine_code}>
              {label(m)} · {m.machine_type_name}
              {owned.has(m.machine_code) ? ` (owned: ${owned.get(m.machine_code)})` : ""}
            </option>
          ))}
        </select>
        <input
          type="number"
          min={1}
          aria-label="How many machines to add"
          value={pickQty}
          onChange={(e) => setPickQty(e.target.value)}
          className="w-16 rounded-md border px-2 py-1.5 text-right"
        />
        <button
          onClick={addFromCatalogue}
          disabled={!pick || busy !== null}
          className="rounded-md bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-700 disabled:opacity-40"
        >
          Add
        </button>
        <button onClick={() => setCustom(!custom)} className="ml-auto text-xs text-blue-700 hover:underline">
          {custom ? "Hide" : "My machine isn't in the list"}
        </button>
      </div>

      {custom && (
        <CustomMachineForm
          onCancel={() => setCustom(false)}
          onSubmit={async (body) => {
            const row = await addCustomMachine(shopCode, body, userName);
            setCustom(false);
            setNotice({ ok: true, text: `Added ${label(row)} (${row.machine_code}).` });
            onChanged();
          }}
        />
      )}
    </div>
  );
}

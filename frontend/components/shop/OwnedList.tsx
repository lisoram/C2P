"use client";

/**
 * Step 1, what the shop owns: owned tools and machines with an editable owned count and
 * Remove, plus "Apply starter kit". The backend applies the rules (free follows owned,
 * clamping); this only shows what it answers.
 */

import { useMemo, useState } from "react";

import QtyInput from "@/components/shop/QtyInput";
import { ui } from "@/components/ui/design";
import { ErrorIcon, OkIcon } from "@/components/ui/icons";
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

function Notice({
  notice,
  onClose,
  className = "",
}: {
  notice: { ok: boolean; text: string } | null;
  onClose: () => void;
  className?: string;
}) {
  if (!notice) return null;
  const Icon = notice.ok ? OkIcon : ErrorIcon;
  return (
    <div
      role={notice.ok ? "status" : "alert"}
      className={`flex items-start gap-2 rounded-[10px] border px-3 py-2 text-sm text-ink animate-fade-in ${
        notice.ok ? "border-ok/30 bg-ok/[0.06]" : "border-error/50 bg-error/[0.07]"
      } ${className}`}
    >
      <Icon className={`mt-0.5 ${notice.ok ? "text-ok" : "text-error"}`} />
      {!notice.ok && <span className="font-semibold text-error">Error:</span>}
      <span className="min-w-0 flex-1">{notice.text}</span>
      <button onClick={onClose} aria-label="Close" className="leading-none text-muted hover:text-ink">
        ×
      </button>
    </div>
  );
}

function FreeCell({ owned, free }: { owned: number; free: number }) {
  return (
    <span className={free === 0 && owned > 0 ? "font-semibold text-accent-light" : free < owned ? "text-caution" : "text-ink"}>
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
        className={ui.secondary}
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
    return <p className="p-4 text-sm text-muted">No tools yet. Add some from the catalogue (above), or apply the starter kit.</p>;
  }

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3 text-sm">
        <input
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setPage(1);
          }}
          placeholder="Search owned tools"
          className={`min-w-[200px] flex-1 ${ui.input}`}
        />
        <select
          value={category}
          onChange={(e) => {
            setCategory(e.target.value);
            setPage(1);
          }}
          className={ui.input}
        >
          <option value="">All categories</option>
          {categories.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
      </div>
      <Notice notice={notice} onClose={() => setNotice(null)} className="mx-4 mt-3" />
      <div className="overflow-x-auto">
        <table className={ui.table}>
          <thead className={ui.thead}>
            <tr>
              <th className={ui.th}>Tool</th>
              <th className={`${ui.th} w-[220px]`}>Category</th>
              <th className={`${ui.th} w-[120px]`}>Owned</th>
              <th className={`${ui.th} w-[130px]`}>Free now</th>
              <th className={`${ui.th} w-[90px]`} />
            </tr>
          </thead>
          <tbody>
            {shown.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE).map((t) => (
              <tr key={t.tool_code} className={ui.row}>
                <td className={ui.td}>
                  <button onClick={() => onOpenTool(t.tool_code)} className="text-left transition-colors duration-200 ease-out hover:text-accent-light">
                    <span className="block">{t.name}</span>
                    <span className="font-mono text-xs text-muted">{t.tool_code}</span>
                  </button>
                </td>
                <td className={ui.td}>{t.category.replace(/_/g, " ")}</td>
                <td className={ui.td}>
                  <QtyInput
                    label={`Owned ${t.tool_code}`}
                    value={t.qty_owned}
                    disabled={busy === t.tool_code}
                    onCommit={(n) => setOwned(t, n)}
                  />
                </td>
                <td className={ui.td}>
                  <FreeCell owned={t.qty_owned} free={t.qty_available} />
                </td>
                <td className={`${ui.td} text-right`}>
                  <button
                    onClick={() => remove(t)}
                    disabled={busy === t.tool_code}
                    className="rounded text-xs text-error transition-colors duration-200 ease-out hover:underline disabled:opacity-40"
                  >
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {shown.length === 0 && <p className="p-4 text-sm text-muted">No owned tools match.</p>}
      </div>
      {shown.length > PAGE_SIZE && (
        <div className="flex items-center justify-end gap-2 border-t border-line px-4 py-2 text-xs text-muted">
          <button disabled={current <= 1} onClick={() => setPage(current - 1)} className={ui.small}>
            ← Prev
          </button>
          page {current} of {pages}
          <button disabled={current >= pages} onClick={() => setPage(current + 1)} className={ui.small}>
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
    <div>
      <Notice notice={notice} onClose={() => setNotice(null)} className="mx-4 mt-3" />
      {machines.length === 0 ? (
        <p className="p-4 text-sm text-muted">No machines yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className={ui.table}>
            <thead className={ui.thead}>
              <tr>
                <th className={ui.th}>Machine</th>
                <th className={`${ui.th} w-[220px]`}>Type</th>
                <th className={`${ui.th} w-[120px]`}>Owned</th>
                <th className={`${ui.th} w-[130px]`}>Free now</th>
                <th className={`${ui.th} w-[90px]`} />
              </tr>
            </thead>
            <tbody>
              {machines.map((m) => (
                <tr key={m.machine_code} className={ui.row}>
                  <td className={ui.td}>
                    <span className="block">{label(m)}</span>
                    <span className="font-mono text-xs text-muted">{m.machine_code}</span>
                    {m.origin === "user_entered" && (
                      <span className="ml-2 rounded bg-caution/15 px-1 text-xs text-caution" title="Rocetri hasn't verified these specs">
                        user entered
                      </span>
                    )}
                  </td>
                  <td className={ui.td}>{m.machine_type_name}</td>
                  <td className={ui.td}>
                    <QtyInput
                      label={`Owned ${m.machine_code}`}
                      value={m.qty_owned}
                      disabled={busy === m.machine_code}
                      onCommit={(n) => setOwned(m, n)}
                    />
                  </td>
                  <td className={ui.td}>
                    <FreeCell owned={m.qty_owned} free={m.qty_available} />
                  </td>
                  <td className={`${ui.td} text-right`}>
                    <button
                      onClick={() => remove(m)}
                      disabled={busy === m.machine_code}
                      className="rounded text-xs text-error transition-colors duration-200 ease-out hover:underline disabled:opacity-40"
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

      <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-3 text-sm">
        <span className="text-[13px] font-semibold text-ink">+ Add a machine:</span>
        <select value={pick} onChange={(e) => setPick(e.target.value)} className={`min-w-[240px] ${ui.input}`}>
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
          className={`w-16 text-right ${ui.input}`}
        />
        <button
          onClick={addFromCatalogue}
          disabled={!pick || busy !== null}
          className={ui.smallPrimary + " !px-4 !py-2 !text-sm"}
        >
          Add
        </button>
        <button onClick={() => setCustom(!custom)} className={`ml-auto text-xs ${ui.link}`}>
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

"use client";

/**
 * Step 2, what's free now: one row per owned item with a "free X of Y" stepper and a
 * reason (shown when X < Y). Edits stay local until "Save changes", which sends them all
 * in one PATCH; the backend checks every row and saves all or nothing.
 */

import { useMemo, useState } from "react";

import {
  ApiError,
  describeError,
  MACHINE_REASONS,
  markEverythingFree,
  saveAvailability,
  TOOL_REASONS,
  type MachineReason,
  type OwnedMachine,
  type OwnedTool,
  type ToolReason,
} from "@/lib/api/shop";

type Kind = "tool" | "machine";
type Item = {
  kind: Kind;
  code: string;
  name: string;
  group: string;
  owned: number;
  free: number;
  reason: string | null;
};
type Edit = { free: number; reason: string | null };

const key = (kind: Kind, code: string) => `${kind}:${code}`;

function toItems(tools: OwnedTool[], machines: OwnedMachine[]): Item[] {
  return [
    ...tools.map((t) => ({
      kind: "tool" as const,
      code: t.tool_code,
      name: t.name,
      group: t.category,
      owned: t.qty_owned,
      free: t.qty_available,
      reason: t.unavailable_reason ?? null,
    })),
    ...machines.map((m) => ({
      kind: "machine" as const,
      code: m.machine_code,
      name: [m.make, m.model].filter(Boolean).join(" ") || m.machine_code,
      group: m.machine_type_name,
      owned: m.qty_owned,
      free: m.qty_available,
      reason: m.unavailable_reason ?? null,
    })),
  ];
}

export default function AvailabilityEditor({
  tools,
  machines,
  shopCode,
  userName,
  onChanged,
}: {
  tools: OwnedTool[];
  machines: OwnedMachine[];
  shopCode: string;
  userName: string;
  onChanged: () => void;
}) {
  const items = useMemo(() => toItems(tools, machines), [tools, machines]);
  const [edits, setEdits] = useState<Record<string, Edit>>({});
  const [q, setQ] = useState("");
  const [onlyBusy, setOnlyBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string; rows?: string[] } | null>(null);

  const current = (i: Item): Edit => edits[key(i.kind, i.code)] ?? { free: i.free, reason: i.reason };

  function change(i: Item, next: Edit) {
    const free = Math.max(0, Math.min(i.owned, next.free));
    const reason = free < i.owned ? next.reason : null;
    setEdits((all) => {
      const copy = { ...all };
      const k = key(i.kind, i.code);
      if (free === i.free && (free === i.owned || reason === i.reason)) delete copy[k];
      else copy[k] = { free, reason };
      return copy;
    });
  }

  const pending = Object.keys(edits).length;
  const needle = q.trim().toLowerCase();
  const visible = (kind: Kind) =>
    items.filter(
      (i) =>
        i.kind === kind &&
        (!needle || i.code.toLowerCase().includes(needle) || i.name.toLowerCase().includes(needle)) &&
        (!onlyBusy || current(i).free < i.owned || edits[key(i.kind, i.code)]),
    );

  async function save() {
    const changed = items.filter((i) => edits[key(i.kind, i.code)]);
    const row = (i: Item) => {
      const e = edits[key(i.kind, i.code)];
      return { qty_available: e.free, unavailable_reason: e.free < i.owned ? e.reason : null };
    };
    setSaving(true);
    setMessage(null);
    try {
      const r = await saveAvailability(
        shopCode,
        changed
          .filter((i) => i.kind === "tool")
          .map((i) => ({ tool_code: i.code, ...row(i), unavailable_reason: row(i).unavailable_reason as ToolReason | null })),
        changed
          .filter((i) => i.kind === "machine")
          .map((i) => ({ machine_code: i.code, ...row(i), unavailable_reason: row(i).unavailable_reason as MachineReason | null })),
        userName,
      );
      setEdits({});
      setMessage({ ok: true, text: `Saved: ${r.tools_changed} tool(s) and ${r.machines_changed} machine(s) changed.` });
      onChanged();
    } catch (e) {
      // the backend lists every bad row; nothing was saved
      const rows: string[] = [];
      if (e instanceof ApiError) {
        for (const n of (e.details.not_owned as { code: string }[] | undefined) ?? [])
          rows.push(`${n.code}: no longer owned (someone removed it)`);
        for (const o of (e.details.out_of_range as { code: string; qty_available: number; qty_owned: number }[] | undefined) ?? [])
          rows.push(`${o.code}: ${o.qty_available} free but only ${o.qty_owned} owned`);
      }
      setMessage({ ok: false, text: `Nothing was saved. ${describeError(e)}`, rows });
    } finally {
      setSaving(false);
    }
  }

  async function reset() {
    if (!window.confirm("Mark everything free? Every owned tool and machine becomes fully available.")) return;
    setSaving(true);
    setMessage(null);
    try {
      const r = await markEverythingFree(shopCode, userName);
      setEdits({});
      setMessage({
        ok: true,
        text:
          r.tools_changed + r.machines_changed
            ? `Everything is free now (${r.tools_changed} tool(s) and ${r.machines_changed} machine(s) changed).`
            : "Everything was already free.",
      });
      onChanged();
    } catch (e) {
      setMessage({ ok: false, text: describeError(e) });
    } finally {
      setSaving(false);
    }
  }

  function renderSection(kind: Kind, title: string) {
    const rows = visible(kind);
    const reasons = kind === "tool" ? TOOL_REASONS : MACHINE_REASONS;
    return (
      <section className="space-y-2">
        <h3 className="text-sm font-semibold text-slate-800">
          {title} <span className="font-normal text-slate-400">({rows.length})</span>
        </h3>
        {rows.length === 0 ? (
          <p className="rounded-lg border bg-white p-3 text-sm text-slate-400">Nothing to show.</p>
        ) : (
          <div className="overflow-x-auto rounded-lg border bg-white">
            <table className="w-full text-left text-sm">
              <tbody className="divide-y">
                {rows.map((i) => {
                  const e = current(i);
                  const edited = Boolean(edits[key(i.kind, i.code)]);
                  return (
                    <tr key={i.code} className={edited ? "bg-blue-50" : e.free < i.owned ? "bg-amber-50/40" : ""}>
                      <td className="px-3 py-1.5">
                        <span className="block text-slate-900">{i.name}</span>
                        <span className="font-mono text-xs text-slate-500">{i.code}</span>
                        <span className="ml-2 text-xs text-slate-400">{i.group}</span>
                      </td>
                      <td className="whitespace-nowrap px-3 py-1.5">
                        <span className="inline-flex items-center gap-1">
                          <button
                            aria-label={`One fewer free ${i.code}`}
                            disabled={e.free <= 0}
                            onClick={() => change(i, { ...e, free: e.free - 1 })}
                            className="h-7 w-7 rounded border hover:bg-slate-50 disabled:opacity-30"
                          >
                            −
                          </button>
                          <span className="w-24 text-center">
                            free <b>{e.free}</b> of {i.owned}
                          </span>
                          <button
                            aria-label={`One more free ${i.code}`}
                            disabled={e.free >= i.owned}
                            onClick={() => change(i, { ...e, free: e.free + 1 })}
                            className="h-7 w-7 rounded border hover:bg-slate-50 disabled:opacity-30"
                          >
                            +
                          </button>
                        </span>
                      </td>
                      <td className="px-3 py-1.5">
                        {e.free < i.owned && (
                          <select
                            aria-label={`Why some ${i.code} aren't free`}
                            value={e.reason ?? ""}
                            onChange={(ev) => change(i, { ...e, reason: ev.target.value || null })}
                            className="rounded-md border px-2 py-1 text-xs"
                          >
                            <option value="">Reason (other)</option>
                            {reasons.map((r) => (
                              <option key={r.value} value={r.value}>
                                {r.label}
                              </option>
                            ))}
                          </select>
                        )}
                      </td>
                      <td className="px-3 py-1.5 text-right">
                        {e.free < i.owned && (
                          <button
                            onClick={() => change(i, { free: i.owned, reason: null })}
                            className="text-xs text-slate-500 hover:underline"
                          >
                            all free
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    );
  }

  if (items.length === 0) {
    return (
      <p className="rounded-lg border bg-white p-4 text-sm text-slate-400">
        The shop owns nothing yet. Add tools and machines in &ldquo;1 · What we own&rdquo; first.
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <div className="sticky top-[var(--app-header-h)] z-10 flex flex-wrap items-center gap-2 rounded-lg border bg-white/95 p-2 text-sm shadow-sm backdrop-blur">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search tools and machines"
          className="min-w-[200px] flex-1 rounded-md border px-3 py-1.5"
        />
        <label className="flex items-center gap-1 text-xs text-slate-600">
          <input type="checkbox" checked={onlyBusy} onChange={(e) => setOnlyBusy(e.target.checked)} />
          Only items not fully free
        </label>
        <button
          onClick={() => setEdits({})}
          disabled={!pending || saving}
          className="rounded-md border px-3 py-1.5 hover:bg-slate-50 disabled:opacity-40"
        >
          Discard
        </button>
        <button
          onClick={save}
          disabled={!pending || saving}
          className="rounded-md bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-700 disabled:opacity-40"
        >
          {saving ? "Saving…" : `Save changes${pending ? ` (${pending})` : ""}`}
        </button>
        <button
          onClick={reset}
          disabled={saving}
          className="rounded-md border border-green-700 px-3 py-1.5 text-green-800 hover:bg-green-50 disabled:opacity-40"
        >
          Mark everything free
        </button>
      </div>

      {message && (
        <div className={`rounded-md p-2 text-sm ${message.ok ? "bg-green-50 text-green-800" : "bg-red-50 text-red-700"}`}>
          {message.text}
          {message.rows && message.rows.length > 0 && (
            <ul className="mt-1 list-disc pl-5">
              {message.rows.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {renderSection("machine", "Machines")}
      {renderSection("tool", "Tools")}
    </div>
  );
}

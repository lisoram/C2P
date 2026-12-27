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

import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { askConfirm } from "@/components/ui/ConfirmDialog";

const stepBtn =
  "h-7 w-7 rounded-md border border-line bg-canvas text-ink transition-colors duration-200 ease-out hover:border-accent disabled:opacity-30 disabled:hover:border-line";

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
  onChanged,
}: {
  tools: OwnedTool[];
  machines: OwnedMachine[];
  shopCode: string;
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
    if (!(await askConfirm("Mark everything free? Every owned tool and machine becomes fully available.", { confirmLabel: "Mark all free" }))) return;
    setSaving(true);
    setMessage(null);
    try {
      const r = await markEverythingFree(shopCode);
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
      <section className={`${ui.card} overflow-hidden`}>
        <div className={ui.cardHead}>
          <h3 className={ui.cardTitle}>
            {title} <span className="text-[13px] font-normal text-muted">({rows.length})</span>
          </h3>
        </div>
        {rows.length === 0 ? (
          <p className="p-4 text-sm text-muted">Nothing to show.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className={ui.table}>
              <thead className={ui.thead}>
                <tr>
                  <th className={ui.th}>{kind === "tool" ? "Tool" : "Machine"}</th>
                  <th className={`${ui.th} w-[200px]`}>{kind === "tool" ? "Category" : "Type"}</th>
                  <th className={`${ui.th} w-[80px]`}>Owned</th>
                  <th className={`${ui.th} w-[190px]`}>Free now</th>
                  <th className={`${ui.th} w-[200px]`}>Why not free</th>
                  <th className={`${ui.th} w-[80px]`} />
                </tr>
              </thead>
              <tbody>
                {rows.map((i) => {
                  const e = current(i);
                  const edited = Boolean(edits[key(i.kind, i.code)]);
                  return (
                    <tr
                      key={i.code}
                      className={`${ui.row} ${edited ? "bg-info/[0.06]" : e.free < i.owned ? "bg-caution/[0.07]" : ""}`}
                    >
                      <td className={ui.td}>
                        <span className="block">{i.name}</span>
                        <span className="font-mono text-xs text-muted">{i.code}</span>
                        {edited && <span className="ml-2 text-xs font-semibold text-info">changed, not saved</span>}
                      </td>
                      <td className={ui.td}>{i.group.replace(/_/g, " ")}</td>
                      <td className={ui.td}>{i.owned}</td>
                      <td className={`${ui.td} whitespace-nowrap`}>
                        <span className="inline-flex items-center gap-1.5">
                          <button
                            aria-label={`One fewer free ${i.code}`}
                            disabled={e.free <= 0}
                            onClick={() => change(i, { ...e, free: e.free - 1 })}
                            className={stepBtn}
                          >
                            −
                          </button>
                          <span className={`w-20 text-center ${e.free === 0 ? "font-semibold text-accent-light" : ""}`}>
                            <b>{e.free}</b> of {i.owned}
                          </span>
                          <button
                            aria-label={`One more free ${i.code}`}
                            disabled={e.free >= i.owned}
                            onClick={() => change(i, { ...e, free: e.free + 1 })}
                            className={stepBtn}
                          >
                            +
                          </button>
                        </span>
                      </td>
                      <td className={ui.td}>
                        {e.free < i.owned && (
                          <select
                            aria-label={`Why some ${i.code} aren't free`}
                            value={e.reason ?? ""}
                            onChange={(ev) => change(i, { ...e, reason: ev.target.value || null })}
                            className={ui.inputSmall}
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
                      <td className={`${ui.td} text-right`}>
                        {e.free < i.owned && (
                          <button onClick={() => change(i, { free: i.owned, reason: null })} className={`text-xs ${ui.link}`}>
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
      <p className={`${ui.card} p-4 text-sm text-muted`}>
        The shop owns nothing yet. Add tools and machines in &ldquo;1 · What we own&rdquo; first.
      </p>
    );
  }

  return (
    <div className="space-y-5">
      <div className="sticky top-[calc(var(--app-header-h)+12px)] z-10 flex flex-wrap items-center gap-2 rounded-xl border border-line bg-surface/95 p-3 text-sm shadow-lg shadow-black/30 backdrop-blur">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search tools and machines"
          className={`min-w-[200px] flex-1 ${ui.input}`}
        />
        <label className="flex items-center gap-1.5 text-xs text-muted">
          <input type="checkbox" checked={onlyBusy} onChange={(e) => setOnlyBusy(e.target.checked)} className="accent-accent" />
          Only items not fully free
        </label>
        <button onClick={() => setEdits({})} disabled={!pending || saving} className={ui.secondary}>
          Discard
        </button>
        <button onClick={reset} disabled={saving} className={ui.secondary}>
          Mark everything free
        </button>
        <button onClick={save} disabled={!pending || saving} className={ui.primary}>
          {saving ? "Saving…" : `Save changes${pending ? ` (${pending})` : ""}`}
        </button>
      </div>

      {message && (
        <Callout tone={message.ok ? "ok" : "error"} label={message.ok ? "" : undefined}>
          {message.text}
          {message.rows && message.rows.length > 0 && (
            <ul className="mt-1 list-disc pl-5">
              {message.rows.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
        </Callout>
      )}

      {renderSection("tool", "Tools")}
      {renderSection("machine", "Machines")}
    </div>
  );
}

"use client";

/**
 * Side panel for one catalogue tool: its main data, what it's used for, and the holders
 * (for an insert) or inserts (for a holder) that fit it, each addable in one click.
 */

import { useEffect, useState } from "react";

import { describeError, getToolDetail, type ToolDetail } from "@/lib/api/shop";

const DIMENSIONS: [keyof ToolDetail, string, string][] = [
  ["dc_mm", "Cutting Ø", "mm"],
  ["lu_mm", "Usable length", "mm"],
  ["oal_mm", "Overall length", "mm"],
  ["nof", "Flutes", ""],
  ["re_mm", "Corner radius", "mm"],
  ["thread_designation", "Thread", ""],
  ["thread_class", "Thread class", ""],
  ["insert_iso_code", "Insert ISO code", ""],
  ["insert_interface", "Insert interface", ""],
  ["substrate_code", "Material", ""],
  ["coating", "Coating", ""],
  ["grade_class", "Grade", ""],
  ["standard_ref", "Standard", ""],
  ["vendor_ordering_code", "Vendor ordering code", ""],
];

export default function ToolDetailPanel({
  toolCode,
  ownedQty,
  onAdd,
  onClose,
}: {
  toolCode: string;
  ownedQty: (code: string) => number;
  onAdd: (code: string) => Promise<void>;
  onClose: () => void;
}) {
  const [tool, setTool] = useState<ToolDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    setTool(null);
    setError(null);
    getToolDetail(toolCode).then(setTool).catch((e) => setError(describeError(e)));
  }, [toolCode]);

  async function add(code: string) {
    setBusy(code);
    try {
      await onAdd(code);
    } finally {
      setBusy(null);
    }
  }

  function addButton(code: string) {
    const owned = ownedQty(code);
    if (owned > 0) return <span className="text-xs text-green-700">owned: {owned}</span>;
    return (
      <button
        onClick={() => add(code)}
        disabled={busy !== null}
        className="rounded-md border px-2 py-0.5 text-xs hover:bg-slate-50 disabled:opacity-40"
      >
        {busy === code ? "Adding…" : "+ Add 1"}
      </button>
    );
  }

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/30" onClick={onClose}>
      <aside
        onClick={(e) => e.stopPropagation()}
        className="h-full w-full max-w-lg space-y-4 overflow-y-auto bg-white p-5 shadow-xl"
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="font-mono text-xs text-slate-500">{toolCode}</p>
            <h2 className="text-lg font-semibold text-slate-900">{tool?.name ?? "Loading…"}</h2>
            {tool && (
              <p className="text-sm text-slate-500">
                {tool.tool_type_name} · {tool.machine_kind}
                {tool.origin === "vendor" && tool.vendor ? ` · ${tool.vendor}` : ""}
              </p>
            )}
          </div>
          <button onClick={onClose} className="text-xl leading-none text-slate-400 hover:text-slate-700">
            ×
          </button>
        </div>

        {error && <p className="rounded-md bg-red-50 p-2 text-sm text-red-700">{error}</p>}

        {tool && (
          <>
            <div className="flex items-center justify-between rounded-lg bg-slate-50 p-3 text-sm">
              <span>In this shop</span>
              {addButton(tool.tool_code)}
            </div>

            <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
              {DIMENSIONS.filter(([key]) => tool[key] != null && tool[key] !== "").map(([key, label, unit]) => (
                <div key={key} className="contents">
                  <dt className="text-slate-500">{label}</dt>
                  <dd className="text-slate-900">
                    {String(tool[key])}
                    {unit && ` ${unit}`}
                  </dd>
                </div>
              ))}
            </dl>

            {Object.keys(tool.suitability ?? {}).length > 0 && (
              <div className="text-sm">
                <h3 className="mb-1 font-medium text-slate-800">Material groups (ISO 513)</h3>
                <div className="flex flex-wrap gap-1">
                  {Object.entries(tool.suitability ?? {}).map(([group, rating]) => (
                    <span key={group} className="rounded border px-1.5 py-0.5 text-xs">
                      {group}: {String(rating).replace("_", " ")}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {tool.operations.length > 0 && (
              <div className="text-sm">
                <h3 className="mb-1 font-medium text-slate-800">Used for</h3>
                <p className="text-slate-600">{tool.operations.map((o) => o.name).join(", ")}</p>
              </div>
            )}

            {(tool.is_insert || tool.is_holder) && (
              <div className="text-sm">
                <h3 className="mb-1 font-medium text-slate-800">
                  {tool.is_insert ? "Holders that take this insert" : "Inserts that fit this holder"}
                </h3>
                {tool.compatible_partners.length === 0 ? (
                  <p className="text-slate-400">None in the catalogue.</p>
                ) : (
                  <ul className="divide-y rounded-lg border">
                    {tool.compatible_partners.map((p) => (
                      <li key={p.tool_code} className="flex items-center justify-between gap-2 px-3 py-1.5">
                        <span>
                          <span className="font-mono text-xs text-slate-500">{p.tool_code}</span>
                          <span className="block text-slate-800">{p.name}</span>
                        </span>
                        {addButton(p.tool_code)}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            <p className="text-xs text-slate-400">
              Source: {tool.source.title}
              {tool.source.page ? `, p. ${tool.source.page}` : ""}
            </p>
          </>
        )}
      </aside>
    </div>
  );
}

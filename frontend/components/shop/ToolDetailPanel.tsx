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
    if (owned > 0) return <span className="text-xs text-ok">owned: {owned}</span>;
    return (
      <button
        onClick={() => add(code)}
        disabled={busy !== null}
        className="whitespace-nowrap rounded-md border border-line px-2 py-0.5 text-xs transition-colors duration-200 ease-out hover:border-accent disabled:opacity-40"
      >
        {busy === code ? "Adding…" : "+ Add 1"}
      </button>
    );
  }

  return (
    <div className="fixed inset-0 !mt-0 z-40 flex justify-end bg-black/60 animate-fade-in" onClick={onClose}>
      <aside
        onClick={(e) => e.stopPropagation()}
        className="h-full w-full max-w-lg space-y-4 overflow-y-auto border-l border-line bg-surface p-5 text-ink shadow-2xl animate-panel-in"
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="font-mono text-xs text-muted">{toolCode}</p>
            <h2 className="text-lg font-semibold text-ink">{tool?.name ?? "Loading…"}</h2>
            {tool && (
              <p className="text-sm text-muted">
                {tool.tool_type_name} · {tool.machine_kind}
                {tool.origin === "vendor" && tool.vendor ? ` · ${tool.vendor}` : ""}
              </p>
            )}
          </div>
          <button onClick={onClose} className="text-xl leading-none text-muted hover:text-ink">
            ×
          </button>
        </div>

        {error && <p className="rounded-md bg-error/[0.07] p-2 text-sm text-error">{error}</p>}

        {tool && (
          <>
            <div className="flex items-center justify-between rounded-lg bg-canvas p-3 text-sm">
              <span>In this shop</span>
              {addButton(tool.tool_code)}
            </div>

            <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
              {DIMENSIONS.filter(([key]) => tool[key] != null && tool[key] !== "").map(([key, label, unit]) => (
                <div key={key} className="contents">
                  <dt className="text-muted">{label}</dt>
                  <dd className="text-ink">
                    {String(tool[key])}
                    {unit && ` ${unit}`}
                  </dd>
                </div>
              ))}
            </dl>

            {Object.keys(tool.suitability ?? {}).length > 0 && (
              <div className="text-sm">
                <h3 className="mb-1 font-medium text-ink">Material groups (ISO 513)</h3>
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
                <h3 className="mb-1 font-medium text-ink">Used for</h3>
                <p className="text-ink/80">{tool.operations.map((o) => o.name).join(", ")}</p>
              </div>
            )}

            {(tool.is_insert || tool.is_holder) && (
              <div className="text-sm">
                <h3 className="mb-1 font-medium text-ink">
                  {tool.is_insert ? "Holders that take this insert" : "Inserts that fit this holder"}
                </h3>
                {tool.compatible_partners.length === 0 ? (
                  <p className="text-muted">None in the catalogue.</p>
                ) : (
                  <ul className="divide-y rounded-lg border">
                    {tool.compatible_partners.map((p) => (
                      <li key={p.tool_code} className="flex items-center justify-between gap-2 px-3 py-1.5">
                        <span>
                          <span className="font-mono text-xs text-muted">{p.tool_code}</span>
                          <span className="block text-ink">{p.name}</span>
                        </span>
                        {addButton(p.tool_code)}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            <p className="text-xs text-muted">
              Source: {tool.source.title}
              {tool.source.page ? `, p. ${tool.source.page}` : ""}
            </p>
          </>
        )}
      </aside>
    </div>
  );
}

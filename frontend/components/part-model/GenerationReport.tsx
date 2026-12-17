"use client";

/**
 * What generation reported: notes (cleared location notes / axial positions, inch drawing,
 * unmatched material...), the features Gemini proposed that were rejected (with every
 * reason, and "add by hand"), and the verified facts no feature uses (with "attach").
 * Plus the form to add a feature by hand.
 */

import { useState } from "react";

import type { PatchOperation } from "@/lib/api";
import type { Face, Feature, RejectedFeature, Vocabulary } from "@/lib/api/partModel";

import { factText, type Facts } from "./facts";
import { buttonCls, inputCls, Panel, type ApplyPatch } from "./ui";

const CLEARED = / cleared and confidence set to low/;

export function GenerationNotes({ notes }: { notes: string[] }) {
  if (notes.length === 0) return null;
  const cleared = notes.filter((n) => CLEARED.test(n));
  const other = notes.filter((n) => !CLEARED.test(n));
  return (
    <Panel title="Generation notes">
      {cleared.length > 0 && (
        <div className="mb-2">
          <div className="mb-1 text-xs font-medium text-red-700">
            Cleared by the checks (the number was not in the facts the feature cites):
          </div>
          <ul className="space-y-1">
            {cleared.map((n, i) => (
              <li key={i} className="rounded border border-red-200 bg-red-50 px-2 py-1 text-xs text-red-800">
                {n}
              </li>
            ))}
          </ul>
        </div>
      )}
      <ul className="list-disc space-y-0.5 pl-5 text-xs text-slate-700">
        {other.map((n, i) => (
          <li key={i}>{n}</li>
        ))}
      </ul>
    </Panel>
  );
}

export function RejectedFeatures({
  rejected,
  readOnly,
  onAddByHand,
}: {
  rejected: RejectedFeature[];
  readOnly: boolean;
  onAddByHand: (r: RejectedFeature) => void;
}) {
  if (rejected.length === 0) return null;
  return (
    <Panel title={`Rejected features (${rejected.length})`}>
      <p className="mb-2 text-xs text-slate-500">
        Gemini proposed these, but they failed the checks and were not stored. Add one by hand if it is real.
      </p>
      <ul className="space-y-2">
        {rejected.map((r, i) => {
          const f = r.feature as Record<string, unknown>;
          return (
            <li key={i} className="rounded border p-2">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span className="font-medium">{String(f.type ?? "?")}</span>{" "}
                  <span className="font-mono text-xs text-slate-500">{JSON.stringify(f.params ?? {})}</span>
                </div>
                {!readOnly && (
                  <button onClick={() => onAddByHand(r)} className="shrink-0 text-xs text-blue-700 hover:underline">
                    Add by hand…
                  </button>
                )}
              </div>
              <ul className="mt-1 list-disc pl-5 text-xs text-red-700">
                {r.reasons.map((x, n) => (
                  <li key={n}>{x}</li>
                ))}
              </ul>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

export function UnassignedFacts({
  refs,
  facts,
  features,
  readOnly,
  onPatch,
}: {
  refs: string[];
  facts: Facts | null;
  features: Feature[];
  readOnly: boolean;
  onPatch: ApplyPatch;
}) {
  const [target, setTarget] = useState<Record<string, string>>({});
  if (refs.length === 0) return null;
  return (
    <Panel title={`Unassigned facts (${refs.length})`}>
      <p className="mb-2 text-xs text-slate-500">Verified facts no feature uses. Attach one to a feature if it belongs to it.</p>
      <ul className="max-h-80 divide-y overflow-y-auto text-xs">
        {refs.map((ref) => (
          <li key={ref} className="flex items-center gap-2 py-1">
            <span className="w-28 shrink-0 font-mono text-slate-500">{ref}</span>
            <span className="flex-1">{factText(facts, ref)}</span>
            {!readOnly && features.length > 0 && (
              <>
                <select
                  value={target[ref] ?? ""}
                  onChange={(e) => setTarget({ ...target, [ref]: e.target.value })}
                  className={`${inputCls} text-xs`}
                >
                  <option value="">attach to…</option>
                  {features.map((f, i) => (
                    <option key={f.id} value={i}>
                      {f.id} {f.type}
                    </option>
                  ))}
                </select>
                <button
                  disabled={!target[ref]}
                  onClick={() => {
                    const i = Number(target[ref]);
                    onPatch(
                      [{ op: "add", path: `/features/${i}/source_refs/-`, value: ref }],
                      `${ref} attached to ${features[i].id}.`,
                    );
                  }}
                  className={`${buttonCls} px-2 py-0.5 text-xs`}
                >
                  Attach
                </button>
              </>
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

// ── add a feature by hand ────────────────────────────────────────────────────
export type Draft = { type: string; params: Record<string, string>; face: Face; from: string; dist: string; quantity: string };

export function draftFrom(r: RejectedFeature | null, vocab: Vocabulary): Draft {
  const f = (r?.feature ?? {}) as Record<string, unknown>;
  const type = vocab.feature_types.some((t) => t.code === f.type) ? String(f.type) : "HOLE";
  const params = Object.fromEntries(
    Object.entries((f.params as Record<string, unknown>) ?? {})
      .filter(([, v]) => v != null)
      .map(([k, v]) => [k, String(v)]),
  );
  const face = vocab.faces.includes(f.face as Face) ? (f.face as Face) : "unknown";
  const axial = (f.axial_position ?? null) as { from_end?: string; distance_mm?: number } | null;
  return {
    type,
    params,
    face,
    from: axial?.from_end ?? "",
    dist: axial?.distance_mm != null ? String(axial.distance_mm) : "",
    quantity: "1",
  };
}

const NON_NUMBER = new Set(["thread_designation", "thread_class"]);
const BOOLS = new Set(["through", "open"]);

export function AddFeatureForm({
  initial,
  vocab,
  roundPart,
  onPatch,
  onClose,
}: {
  initial: Draft;
  vocab: Vocabulary;
  roundPart: boolean;
  onPatch: ApplyPatch;
  onClose: () => void;
}) {
  const [d, setD] = useState<Draft>(initial);
  const info = vocab.feature_types.find((t) => t.code === d.type);
  const names = [...(info?.required_params ?? []), ...(info?.optional_params ?? [])];

  function add() {
    const params: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(d.params)) {
      if (v === "" || !names.includes(k)) continue;
      params[k] = BOOLS.has(k) ? v === "true" : NON_NUMBER.has(k) ? v.trim() : k === "it_grade" ? Number.parseInt(v, 10) : Number(v);
    }
    const op: PatchOperation = {
      op: "add",
      path: "/features/-",
      value: {
        type: d.type,
        params,
        location: {
          face: info?.rotational ? "unknown" : d.face,
          axial_position: d.from ? { from_end: d.from, distance_mm: Number(d.dist || 0) } : null,
        },
        source_refs: [],
        quantity: Math.max(1, Number.parseInt(d.quantity, 10) || 1),
        confidence: "high",
      },
    };
    onPatch([op], "Feature added.").then((ok) => ok && onClose());
  }

  return (
    <Panel title="Add a feature by hand" right={<button onClick={onClose} className="text-xs text-slate-500 hover:underline">Close</button>}>
      <div className="space-y-2">
        <select value={d.type} onChange={(e) => setD({ ...d, type: e.target.value })} className={inputCls}>
          {vocab.feature_types.map((t) => (
            <option key={t.code} value={t.code}>
              {t.name} ({t.code}){t.rotational ? " · turned" : ""}
            </option>
          ))}
        </select>
        <div className="grid gap-1.5 sm:grid-cols-2">
          {names.map((p) => (
            <label key={p} className="flex items-center gap-2 text-xs">
              <span className="w-36 text-slate-600">
                {p}
                {info?.required_params.includes(p) && <span className="text-red-600"> *</span>}
              </span>
              <input
                value={d.params[p] ?? ""}
                onChange={(e) => setD({ ...d, params: { ...d.params, [p]: e.target.value } })}
                placeholder={BOOLS.has(p) ? "true / false" : ""}
                className={`${inputCls} w-28`}
              />
            </label>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className="flex items-center gap-1">
            quantity
            <input
              value={d.quantity}
              onChange={(e) => setD({ ...d, quantity: e.target.value })}
              inputMode="numeric"
              className={`${inputCls} w-14`}
            />
          </label>
          {!info?.rotational && (
            <label className="flex items-center gap-1">
              face
              <select value={d.face} onChange={(e) => setD({ ...d, face: e.target.value as Face })} className={inputCls}>
                {vocab.faces.map((x) => (
                  <option key={x} value={x}>{x}</option>
                ))}
              </select>
            </label>
          )}
          {(info?.rotational || roundPart) && (
            <label className="flex items-center gap-1">
              axial
              <input value={d.dist} onChange={(e) => setD({ ...d, dist: e.target.value })} className={`${inputCls} w-16`} />
              mm from the
              <select value={d.from} onChange={(e) => setD({ ...d, from: e.target.value })} className={inputCls}>
                <option value="">–</option>
                <option value="left">left end</option>
                <option value="right">right end</option>
              </select>
            </label>
          )}
        </div>
        <button onClick={add} className="rounded-md bg-blue-600 px-3 py-1 text-sm font-medium text-white hover:bg-blue-500">
          Add feature
        </button>
      </div>
    </Panel>
  );
}

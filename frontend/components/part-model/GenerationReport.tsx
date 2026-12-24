"use client";

/**
 * What generation reported: notes (cleared location notes / axial positions, inch drawing,
 * unmatched material...), the features Gemini proposed that were rejected (with every
 * reason, and "add by hand" keeping its verified facts), and the verified facts no feature
 * uses (required ones first; "attach", or "set aside" with a reason). Plus the form to add a
 * feature by hand.
 */

import { useState } from "react";

import type { PatchOperation } from "@/lib/api";
import type { Face, Feature, RejectedFeature, Vocabulary } from "@/lib/api/partModel";

import { factAt, factText, type Facts } from "./facts";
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

export type SetAside = { ref: string; reason: string };

/**
 * Verified facts no feature uses. The required ones (Module 1's P1 items: features, size
 * dimensions, tolerances, threads, GD&T frames) come first: each blocks confirming until it is
 * attached to a feature or set aside with a reason. Any unassigned fact can be set aside;
 * several at once share one reason. A set-aside fact can be taken back ("Undo").
 */
export function UnassignedFacts({
  refs,
  required,
  setAside,
  facts,
  features,
  readOnly,
  onPatch,
}: {
  refs: string[];
  required: string[];
  setAside: SetAside[];
  facts: Facts | null;
  features: Feature[];
  readOnly: boolean;
  onPatch: ApplyPatch;
}) {
  const [target, setTarget] = useState<Record<string, string>>({});
  const [picked, setPicked] = useState<string[]>([]);
  const [reason, setReason] = useState("");
  if (refs.length === 0) return null;

  const aside = new Map(setAside.map((a, i) => [a.ref, i]));
  const mustDo = refs.filter((r) => required.includes(r));
  const other = refs.filter((r) => !required.includes(r) && !aside.has(r));
  const chosen = picked.filter((r) => refs.includes(r) && !aside.has(r));

  function toggle(ref: string) {
    setPicked(picked.includes(ref) ? picked.filter((r) => r !== ref) : [...picked, ref]);
  }

  function putAside() {
    const ops: PatchOperation[] = chosen.map((ref) => ({
      op: "add",
      path: "/set_aside/-",
      value: { ref, reason: reason.trim() },
    }));
    onPatch(ops, `${chosen.length} fact${chosen.length > 1 ? "s" : ""} set aside.`).then((ok) => {
      if (ok) {
        setPicked([]);
        setReason("");
      }
    });
  }

  const row = (ref: string, mark: "required" | "other") => (
    <li key={ref} className={`flex items-center gap-2 py-1 ${mark === "required" ? "bg-red-50" : ""}`}>
      {!readOnly && (
        <input
          type="checkbox"
          checked={chosen.includes(ref)}
          onChange={() => toggle(ref)}
          aria-label={`select ${ref} to set aside`}
        />
      )}
      <span className={`w-28 shrink-0 font-mono ${mark === "required" ? "text-red-700" : "text-slate-500"}`}>{ref}</span>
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
  );

  return (
    <Panel id="panel-unassigned" title={`Unassigned facts (${refs.length})`}>
      <p className="mb-2 text-xs text-slate-500">
        Verified facts no feature uses. Attach one to a feature if it belongs to it, or tick facts and set them aside
        with a reason.
      </p>
      {mustDo.length > 0 && (
        <>
          <div className="mb-1 text-xs font-medium text-red-700">
            Required ({mustDo.length}): each blocks confirming until it is attached to a feature or set aside.
          </div>
          <ul className="mb-3 max-h-80 divide-y overflow-y-auto text-xs">{mustDo.map((r) => row(r, "required"))}</ul>
        </>
      )}
      {other.length > 0 && (
        <>
          {mustDo.length > 0 && <div className="mb-1 text-xs font-medium text-slate-600">Other ({other.length})</div>}
          <ul className="mb-3 max-h-80 divide-y overflow-y-auto text-xs">{other.map((r) => row(r, "other"))}</ul>
        </>
      )}
      {!readOnly && chosen.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-2 rounded border bg-slate-50 p-2 text-xs">
          <span>
            Set aside {chosen.length} fact{chosen.length > 1 ? "s" : ""} because
          </span>
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            maxLength={300}
            placeholder="reason, e.g. reference dimension, not machined"
            className={`${inputCls} min-w-64 flex-1 text-xs`}
          />
          <button disabled={!reason.trim()} onClick={putAside} className={`${buttonCls} px-2 py-0.5 text-xs`}>
            Set aside
          </button>
        </div>
      )}
      {setAside.length > 0 && (
        <>
          <div className="mb-1 text-xs font-medium text-slate-600">Set aside ({setAside.length})</div>
          <ul className="max-h-60 divide-y overflow-y-auto text-xs">
            {setAside.map((a) => (
              <li key={a.ref} className="flex items-center gap-2 py-1">
                <span className="w-28 shrink-0 font-mono text-slate-500">{a.ref}</span>
                <span className="flex-1">
                  {factText(facts, a.ref)} <span className="text-slate-500">· {a.reason}</span>
                </span>
                {!readOnly && (
                  <button
                    onClick={() =>
                      onPatch([{ op: "remove", path: `/set_aside/${aside.get(a.ref)}` }], `${a.ref} is no longer set aside.`)
                    }
                    className="text-xs text-blue-700 hover:underline"
                  >
                    Undo
                  </button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </Panel>
  );
}

// ── add a feature by hand ────────────────────────────────────────────────────
export type Draft = {
  type: string;
  params: Record<string, string>;
  face: Face;
  from: string;
  dist: string;
  quantity: string;
  /** From a rejected feature: its source refs that exist in the verified facts. */
  source_refs: string[];
};

export function draftFrom(r: RejectedFeature | null, vocab: Vocabulary, facts: Facts | null = null): Draft {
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
    source_refs: Array.isArray(f.source_refs)
      ? [...new Set(f.source_refs.filter((x): x is string => typeof x === "string" && factAt(facts, x) !== null))]
      : [],
  };
}

const NON_NUMBER = new Set(["thread_designation", "thread_class"]);
const BOOLS = new Set(["through", "open"]);

export function AddFeatureForm({
  initial,
  vocab,
  facts,
  roundPart,
  onPatch,
  onClose,
}: {
  initial: Draft;
  vocab: Vocabulary;
  facts: Facts | null;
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
        source_refs: d.source_refs,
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
        {d.source_refs.length > 0 && (
          <div className="text-xs">
            <div className="mb-0.5 text-slate-600">
              Built from these verified facts (their tolerances and finishes come with them); untick one that does not
              belong:
            </div>
            <ul>
              {initial.source_refs.map((ref) => (
                <li key={ref} className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={d.source_refs.includes(ref)}
                    onChange={() =>
                      setD({
                        ...d,
                        source_refs: d.source_refs.includes(ref)
                          ? d.source_refs.filter((r) => r !== ref)
                          : initial.source_refs.filter((r) => r === ref || d.source_refs.includes(r)),
                      })
                    }
                    aria-label={`keep ${ref}`}
                  />
                  <span className="w-28 shrink-0 font-mono text-slate-500">{ref}</span>
                  <span>{factText(facts, ref)}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        <button onClick={add} className="rounded-md bg-blue-600 px-3 py-1 text-sm font-medium text-white hover:bg-blue-500">
          Add feature
        </button>
      </div>
    </Panel>
  );
}

"use client";

/**
 * Material and bounding box of the part model, with the turning-axis picker for round parts
 * whose axis the bounding box does not show (gate: TURNING_AXIS_UNCLEAR).
 */

import { useState } from "react";

import type { BoundingBox, GateIssue, PartFeatures, Vocabulary } from "@/lib/api/partModel";

import { buttonCls, inputCls, num, Panel, type ApplyPatch } from "./ui";

export function MaterialPanel({
  part,
  issues,
  vocab,
  readOnly,
  onPatch,
}: {
  part: PartFeatures;
  issues: GateIssue[];
  vocab: Vocabulary;
  readOnly: boolean;
  onPatch: ApplyPatch;
}) {
  const m = part.material ?? { material_code: null, raw_text: null, source_refs: [], candidates: [] };
  const candidates = m.material_code ? [] : (m.candidates ?? []);
  const nameOf = (code: string) => vocab.materials.find((x) => x.material_code === code)?.common_name;
  const [pick, setPick] = useState(m.material_code ?? "");
  const known = vocab.materials.find((x) => x.material_code === m.material_code);
  return (
    <Panel title="Material" issues={issues} id="panel-material">
      <div className="space-y-1">
        <div>
          {m.material_code ? (
            <>
              <span className="font-mono font-medium">{m.material_code}</span>
              {known && <span className="text-slate-500"> — {known.common_name}</span>}
            </>
          ) : (
            <span className="text-red-700">not resolved</span>
          )}
        </div>
        {m.raw_text && <div className="text-xs text-slate-500">On the drawing: “{m.raw_text}”</div>}
        {candidates.length > 0 && (
          <div className="rounded border border-amber-200 bg-amber-50 p-2 text-xs">
            <div className="mb-1 text-amber-900">Several tooling materials match the drawing. Pick one:</div>
            <div className="flex flex-wrap gap-1.5">
              {candidates.map((c) => (
                <button
                  key={c}
                  disabled={readOnly}
                  onClick={() => onPatch([{ op: "add", path: "/material/material_code", value: c }], `Material set to ${c}.`)}
                  className={buttonCls}
                >
                  {c}
                  {nameOf(c) && <span className="text-slate-500"> — {nameOf(c)}</span>}
                </button>
              ))}
            </div>
          </div>
        )}
        {!readOnly && (
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <select value={pick} onChange={(e) => setPick(e.target.value)} className={`${inputCls} max-w-[16rem]`}>
              <option value="">Choose a tooling material…</option>
              {vocab.materials.map((x) => (
                <option key={x.material_code} value={x.material_code}>
                  {x.common_name} ({x.material_code})
                </option>
              ))}
            </select>
            <button
              disabled={!pick || pick === m.material_code}
              onClick={() => onPatch([{ op: "add", path: "/material/material_code", value: pick }], `Material set to ${pick}.`)}
              className={buttonCls}
            >
              Set
            </button>
          </div>
        )}
      </div>
    </Panel>
  );
}

const AXES = ["x", "y", "z"] as const;

export function BoundingBoxPanel({
  part,
  issues,
  roundPart,
  readOnly,
  onPatch,
}: {
  part: PartFeatures;
  issues: GateIssue[];
  roundPart: boolean;
  readOnly: boolean;
  onPatch: ApplyPatch;
}) {
  const box = part.bounding_box ?? null;
  const [editing, setEditing] = useState(!box);
  const [size, setSize] = useState({ x: box ? String(box.x) : "", y: box ? String(box.y) : "", z: box ? String(box.z) : "" });
  const unclear = issues.some((i) => i.code === "TURNING_AXIS_UNCLEAR");

  function saveSize() {
    const value: BoundingBox = {
      x: Number(size.x),
      y: Number(size.y),
      z: Number(size.z),
      unit: "mm",
      source_refs: box?.source_refs ?? [],
      turning_axis: box?.turning_axis ?? null,
    };
    onPatch([{ op: "add", path: "/bounding_box", value }], "Bounding box saved.").then((ok) => ok && setEditing(false));
  }

  return (
    <Panel title="Bounding box" issues={issues} id="panel-bounding-box">
      {box && !editing ? (
        <div className="space-y-1">
          <div className="font-medium">
            {num(box.x)} × {num(box.y)} × {num(box.z)} mm <span className="text-xs text-slate-400">(x × y × z)</span>
          </div>
          {roundPart && (
            <div className="text-xs text-slate-600">
              Turned part · turning axis:{" "}
              {box.turning_axis ? <b>{box.turning_axis} (picked by the user)</b> : unclear ? <b className="text-red-700">unclear</b> : "from the two equal sides"}
            </div>
          )}
          {!readOnly && (
            <button onClick={() => setEditing(true)} className="text-xs text-blue-700 hover:underline">
              Edit size
            </button>
          )}
        </div>
      ) : readOnly ? (
        <p className="text-red-700">No bounding box.</p>
      ) : (
        <div className="flex flex-wrap items-center gap-1.5">
          {AXES.map((a) => (
            <label key={a} className="flex items-center gap-1">
              <span className="text-slate-600">{a}</span>
              <input
                value={size[a]}
                onChange={(e) => setSize({ ...size, [a]: e.target.value })}
                inputMode="decimal"
                className={`${inputCls} w-20`}
              />
            </label>
          ))}
          <span className="text-slate-500">mm</span>
          <button disabled={!size.x || !size.y || !size.z} onClick={saveSize} className={buttonCls}>
            Save
          </button>
          {box && (
            <button onClick={() => setEditing(false)} className="text-xs text-slate-500 hover:underline">
              Cancel
            </button>
          )}
        </div>
      )}

      {box && roundPart && !readOnly && (unclear || box.turning_axis) && (
        <div className={`mt-3 rounded-lg border p-2 ${unclear ? "border-red-300 bg-red-50" : "bg-slate-50"}`}>
          <div className="mb-1 text-xs font-medium text-slate-700">
            Turning axis: which side of the box is the bar length?
          </div>
          <div className="flex gap-2">
            {AXES.map((a) => (
              <button
                key={a}
                onClick={() => onPatch([{ op: "add", path: "/bounding_box/turning_axis", value: a }], `Turning axis set to ${a}.`)}
                className={`rounded-md border px-3 py-1 text-sm font-medium ${
                  box.turning_axis === a ? "border-blue-600 bg-blue-600 text-white" : "border-slate-300 bg-white hover:bg-slate-50"
                }`}
              >
                {a} <span className="text-xs opacity-75">({num(box[a])} mm)</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </Panel>
  );
}

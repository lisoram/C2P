"use client";

/**
 * Material and bounding box of the part model, with the turning-axis picker for round parts
 * whose axis the bounding box does not show (gate: TURNING_AXIS_UNCLEAR).
 */

import { useState } from "react";

import type { BoundingBox, GateIssue, PartFeatures, Vocabulary } from "@/lib/api/partModel";

import { buttonCls, inputCls, num, Panel, type ApplyPatch } from "./ui";

function hardnessText(h: NonNullable<PartFeatures["material"]>["heat_treatment"]) {
  if (!h) return "not in this part model";
  const values = [h.hardness_min, h.hardness_max].filter((v) => v !== null && v !== undefined);
  if (values.length === 0) return "no value given";
  return `${[...new Set(values)].join("–")} ${h.hardness_unit ?? "(scale not given)"}`;
}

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
              {known && <span className="text-muted"> — {known.common_name}</span>}
            </>
          ) : (
            <span className="text-error">not resolved</span>
          )}
        </div>
        {m.raw_text && <div className="text-xs text-muted">On the drawing: “{m.raw_text}”</div>}
        <div className="text-xs">
          <span className="text-muted">Hardness: </span>
          {hardnessText(m.heat_treatment)}
        </div>
        {m.heat_treatment?.raw_text && (
          <div className="text-xs text-muted">Heat treatment on the drawing: “{m.heat_treatment.raw_text}”</div>
        )}
        {candidates.length > 0 && (
          <div className="rounded border border-caution/50 bg-caution/[0.07] p-2 text-xs">
            <div className="mb-1 text-caution">Several tooling materials match the drawing. Pick one:</div>
            <div className="flex flex-wrap gap-1.5">
              {candidates.map((c) => (
                <button
                  key={c}
                  disabled={readOnly}
                  onClick={() => onPatch([{ op: "add", path: "/material/material_code", value: c }], `Material set to ${c}.`)}
                  className={buttonCls}
                >
                  {c}
                  {nameOf(c) && <span className="text-muted"> — {nameOf(c)}</span>}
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
            {num(box.x)} × {num(box.y)} × {num(box.z)} mm <span className="text-xs text-muted">(x × y × z)</span>
          </div>
          {roundPart && (
            <div className="text-xs text-ink/80">
              Turned part · turning axis:{" "}
              {box.turning_axis ? <b>{box.turning_axis} (picked by the user)</b> : unclear ? <b className="text-error">unclear</b> : "from the two equal sides"}
            </div>
          )}
          {!readOnly && (
            <button onClick={() => setEditing(true)} className="text-xs text-accent-light hover:underline">
              Edit size
            </button>
          )}
        </div>
      ) : readOnly ? (
        <p className="text-error">No bounding box.</p>
      ) : (
        <div className="flex flex-wrap items-center gap-1.5">
          {AXES.map((a) => (
            <label key={a} className="flex items-center gap-1">
              <span className="text-ink/80">{a}</span>
              <input
                value={size[a]}
                onChange={(e) => setSize({ ...size, [a]: e.target.value })}
                inputMode="decimal"
                className={`${inputCls} w-20`}
              />
            </label>
          ))}
          <span className="text-muted">mm</span>
          <button disabled={!size.x || !size.y || !size.z} onClick={saveSize} className={buttonCls}>
            Save
          </button>
          {box && (
            <button onClick={() => setEditing(false)} className="text-xs text-muted hover:underline">
              Cancel
            </button>
          )}
        </div>
      )}

      {box && roundPart && !readOnly && (unclear || box.turning_axis) && (
        <div className={`mt-3 rounded-lg border p-2 ${unclear ? "border-error/50 bg-error/[0.07]" : "bg-canvas"}`}>
          <div className="mb-1 text-xs font-medium text-ink/80">
            Turning axis: which side of the box is the bar length?
          </div>
          <div className="flex gap-2">
            {AXES.map((a) => (
              <button
                key={a}
                onClick={() => onPatch([{ op: "add", path: "/bounding_box/turning_axis", value: a }], `Turning axis set to ${a}.`)}
                className={`rounded-md border px-3 py-1 text-sm font-medium ${
                  box.turning_axis === a ? "border-accent bg-accent text-white" : "border-line bg-surface hover:bg-white/[0.04]"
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

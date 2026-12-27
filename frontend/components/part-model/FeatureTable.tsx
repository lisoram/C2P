"use client";

/**
 * The feature table of the part-model review screen: one row per feature with its params,
 * each tolerance's / finish's ORIGINAL DRAWING TEXT (with the unit of that text) next to the
 * converted values, its quantity (4X -> 4), its location (face, the view the face was read
 * from, the dimensions that place it, where its axial position comes from, whether it is a
 * recess), confidence and origin. Gate issues are shown under the feature they belong to, and
 * warnings (they do not block) in amber. "Edit" opens an editor under the row.
 *
 * Wrong tolerance matching (a tolerance attached to the wrong feature) can only be caught
 * by a person comparing the drawing text shown here with the drawing.
 */

import { useState } from "react";

import type { PatchOperation } from "@/lib/api";
import { ui } from "@/components/ui/design";
import type { Face, Feature, FeatureTypeInfo, GateIssue, Recess, Vocabulary } from "@/lib/api/partModel";

import { allRefs, factText, type Facts } from "./facts";
import { buttonCls, ConfidenceBadge, inputCls, IssueList, num, Pill, type ApplyPatch } from "./ui";
import { askConfirm } from "@/components/ui/ConfirmDialog";

const BOOL_PARAMS = new Set(["through", "open"]);
const TEXT_PARAMS = new Set(["thread_designation", "thread_class"]);
const INT_PARAMS = new Set(["it_grade"]);
const UNITS: Record<string, string> = {
  angle: "°",
  csk_angle: "°",
  ra: "µm",
  floor_ra: "µm",
  it_grade: "",
};
const unitOf = (p: string) => (p in UNITS ? UNITS[p] : BOOL_PARAMS.has(p) || TEXT_PARAMS.has(p) ? "" : "mm");

type Props = {
  features: Feature[];
  issues: GateIssue[];
  warnings?: GateIssue[];
  recesses?: Recess[];
  vocab: Vocabulary;
  facts: Facts | null;
  roundPart: boolean;
  readOnly: boolean;
  onPatch: ApplyPatch;
  /** Ids of the features a proposal would change. */
  highlight?: Set<string>;
};

export default function FeatureTable({
  features,
  issues,
  warnings = [],
  recesses = [],
  vocab,
  facts,
  roundPart,
  readOnly,
  onPatch,
  highlight,
}: Props) {
  const [editing, setEditing] = useState<string | null>(null);
  const types = new Map(vocab.feature_types.map((t) => [t.code, t]));
  const low = features.filter((f) => f.confidence === "low").length;

  if (features.length === 0) return <p className="p-4 text-muted">No features yet. Add one by hand below.</p>;

  return (
    <div>
      {low > 0 && (
        <p className="px-4 pt-3 text-xs text-error">
          {low} low-confidence feature(s), highlighted in red: check them against the drawing first.
        </p>
      )}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-[13px] text-ink">
          <thead className="border-b border-line text-[11px] text-muted">
            <tr>
              <th className="px-4 py-2 font-semibold">Feature</th>
              <th className="px-4 py-2 font-semibold">Params</th>
              <th className="px-4 py-2 font-semibold">Tolerances: drawing text</th>
              <th className="px-4 py-2 font-semibold">Surface finish</th>
              <th className="px-4 py-2 font-semibold">Location</th>
              <th className="px-4 py-2 font-semibold">Confidence</th>
              <th className="row-actions px-4 py-2 font-semibold" />
            </tr>
          </thead>
          <tbody>
            {features.map((f, i) => {
              const info = types.get(f.type);
              const mine = issues.filter((x) => x.feature_id === f.id);
              const myWarnings = warnings.filter((x) => x.feature_id === f.id);
              const lowRow = f.confidence === "low";
              return (
                <FeatureRows
                  key={f.id}
                  feature={f}
                  index={i}
                  info={info}
                  issues={mine}
                  warnings={myWarnings}
                  recess={recesses.find((r) => r.feature_id === f.id)}
                  lowRow={lowRow}
                  lit={highlight?.has(f.id) ?? false}
                  facts={facts}
                  roundPart={roundPart}
                  readOnly={readOnly}
                  open={editing === f.id}
                  onToggle={() => setEditing(editing === f.id ? null : f.id)}
                  vocab={vocab}
                  onPatch={async (ops, ok) => {
                    const done = await onPatch(ops, ok);
                    if (done) setEditing(null);
                    return done;
                  }}
                />
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function FeatureRows({
  feature: f,
  index,
  info,
  issues,
  warnings,
  recess,
  lowRow,
  lit,
  facts,
  roundPart,
  readOnly,
  open,
  onToggle,
  vocab,
  onPatch,
}: {
  feature: Feature;
  index: number;
  info?: FeatureTypeInfo;
  issues: GateIssue[];
  warnings: GateIssue[];
  recess?: Recess;
  lowRow: boolean;
  lit: boolean;
  facts: Facts | null;
  roundPart: boolean;
  readOnly: boolean;
  open: boolean;
  onToggle: () => void;
  vocab: Vocabulary;
  onPatch: ApplyPatch;
}) {
  const rowCls = lit
    ? "bg-info/[0.12] border-l-4 border-l-info"
    : lowRow
    ? "bg-error/[0.07] border-l-4 border-l-error"
    : issues.length || warnings.length
      ? "bg-caution/[0.07]"
      : "";
  const params = f.params as Record<string, unknown>;
  const missing = new Set(issues.filter((x) => x.code === "PARAM_MISSING").map((x) => x.param));
  const allowed = new Set([...(info?.required_params ?? []), ...(info?.optional_params ?? [])]);
  const shownParams = [
    ...(info?.required_params ?? []),
    ...Object.keys(params).filter((p) => params[p] != null && !(info?.required_params ?? []).includes(p)),
  ];
  return (
    <>
      <tr className={`border-b align-top ${rowCls}`}>
        <td className="px-4 py-[11px]">
          <div className="font-mono text-xs text-muted">{f.id}</div>
          <div className="font-medium text-ink">
            {(f.quantity ?? 1) > 1 && <span className="mr-1 rounded bg-line px-1.5 text-xs font-semibold text-ink">{f.quantity}×</span>}
            {info?.name ?? f.type}
          </div>
          <div className="font-mono text-[11px] text-muted">{f.type}</div>
          <div className="mt-1 flex flex-wrap gap-1">
            <Pill>{f.origin === "user" ? "added by user" : "generated"}</Pill>
            {f.user_edited && <Pill className="border-info/30 bg-info/[0.06] text-info">edited</Pill>}
          </div>
        </td>
        <td className="px-4 py-[11px]">
          <ul className="space-y-0.5">
            {shownParams.map((p) => {
              const v = params[p];
              const absent = v == null;
              return (
                <li key={p} className={(absent && missing.has(p)) || (!absent && !allowed.has(p)) ? "font-medium text-error" : ""}>
                  <span className="text-muted">{p}</span>{" "}
                  {absent ? (missing.has(p) ? "missing" : "–") : `${typeof v === "number" ? num(v) : String(v)} ${unitOf(p)}`}
                  {!absent && !allowed.has(p) && <span className="text-xs"> (not a {f.type} param)</span>}
                </li>
              );
            })}
          </ul>
        </td>
        <td className="px-4 py-[11px]">
          {(f.tolerances ?? []).length === 0 && <span className="text-muted">none</span>}
          <ul className="space-y-1.5">
            {(f.tolerances ?? []).map((t, n) => (
              <li key={n} className="rounded border border-caution/50 bg-caution/[0.07] px-1.5 py-1">
                <div className="font-medium text-ink">
                  {t.text ? `“${t.text}”` : <span className="text-muted">(no drawing text)</span>}{" "}
                  {t.text_unit && (
                    <span className="rounded bg-surface px-1 text-[11px] font-semibold uppercase text-caution">
                      {t.text_unit}
                    </span>
                  )}
                </div>
                <div className="text-xs text-ink/80">
                  {t.fit_code ? `${t.fit_code} ` : ""}
                  {t.upper_mm != null || t.lower_mm != null
                    ? `${num(t.upper_mm)} / ${num(t.lower_mm)} mm`
                    : t.tol_type ?? ""}
                  {t.source_ref && <span className="ml-1 font-mono text-muted">{t.source_ref}</span>}
                </div>
              </li>
            ))}
          </ul>
        </td>
        <td className="px-4 py-[11px]">
          {(f.surface_finishes ?? []).length === 0 && <span className="text-muted">none</span>}
          <ul className="space-y-1">
            {(f.surface_finishes ?? []).map((s, n) => (
              <li key={n}>
                <div>
                  {s.parameter ?? ""} {s.value != null ? `${num(s.value)} ${s.unit === "um" ? "µm" : ""}` : ""}
                </div>
                {s.text && (
                  <div className="text-xs text-muted">
                    “{s.text}” {s.text_unit && <span className="uppercase">({s.text_unit === "uin" ? "µin" : "µm"})</span>}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </td>
        <td className="px-4 py-[11px]">
          <LocationText feature={f} facts={facts} rotational={!!info?.rotational} roundPart={roundPart} recess={recess} />
        </td>
        <td className="px-4 py-[11px]">
          <ConfidenceBadge value={f.confidence} />
        </td>
        <td className="row-actions px-4 py-[11px] text-right">
          {!readOnly && (
            <button onClick={onToggle} aria-expanded={open} className={ui.headAction}>
              {open ? "Close" : "Edit"}
            </button>
          )}
        </td>
      </tr>
      {(issues.length > 0 || warnings.length > 0 || (f.source_refs ?? []).length > 0) && (
        <tr className={`border-b ${rowCls}`}>
          <td colSpan={7} className="px-4 pb-3">
            <IssueList issues={issues} />
            <IssueList issues={warnings} warning />
            {(f.source_refs ?? []).length > 0 && (
              <details className="text-xs text-muted">
                <summary className="cursor-pointer">Built from {f.source_refs!.length} verified fact(s)</summary>
                <ul className="mt-1 space-y-0.5">
                  {f.source_refs!.map((r) => (
                    <li key={r}>
                      <span className="font-mono">{r}</span> {factText(facts, r)}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </td>
        </tr>
      )}
      {open && !readOnly && (
        <tr className="border-b bg-canvas/60">
          <td colSpan={7} className="p-4">
            <FeatureEditor feature={f} index={index} vocab={vocab} facts={facts} roundPart={roundPart} onPatch={onPatch} />
          </td>
        </tr>
      )}
    </>
  );
}

function LocationText({
  feature: f,
  facts,
  rotational,
  roundPart,
  recess,
}: {
  feature: Feature;
  facts: Facts | null;
  rotational: boolean;
  roundPart: boolean;
  recess?: Recess;
}) {
  const positions = f.location.position_refs ?? [];
  const loc = f.location;
  const ap = loc.axial_position;
  const axial = ap ? `${num(ap.distance_mm)} mm from the ${ap.from_end} end` : null;
  const basis = ap ? (
    <div className={`text-xs ${ap.basis === "model" ? "text-caution" : "text-muted"}`}>
      {ap.basis === "dimensions"
        ? `from the drawing's dimensions${ap.formula ? `: ${ap.formula}` : ""}`
        : ap.basis === "reviewer"
          ? "entered in review"
          : "the model's reading: not from the drawing's dimensions"}
      {ap.extent_formula && <div>length: {ap.extent_formula}</div>}
    </div>
  ) : null;
  return (
    <div className="space-y-0.5">
      {rotational ? (
        <>
          <div>{axial ?? <span className="text-error">axial position missing</span>}</div>
          {basis}
        </>
      ) : (
        <>
          <div>
            face: <span className={loc.face === "unknown" ? "text-caution" : ""}>{loc.face}</span>
            {loc.face === "unknown" && loc.face_acknowledged && <span className="text-xs text-muted"> (acknowledged)</span>}
          </div>
          {loc.face !== "unknown" && (
            <div className="text-xs text-muted">
              {loc.view ? (
                <>
                  read from: {loc.view}
                  {loc.view_edge && <> ({loc.view_edge} edge)</>}
                </>
              ) : <span className="text-caution">no view given for this face</span>}
            </div>
          )}
          {axial && <div className={roundPart ? "" : "text-muted"}>{axial}</div>}
        </>
      )}
      {recess && (
        <div className="text-xs font-medium text-violet-300">
          recess: wider than its neighbours, reached through {recess.left.feature_id} (Ø
          {num(recess.left.opening_mm)}) or {recess.right.feature_id} (Ø{num(recess.right.opening_mm)})
        </div>
      )}
      {loc.note && <div className="text-xs italic text-muted">{loc.note}</div>}
      {positions.length > 0 && (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer">placed by {positions.length} dimension(s)</summary>
          <ul className="mt-0.5 space-y-0.5">
            {positions.map((r) => (
              <li key={r}>
                <span className="font-mono">{r}</span> {factText(facts, r)}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

// ── editor ───────────────────────────────────────────────────────────────────
function paramValue(p: string, text: string): unknown {
  if (BOOL_PARAMS.has(p)) return text === "true";
  if (TEXT_PARAMS.has(p)) return text.trim();
  return INT_PARAMS.has(p) ? Number.parseInt(text, 10) : Number(text);
}

function FeatureEditor({
  feature: f,
  index,
  vocab,
  facts,
  roundPart,
  onPatch,
}: {
  feature: Feature;
  index: number;
  vocab: Vocabulary;
  facts: Facts | null;
  roundPart: boolean;
  onPatch: ApplyPatch;
}) {
  const params = f.params as Record<string, unknown>;
  const [type, setType] = useState<string>(f.type);
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(params).filter(([, v]) => v != null).map(([k, v]) => [k, String(v)])),
  );
  const [face, setFace] = useState<Face>(f.location.face);
  const [ack, setAck] = useState<boolean>(!!f.location.face_acknowledged);
  const [axialEnd, setAxialEnd] = useState<string>(f.location.axial_position?.from_end ?? "");
  const [axialDist, setAxialDist] = useState<string>(
    f.location.axial_position ? String(f.location.axial_position.distance_mm) : "",
  );
  const [note, setNote] = useState<string>(f.location.note ?? "");
  const [quantity, setQuantity] = useState<string>(String(f.quantity ?? 1));
  const [attach, setAttach] = useState("");

  const info = vocab.feature_types.find((t) => t.code === type);
  const rotational = !!info?.rotational;
  const names = [
    ...(info?.required_params ?? []),
    ...(info?.optional_params ?? []),
    ...Object.keys(values).filter((p) => !info?.required_params.includes(p) && !info?.optional_params.includes(p)),
  ];
  const path = `/features/${index}`;
  const allowedNow = new Set([...(info?.required_params ?? []), ...(info?.optional_params ?? [])]);

  function save() {
    const ops: PatchOperation[] = [];
    if (type !== f.type) ops.push({ op: "replace", path: `${path}/type`, value: type });
    const qty = Number.parseInt(quantity, 10);
    if (qty !== (f.quantity ?? 1)) ops.push({ op: "add", path: `${path}/quantity`, value: qty });
    for (const p of new Set([...names, ...Object.keys(params)])) {
      const before = params[p];
      const text = values[p] ?? "";
      if (!allowedNow.has(p)) {
        // a param the (new) type does not have is refused by the server: it is removed
        if (before != null) ops.push({ op: "remove", path: `${path}/params/${p}` });
        continue;
      }
      if (text === "" && before != null) ops.push({ op: "remove", path: `${path}/params/${p}` });
      else if (text !== "" && String(before) !== text)
        ops.push({ op: "add", path: `${path}/params/${p}`, value: paramValue(p, text) });
    }
    const location = {
      face,
      note: note.trim(),
      face_acknowledged: face === "unknown" ? ack : false,
      // unchanged: sent back as it is (where it came from stays); changed: the reviewer's
      axial_position: !axialEnd
        ? null
        : f.location.axial_position &&
            f.location.axial_position.from_end === axialEnd &&
            f.location.axial_position.distance_mm === Number(axialDist || 0)
          ? f.location.axial_position
          : { from_end: axialEnd, distance_mm: Number(axialDist || 0) },
      // the view the face was read from no longer applies once the user changes the face
      view: face === f.location.face ? (f.location.view ?? null) : null,
      view_edge: face === f.location.face ? (f.location.view_edge ?? null) : null,
      position_refs: f.location.position_refs ?? [],
    };
    const current = {
      face: f.location.face,
      note: f.location.note ?? "",
      face_acknowledged: !!f.location.face_acknowledged,
      axial_position: f.location.axial_position ?? null,
      view: f.location.view ?? null,
      view_edge: f.location.view_edge ?? null,
      position_refs: f.location.position_refs ?? [],
    };
    if (JSON.stringify(location) !== JSON.stringify(current))
      ops.push({ op: "replace", path: `${path}/location`, value: location });
    if (ops.length === 0) return;
    onPatch(ops, `${f.id} saved.`);
  }

  const unused = allRefs(facts).filter((r) => !(f.source_refs ?? []).includes(r));

  return (
    <div className="space-y-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-ink/80">Type</label>
        <select value={type} onChange={(e) => setType(e.target.value)} className={inputCls}>
          {vocab.feature_types.map((t) => (
            <option key={t.code} value={t.code}>
              {t.name} ({t.code}){t.rotational ? " · turned" : ""}
            </option>
          ))}
        </select>
        <label className="ml-3 flex items-center gap-1.5">
          <span className="text-ink/80">Quantity</span>
          <input
            value={quantity}
            onChange={(e) => setQuantity(e.target.value)}
            inputMode="numeric"
            className={`${inputCls} w-16`}
          />
        </label>
      </div>

      <div className="edit-params grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {names.map((p) => (
          <label key={p} className="flex items-center gap-2">
            <span className="w-40 text-ink/80">
              {p}
              {info?.required_params.includes(p) && <span className="text-error"> *</span>}
              {!allowedNow.has(p) && <span className="block text-xs text-error">not a {type} param: removed on save</span>}
              {unitOf(p) && <span className="text-xs text-muted"> ({unitOf(p)})</span>}
            </span>
            {BOOL_PARAMS.has(p) ? (
              <select value={values[p] ?? ""} onChange={(e) => setValues({ ...values, [p]: e.target.value })} className={inputCls}>
                <option value="">–</option>
                <option value="true">yes</option>
                <option value="false">no</option>
              </select>
            ) : (
              <input
                value={values[p] ?? ""}
                onChange={(e) => setValues({ ...values, [p]: e.target.value })}
                inputMode={TEXT_PARAMS.has(p) ? "text" : "decimal"}
                disabled={!allowedNow.has(p)}
                className={`${inputCls} w-28 ${allowedNow.has(p) ? "" : "line-through opacity-60"}`}
              />
            )}
          </label>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-3 border-t pt-2">
        {!rotational && (
          <label className="flex items-center gap-1.5">
            <span className="text-ink/80">Face</span>
            <select value={face} onChange={(e) => setFace(e.target.value as Face)} className={inputCls}>
              {vocab.faces.map((x) => (
                <option key={x} value={x}>{x}</option>
              ))}
            </select>
          </label>
        )}
        {!rotational && face === "unknown" && (
          <label className="flex items-center gap-1.5">
            <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
            <span>acknowledge: the face is unknown</span>
          </label>
        )}
        {(rotational || roundPart) && (
          <label className="flex items-center gap-1.5">
            <span className="text-ink/80">
              Axial position{rotational ? <span className="text-error"> *</span> : " (or a face)"}
            </span>
            <input
              value={axialDist}
              onChange={(e) => setAxialDist(e.target.value)}
              inputMode="decimal"
              placeholder="mm"
              className={`${inputCls} w-20`}
            />
            <span>mm from the</span>
            <select value={axialEnd} onChange={(e) => setAxialEnd(e.target.value)} className={inputCls}>
              <option value="">– (none)</option>
              <option value="left">left end</option>
              <option value="right">right end</option>
            </select>
          </label>
        )}
        <label className="flex flex-1 items-center gap-1.5">
          <span className="text-ink/80">Note</span>
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} className={`${inputCls} min-w-40 flex-1`} />
        </label>
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t pt-2">
        <button onClick={save} className="rounded-md bg-accent px-3 py-1 text-sm font-medium text-white hover:bg-accent-light hover:text-canvas">
          Save {f.id}
        </button>
        <span className="mx-2 text-muted/60">|</span>
        <select value={attach} onChange={(e) => setAttach(e.target.value)} className={`${inputCls} max-w-xs`}>
          <option value="">Attach a verified fact…</option>
          {unused.map((r) => (
            <option key={r} value={r}>
              {r} {factText(facts, r)}
            </option>
          ))}
        </select>
        <button
          disabled={!attach}
          onClick={() => onPatch([{ op: "add", path: `${path}/source_refs/-`, value: attach }], `${attach} attached to ${f.id}.`)}
          className={buttonCls}
        >
          Attach
        </button>
        <span className="flex-1" />
        <button
          onClick={async () => {
            if (await askConfirm(`Remove ${f.id} (${f.type}) from the part model?`))
              onPatch([{ op: "remove", path }], `${f.id} removed.`);
          }}
          className="rounded-md border border-error/50 bg-surface px-3 py-1 text-sm font-medium text-error hover:bg-error/10"
        >
          Remove feature
        </button>
      </div>
    </div>
  );
}

"use client";

/**
 * The plan's steps in order, grouped by setup: step no., feature (readable, with its main
 * size), operation, tool (+ holder), status, tolerance to check, notes. A step that needs
 * review, or whose feature has review items, has a red bar and, until the plan is approved,
 * "▲ N to check" beside its number. Under each tool code its short catalogue name; the
 * "choose HSS or carbide" note goes once a tool is chosen (as the PDF). When tool availability
 * changed after planning, a step whose status would now differ shows both (⟳).
 *
 * Edits (when the version can be edited): ↑ / ↓ move a step past its neighbour, "setup"
 * moves it to the end of another setup, "Tool" opens the tool picker, ✕ deletes it.
 *
 * The chat (Phase F): a step the chat's shown proposal would change is outlined ("proposed"),
 * and a step a proposal accepted from the chat changed is marked "changed from chat"
 * (chatStyle.rowMark).
 */

import { Fragment, useState } from "react";

import type { PlanEdit, PlanStep, ProcessPlan, ReviewItem } from "@/lib/api/processPlan";

import {
  featureText,
  itemsOfStep,
  shortToolName,
  shownNote,
  smallButtonCls,
  StepStatus,
  toCheck,
  withArticle,
} from "./parts";
import { rowMark } from "./chatStyle";
import ToolPicker from "./ToolPicker";

export default function StepTable({
  drawingId,
  plan,
  items,
  editable,
  busy,
  onEdit,
  proposed,
  changed,
}: {
  drawingId: string;
  plan: ProcessPlan;
  items: ReviewItem[];
  editable: boolean;
  busy: boolean;
  onEdit: (edit: PlanEdit, describe: string) => void;
  /** Steps the chat's shown proposal would change. */
  proposed?: Set<string>;
  /** Steps a proposal accepted from the chat changed. */
  changed?: Set<string>;
}) {
  const [picking, setPicking] = useState<string | null>(null);
  const steps = plan.plan.steps;
  const setups = plan.plan.setups;
  const firstOfFeature = new Set<string>();
  const seen = new Set<string>();
  for (const s of steps) {
    const f = s.feature_ids[0];
    if (!seen.has(f)) {
      seen.add(f);
      firstOfFeature.add(s.step_key);
    }
  }
  const groups: { setup: number | null; steps: PlanStep[] }[] = [];
  for (const s of steps) {
    const last = groups[groups.length - 1];
    if (last && last.setup === s.setup_no) last.steps.push(s);
    else groups.push({ setup: s.setup_no ?? null, steps: [s] });
  }

  function move(step: PlanStep, delta: -1 | 1) {
    const i = steps.findIndex((s) => s.step_key === step.step_key);
    const other = steps[i + delta];
    if (!other) return;
    onEdit(
      delta < 0
        ? { op: "move", step: step.step_key, before: other.step_key }
        : { op: "move", step: step.step_key, after: other.step_key },
      `step ${step.step_no} moved ${delta < 0 ? "up" : "down"}`,
    );
  }

  function toSetup(step: PlanStep, setup: number) {
    const inSetup = steps.filter((s) => s.setup_no === setup && s.step_key !== step.step_key);
    const anchor = inSetup[inSetup.length - 1];
    if (!anchor) return;
    onEdit(
      { op: "move", step: step.step_key, after: anchor.step_key, setup_no: setup },
      `step ${step.step_no} moved to setup ${setup}`,
    );
  }

  function remove(step: PlanStep) {
    const extra = step.optional ? " The method marks it as optional." : " The method does not mark it as optional.";
    if (!window.confirm(`Delete step ${step.step_no} (${step.operation_name})?${extra}`)) return;
    onEdit({ op: "delete", step: step.step_key }, `step ${step.step_no} deleted`);
  }

  return (
    <div className="overflow-x-auto rounded-xl border bg-white shadow-sm">
      <table className="w-full text-left text-sm">
        <thead className="bg-slate-100 text-xs uppercase text-slate-600">
          <tr>
            <th className="px-2 py-2">No.</th>
            <th className="px-2 py-2">Feature</th>
            <th className="px-2 py-2">Operation</th>
            <th className="px-2 py-2">Tool (+ holder)</th>
            <th className="px-2 py-2">Status</th>
            <th className="px-2 py-2">Tolerance to check</th>
            <th className="px-2 py-2">Notes</th>
            {editable && <th className="px-2 py-2">Edit</th>}
          </tr>
        </thead>
        <tbody>
          {groups.map((g, gi) => {
            const setup = setups.find((u) => u.number === g.setup);
            return (
              <Fragment key={`g${gi}`}>
                <tr id={g.setup != null ? `setup-${g.setup}` : undefined} className="border-t-2 border-slate-300 bg-slate-50">
                  <td colSpan={editable ? 8 : 7} className="px-2 py-1.5 font-semibold text-slate-800">
                    Setup {g.setup ?? "–"} · {setup?.kind ?? ""} · {setup?.label ?? ""}
                    {setup?.needs_review && (
                      <span className="ml-2 text-xs font-bold text-red-700">
                        ▲ {setup.review_reasons.join("; ")}
                      </span>
                    )}
                  </td>
                </tr>
                {g.steps.map((s) => {
                  const its = itemsOfStep(s, items);
                  const flagged = s.status === "needs_review" || its.length > 0;
                  const live = plan.live_statuses?.[s.step_key];
                  const ids = [`step-${s.step_key}`];
                  const featureAnchor = firstOfFeature.has(s.step_key) ? `feature-${s.feature_ids[0]}` : null;
                  const isProposed = proposed?.has(s.step_key) ?? false;
                  const isChanged = !isProposed && (changed?.has(s.step_key) ?? false);
                  return (
                    <Fragment key={s.step_key}>
                      <tr
                        id={ids[0]}
                        className={`border-t align-top ${flagged ? "border-l-4 border-l-red-500" : ""} ${
                          isProposed ? rowMark.proposed : isChanged ? rowMark.changed : s.status === "needs_review" ? "bg-red-50" : ""
                        }`}
                      >
                        <td className="whitespace-nowrap px-2 py-1.5 font-mono">
                          {featureAnchor && <span id={featureAnchor} />}
                          {s.step_no}
                          {flagged && plan.status !== "approved" && (
                            <span className="ml-1 whitespace-nowrap font-sans text-xs font-bold text-red-600" title={its.map((i) => i.text).join("\n")}>
                              ▲{its.length > 0 ? ` ${toCheck(its.length)}` : ""}
                            </span>
                          )}
                          {isProposed && <div className={rowMark.proposedTag}>proposed</div>}
                          {isChanged && <div className={rowMark.changedTag}>changed from chat</div>}
                        </td>
                        <td className="px-2 py-1.5">{featureText(s, plan)}</td>
                        <td className="px-2 py-1.5">{s.operation_name}</td>
                        <td className="px-2 py-1.5 font-mono text-xs">
                          {s.tool ? (
                            <>
                              <div>{s.tool.tool_code}</div>
                              <div className="font-sans text-slate-600">{shortToolName(s.tool.name)}</div>
                              {s.partner && (
                                <>
                                  <div className="text-slate-500">+ {s.partner.tool_code}</div>
                                  <div className="font-sans text-slate-500">{shortToolName(s.partner.name)}</div>
                                </>
                              )}
                              {(s.tool.substitute_name ?? s.tool.substitute_for) && (
                                <div className="font-sans text-slate-500">
                                  in place of {withArticle(s.tool.substitute_name ?? s.tool.substitute_for ?? "")}
                                </div>
                              )}
                            </>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="px-2 py-1.5">
                          <StepStatus status={s.status} />
                          {live && live !== s.status && (
                            <div className="mt-0.5 whitespace-nowrap text-xs text-blue-700" title="Tool availability changed after planning">
                              ⟳ now <StepStatus status={live} />
                            </div>
                          )}
                        </td>
                        <td className="px-2 py-1.5 text-xs">{s.tolerance ?? ""}</td>
                        <td className="space-y-0.5 px-2 py-1.5 text-xs">
                          {shownNote(s) && <div className="text-slate-700">{shownNote(s)}</div>}
                          {s.hint && <div className="text-slate-700">{s.hint}</div>}
                          {s.optional && <div className="text-slate-500">optional step</div>}
                          {s.edited && <div className="text-slate-500">edited by hand</div>}
                          {s.status === "needs_review" && s.review_reason && (
                            <div className="font-medium text-red-700">▲ {s.review_reason}</div>
                          )}
                          {(s.tool_warnings ?? []).map((w) => (
                            <div key={w} className="text-amber-800">⚠ {w}</div>
                          ))}
                        </td>
                        {editable && (
                          <td className="whitespace-nowrap px-2 py-1.5">
                            <div className="flex items-center gap-1">
                              <button className={smallButtonCls} disabled={busy || s === steps[0]} onClick={() => move(s, -1)} title="Move up">↑</button>
                              <button className={smallButtonCls} disabled={busy || s === steps[steps.length - 1]} onClick={() => move(s, 1)} title="Move down">↓</button>
                              <select
                                className="rounded border border-slate-300 px-1 py-0.5 text-xs"
                                disabled={busy || setups.length < 2}
                                value=""
                                onChange={(e) => e.target.value && toSetup(s, Number(e.target.value))}
                                title="Move to the end of another setup"
                              >
                                <option value="">setup…</option>
                                {setups
                                  .filter((u) => u.number !== s.setup_no)
                                  .map((u) => (
                                    <option key={u.number} value={u.number}>
                                      to setup {u.number}
                                    </option>
                                  ))}
                              </select>
                              <button className={smallButtonCls} disabled={busy} onClick={() => setPicking(s.step_key)}>Tool</button>
                              <button className={`${smallButtonCls} text-red-700`} disabled={busy} onClick={() => remove(s)} title="Delete this step">✕</button>
                            </div>
                          </td>
                        )}
                      </tr>
                      {editable && picking === s.step_key && (
                        <tr>
                          <td colSpan={8} className="px-2 pb-2">
                            <ToolPicker
                              drawingId={drawingId}
                              version={plan.version}
                              step={s}
                              busy={busy}
                              onCancel={() => setPicking(null)}
                              onPick={(c) => {
                                setPicking(null);
                                onEdit({ op: "change_tool", step: s.step_key, ...c }, `tool of step ${s.step_no} changed to ${c.tool_code}`);
                              }}
                            />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </Fragment>
            );
          })}
        </tbody>
      </table>
      {(plan.plan.deleted_steps ?? []).length > 0 && (
        <div className="border-t p-3 text-xs text-slate-600">
          <span className="font-medium">Deleted steps ({plan.plan.deleted_steps?.length}):</span>{" "}
          {(plan.plan.deleted_steps ?? [])
            .map((d) => `${d.step.operation_name} (${featureText(d.step, plan)})${d.deleted_by ? ` by ${d.deleted_by}` : ""}`)
            .join(" · ")}
        </div>
      )}
    </div>
  );
}

"use client";

/**
 * The plan's steps in order, one card per setup as in the Figma design: step no., operation,
 * feature (readable, with its main size), tool (its name, then its code; + holder), status,
 * then tolerance to check and notes (not in the design, kept). A step that needs review, or
 * whose feature has review items, has an amber bar and a warning icon with "N to check" under
 * its number; on an approved plan the items were acknowledged, so it shows "✓ N checked"
 * without the bar (the bar stays only on a step whose status is still "Needs review"). The "choose HSS or carbide" note goes once a tool
 * is chosen (as the PDF). When tool availability changed after planning, a step whose status
 * would now differ shows both (⟳).
 *
 * Edits (in "Edit steps" mode, when the version can be edited): ↑ / ↓ move a step past its
 * neighbour, "setup" moves it to the end of another setup, "Tool" opens the tool picker, ✕
 * deletes it.
 *
 * The chat (Phase F): a step the chat's shown proposal would change is outlined ("proposed"),
 * and a step a proposal accepted from the chat changed is marked "changed from chat"
 * (chatStyle.rowMark).
 */

import { Fragment, useState } from "react";

import { ui } from "@/components/ui/design";
import { OkIcon, WarningIcon } from "@/components/ui/icons";
import type { PlanEdit, PlanStep, ProcessPlan, ReviewItem } from "@/lib/api/processPlan";

import { rowMark } from "./chatStyle";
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
import ToolPicker from "./ToolPicker";
import { askConfirm } from "@/components/ui/ConfirmDialog";

const th = "px-2 py-2 text-[11px] font-semibold text-muted";
const td = "px-2 py-[11px] align-top";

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
  /** "Edit steps" is on and the version can be edited. */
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
  const columns = editable ? 8 : 7;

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

  async function remove(step: PlanStep) {
    const extra = step.optional ? " The method marks it as optional." : " The method does not mark it as optional.";
    if (!(await askConfirm(`Delete step ${step.step_no} (${step.operation_name})?${extra}`))) return;
    onEdit({ op: "delete", step: step.step_key }, `step ${step.step_no} deleted`);
  }

  return (
    <div className="space-y-5">
      {groups.map((g, gi) => {
        const setup = setups.find((u) => u.number === g.setup);
        return (
          <section
            key={`g${gi}`}
            id={g.setup != null ? `setup-${g.setup}` : undefined}
            className={`${ui.card} overflow-hidden`}
          >
            <div className={ui.cardHead}>
              <h2 className={ui.cardTitle}>
                Setup {g.setup ?? "–"}
                {setup?.kind ? ` · ${setup.kind}` : ""}
                {setup?.label ? ` · ${setup.label}` : ""}
              </h2>
              {setup?.needs_review && (
                <span className="inline-flex items-start gap-1.5 text-[13px] text-caution">
                  <WarningIcon className="mt-0.5" />
                  <span>
                    <span className="font-semibold">Needs review:</span> {setup.review_reasons.join("; ")}
                  </span>
                </span>
              )}
            </div>
            <div className="overflow-x-auto">
              {/* The design's columns (Step, Operation, Feature, Tool, Status) a little narrower than
                  in Figma, to leave Notes room on a laptop screen; below the minimum width the
                  card scrolls sideways instead of squeezing the text. */}
              <table className={`w-full table-fixed text-left text-[13px] ${editable ? "min-w-[1240px]" : "min-w-[1100px]"}`}>
                <colgroup>
                  <col className="w-[84px]" />
                  <col className="w-[170px]" />
                  <col className="w-[170px]" />
                  <col className="w-[240px]" />
                  <col className="w-[124px]" />
                  <col className="w-[112px]" />
                  <col />
                  {editable && <col className="w-[156px]" />}
                </colgroup>
                <thead className="border-b border-line">
                  <tr>
                    <th className={`${th} pl-4`}>Step</th>
                    <th className={th}>Operation</th>
                    <th className={th}>Feature</th>
                    <th className={th}>Tool</th>
                    <th className={th}>Status</th>
                    <th className={th}>Tolerance to check</th>
                    <th className={`${th} ${editable ? "" : "pr-4"}`}>Notes</th>
                    {editable && <th className={`${th} pr-4`}>Edit</th>}
                  </tr>
                </thead>
                <tbody>
                  {g.steps.map((s) => {
                    const its = itemsOfStep(s, items);
                    const approved = plan.status === "approved";
                    // amber bar: something to check. On an approved plan the items were acknowledged
                    // at approval, so only a step whose status still says "Needs review" keeps it.
                    const flagged = s.status === "needs_review" || (!approved && its.length > 0);
                    const live = plan.live_statuses?.[s.step_key];
                    const featureAnchor = firstOfFeature.has(s.step_key) ? `feature-${s.feature_ids[0]}` : null;
                    const isProposed = proposed?.has(s.step_key) ?? false;
                    const isChanged = !isProposed && (changed?.has(s.step_key) ?? false);
                    const rowTone = isProposed
                      ? rowMark.proposed
                      : isChanged
                        ? rowMark.changed
                        : s.status === "needs_review"
                          ? "bg-caution/[0.06]"
                          : "";
                    return (
                      <Fragment key={s.step_key}>
                        <tr id={`step-${s.step_key}`} className={`border-b border-line last:border-b-0 ${rowTone}`}>
                          <td className={`${td} pl-4 ${flagged ? "shadow-[inset_3px_0_0_#fbbf24]" : ""}`}>
                            {featureAnchor && <span id={featureAnchor} />}
                            <div className="tabular-nums">{s.step_no}</div>
                            {flagged && !approved && (
                              <div
                                className="mt-0.5 flex items-center gap-1 whitespace-nowrap text-[11px] font-semibold text-caution"
                                title={its.map((i) => i.text).join("\n") || "Needs review"}
                              >
                                <WarningIcon />
                                {its.length > 0 ? toCheck(its.length) : "To check"}
                              </div>
                            )}
                            {approved && its.length > 0 && (
                              <div
                                className="mt-0.5 flex items-center gap-1 whitespace-nowrap text-[11px] text-muted"
                                title={`Acknowledged at approval:\n${its.map((i) => i.text).join("\n")}`}
                              >
                                <OkIcon />
                                {its.length} checked
                              </div>
                            )}
                            {approved && flagged && its.length === 0 && (
                              <div className="mt-0.5 flex items-center gap-1 whitespace-nowrap text-[11px] font-semibold text-caution">
                                <WarningIcon />
                                To check
                              </div>
                            )}
                            {isProposed && <div className={rowMark.proposedTag}>proposed</div>}
                            {isChanged && <div className={rowMark.changedTag}>changed from chat</div>}
                          </td>
                          <td className={td}>{s.operation_name}</td>
                          <td className={td}>{featureText(s, plan)}</td>
                          <td className={td}>
                            {s.tool ? (
                              <>
                                <div>{shortToolName(s.tool.name)}</div>
                                <div className="break-all font-mono text-xs text-muted">{s.tool.tool_code}</div>
                                {s.partner && (
                                  <div className="mt-1 text-muted">
                                    <div>+ {shortToolName(s.partner.name)}</div>
                                    <div className="break-all font-mono text-xs">{s.partner.tool_code}</div>
                                  </div>
                                )}
                                {(s.tool.substitute_name ?? s.tool.substitute_for) && (
                                  <div className="mt-1 text-xs text-muted">
                                    in place of {withArticle(s.tool.substitute_name ?? s.tool.substitute_for ?? "")}
                                  </div>
                                )}
                              </>
                            ) : (
                              <span className="text-muted">—</span>
                            )}
                          </td>
                          <td className={td}>
                            <StepStatus status={s.status} />
                            {live && live !== s.status && (
                              <div className="mt-1 whitespace-nowrap text-xs text-info" title="Tool availability changed after planning">
                                ⟳ now <StepStatus status={live} />
                              </div>
                            )}
                          </td>
                          <td className={td}>{s.tolerance ?? ""}</td>
                          <td className={`${td} space-y-1 ${editable ? "" : "pr-4"}`}>
                            {shownNote(s) && <div>{shownNote(s)}</div>}
                            {s.hint && <div>{s.hint}</div>}
                            {s.optional && <div className="text-muted">Optional step</div>}
                            {s.edited && <div className="text-muted">Edited by hand</div>}
                            {s.status === "needs_review" && s.review_reason && (
                              <div className="flex items-start gap-1.5 text-caution">
                                <WarningIcon className="mt-0.5" />
                                <span>{s.review_reason}</span>
                              </div>
                            )}
                            {(s.tool_warnings ?? []).map((w) => (
                              <div key={w} className="flex items-start gap-1.5 text-caution">
                                <WarningIcon className="mt-0.5" />
                                <span>{w}</span>
                              </div>
                            ))}
                          </td>
                          {editable && (
                            <td className={`${td} pr-4`}>
                              <div className="grid w-[132px] grid-cols-[1fr_1fr_auto_1fr] gap-1">
                                <button className={smallButtonCls} disabled={busy || s === steps[0]} onClick={() => move(s, -1)} title="Move up" aria-label={`Move step ${s.step_no} up`}>↑</button>
                                <button className={smallButtonCls} disabled={busy || s === steps[steps.length - 1]} onClick={() => move(s, 1)} title="Move down" aria-label={`Move step ${s.step_no} down`}>↓</button>
                                <button className={smallButtonCls} disabled={busy} onClick={() => setPicking(s.step_key)}>Tool</button>
                                <button className={`${smallButtonCls} text-error`} disabled={busy} onClick={() => remove(s)} title="Delete this step" aria-label={`Delete step ${s.step_no}`}>✕</button>
                                <select
                                  className={`${ui.inputSmall} col-span-4`}
                                  disabled={busy || setups.length < 2}
                                  value=""
                                  onChange={(e) => e.target.value && toSetup(s, Number(e.target.value))}
                                  title="Move to the end of another setup"
                                  aria-label={`Move step ${s.step_no} to another setup`}
                                >
                                  <option value="">Move to setup…</option>
                                  {setups
                                    .filter((u) => u.number !== s.setup_no)
                                    .map((u) => (
                                      <option key={u.number} value={u.number}>
                                        to setup {u.number}
                                      </option>
                                    ))}
                                </select>
                              </div>
                            </td>
                          )}
                        </tr>
                        {editable && picking === s.step_key && (
                          <tr className="border-b border-line">
                            <td colSpan={columns} className="px-4 pb-3 pt-1">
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
                </tbody>
              </table>
            </div>
          </section>
        );
      })}
      {(plan.plan.deleted_steps ?? []).length > 0 && (
        <div className={`${ui.card} px-4 py-3 text-xs text-muted`}>
          <span className="font-semibold text-ink">Deleted steps ({plan.plan.deleted_steps?.length}):</span>{" "}
          {(plan.plan.deleted_steps ?? [])
            .map((d) => `${d.step.operation_name} (${featureText(d.step, plan)})${d.deleted_by ? ` by ${d.deleted_by}` : ""}`)
            .join(" · ")}
        </div>
      )}
    </div>
  );
}

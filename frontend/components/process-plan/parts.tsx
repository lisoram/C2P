/**
 * Small shared pieces of the process plan screen (interim UI, Module 4).
 */

import type { PlanStep, ProcessPlan, ReviewItem } from "@/lib/api/processPlan";

const STATUS: Record<string, { cls: string; text: string }> = {
  ready: { cls: "border-green-200 bg-green-50 text-green-800", text: "ready" },
  waiting: { cls: "border-amber-300 bg-amber-50 text-amber-800", text: "waiting" },
  outsource: { cls: "border-slate-300 bg-slate-100 text-slate-700", text: "outsource" },
  needs_review: { cls: "border-red-400 bg-red-100 text-red-800 font-bold", text: "NEEDS REVIEW" },
};

export function StepStatus({ status }: { status: string | null | undefined }) {
  const s = STATUS[status ?? ""] ?? { cls: "border-slate-200 bg-white text-slate-500", text: status ?? "–" };
  return (
    <span className={`inline-block whitespace-nowrap rounded-full border px-2 py-0.5 text-xs ${s.cls}`}>{s.text}</span>
  );
}

function split(where: string): [string, string] {
  const i = where.indexOf(":");
  return i < 0 ? [where, ""] : [where.slice(0, i), where.slice(i + 1)];
}

/** The features an item is on (editing.group_fids): "feature:F3" → [F3]; "features:F5,F6" →
 * [F5, F6] (the reasons of several features as one item). */
export function groupFids(where: string): string[] {
  const [kind, ref] = split(where);
  return kind === "features" ? ref.split(",") : kind === "feature" ? [ref] : [];
}

/** "feature:F3" → "F3 · bore Ø51"; "features:F5,F6" → "F5 · …, F6 · …"; "step:F3.1" →
 * "Step 30 · F3 · bore Ø51"; "setup:1" → "Setup 1" (as the process sheet). */
export function whereText(where: string, plan: ProcessPlan): string {
  const [kind, ref] = split(where);
  if (kind === "feature" || kind === "features")
    return groupFids(where).map((f) => plan.feature_labels?.[f] ?? f).join(", ");
  if (kind === "setup") return `Setup ${ref}`;
  if (kind === "step") {
    const fid = ref.split(".")[0];
    const label = plan.feature_labels?.[fid] ?? fid;
    const step = plan.plan.steps.find((s) => s.step_key === ref);
    return step ? `Step ${step.step_no} · ${label}` : label;
  }
  return { plan: "Plan", part_model: "Part model", edit: "Edit" }[kind] ?? where;
}

/** The label beside a step number, as on the process sheet: "2 to check". */
export function toCheck(count: number): string {
  return count > 0 ? `${count} to check` : "";
}

/** Notes about which tool to choose: not shown once a tool is chosen (wording.TOOL_CHOICE_NOTES;
 * the second is a plan saved before the wording). The saved note is kept. */
export const TOOL_CHOICE_NOTES = [
  "HSS or carbide: choose by what suits the material and what is in stock.",
  "HSS or carbide; choose by material suitability and stock",
];

/** The step's note as shown, as on the process sheet (wording.shown_note). */
export function shownNote(step: PlanStep): string | null {
  if (step.tool && step.note && TOOL_CHOICE_NOTES.includes(step.note)) return null;
  return step.note ?? null;
}

/** A tool's catalogue name without its hole-type remark, as on the process sheet
 * (wording.short_tool_name): "Spiral flute tap M6 6H (blind holes)" → "Spiral flute tap M6 6H". */
export function shortToolName(name: string): string {
  return name.replace(/\s*\((?:blind|through) holes?\)/g, "").trim();
}

/** "Solid roughing end mill (chipbreaker)" → "a solid roughing end mill (chipbreaker)", as the
 * process sheet (wording.with_article); a code from a plan saved before is shown as it is. */
export function withArticle(name: string): string {
  if (name.includes("_") || name === name.toUpperCase()) return name;
  const word = name[1] && name[1] === name[1].toLowerCase() ? name[0].toLowerCase() + name.slice(1) : name;
  const first = word.split(" ")[0];
  const vowel = "aeiou".includes(first[0] ?? "") || (first === first.toUpperCase() && "AEFHILMNORSX".includes(first[0] ?? ""));
  return `${vowel ? "an" : "a"} ${word}`;
}

/** Where on the page a review item points to (an element id), if anywhere. */
export function anchorOf(where: string): string | null {
  const [kind, ref] = split(where);
  if (kind === "feature" || kind === "features") return `feature-${groupFids(where)[0]}`;
  if (kind === "step") return `step-${ref}`;
  if (kind === "setup") return `setup-${ref}`;
  return null;
}

/** The review items of one step: its features' (alone or with others) and its own. */
export function itemsOfStep(step: PlanStep, items: ReviewItem[]): ReviewItem[] {
  const fids = new Set(step.feature_ids);
  return items.filter(
    (i) => i.where === `step:${step.step_key}` || groupFids(i.where).some((f) => fids.has(f)),
  );
}

export function featureText(step: PlanStep, plan: ProcessPlan): string {
  return step.feature_ids.map((f) => plan.feature_labels?.[f] ?? f).join(", ");
}

export function scrollTo(id: string) {
  const el = document.getElementById(id);
  if (!el) return;
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  el.classList.add("ring-2", "ring-red-400");
  setTimeout(() => el.classList.remove("ring-2", "ring-red-400"), 1500);
}

export const when = (iso?: string | null) =>
  iso ? new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "";

export const buttonCls =
  "rounded-md border border-slate-300 bg-white px-3 py-1 text-sm font-medium hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50";
export const smallButtonCls =
  "rounded border border-slate-300 bg-white px-1.5 py-0.5 text-xs hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40";
export const inputCls =
  "rounded border border-slate-300 px-1.5 py-0.5 text-sm disabled:bg-slate-100 disabled:text-slate-500";

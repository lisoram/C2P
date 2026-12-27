/**
 * Small shared pieces of the process plan screen (Module 4), on the dark Figma design.
 */

import { ui } from "@/components/ui/design";
import { WarningIcon } from "@/components/ui/icons";
import type { PlanStep, ProcessPlan, ReviewItem } from "@/lib/api/processPlan";
import { scrollBehavior } from "@/lib/motion";

/** A step's status, as the design: a word in semibold. "Needs review" is amber with an icon,
 * never the brand red; "waiting" is the design's light red. */
const STATUS: Record<string, { cls: string; text: string; icon?: boolean }> = {
  ready: { cls: "text-ink", text: "Ready" },
  waiting: { cls: "text-accent-light", text: "Waiting" },
  outsource: { cls: "text-muted", text: "Outsource" },
  needs_review: { cls: "text-caution", text: "Needs review", icon: true },
};

export function StepStatus({ status }: { status: string | null | undefined }) {
  const s = STATUS[status ?? ""] ?? { cls: "text-muted", text: status ?? "–" };
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap text-[13px] font-semibold ${s.cls}`}>
      {s.icon && <WarningIcon />}
      {s.text}
    </span>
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
  el.scrollIntoView({ behavior: scrollBehavior(), block: "center" });
  el.classList.add("ring-2", "ring-inset", "ring-caution");
  setTimeout(() => el.classList.remove("ring-2", "ring-inset", "ring-caution"), 1500);
}

export const when = (iso?: string | null) =>
  iso ? new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "";

export const buttonCls = ui.small;
export const smallButtonCls = ui.small;
export const inputCls = ui.inputSmall;

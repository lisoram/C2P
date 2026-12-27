/**
 * Small shared pieces of the part-model review screen (Module 2.5), on the dark Figma
 * design: message boxes with an icon and a word, cards with the design's heading row.
 */

import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { ErrorIcon, WarningIcon } from "@/components/ui/icons";
import type { ApiError, PatchOperation } from "@/lib/api";
import type { GateIssue } from "@/lib/api/partModel";

export type Tone = "error" | "warn" | "ok" | "info";

export function Box({ tone, children }: { tone: Tone; children: React.ReactNode }) {
  return (
    <Callout tone={tone} label={tone === "ok" ? "" : undefined}>
      {children}
    </Callout>
  );
}

/** A card with the design's heading row (15 px title, border under it). `flush`: the body
 * has no padding (a table that runs to the card's edges). */
export function Panel({
  title,
  issues,
  right,
  children,
  id,
  flush = false,
}: {
  title: string;
  issues?: GateIssue[];
  right?: React.ReactNode;
  children: React.ReactNode;
  id?: string;
  flush?: boolean;
}) {
  const blocked = (issues?.length ?? 0) > 0;
  return (
    <section
      id={id}
      className={`scroll-mt-[calc(var(--app-header-h)+1rem)] overflow-hidden text-sm ${ui.card} ${blocked ? "border-error/50 ring-1 ring-error/40" : ""}`}
    >
      <div className={ui.cardHead}>
        <h2 className={ui.cardTitle}>{title}</h2>
        {right}
      </div>
      <div className={flush ? "" : "p-4"}>
        {blocked && (
          <div className={flush ? "px-4 pt-3" : ""}>
            <IssueList issues={issues!} />
          </div>
        )}
        {children}
      </div>
    </section>
  );
}

/** Gate issues shown next to the thing they are about; warnings (they do not block) in amber. */
export function IssueList({ issues, warning = false }: { issues: GateIssue[]; warning?: boolean }) {
  if (issues.length === 0) return null;
  return (
    <ul className="mb-2 space-y-0.5">
      {issues.map((i, n) => (
        <li key={n} className={`flex gap-1.5 text-xs ${warning ? "text-caution" : "text-error"}`}>
          {warning ? <WarningIcon className="mt-px" /> : <ErrorIcon className="mt-px" />}
          <span>
            <span className="font-semibold">{warning ? "Warning:" : "Blocks confirming:"}</span> {i.message}
          </span>
        </li>
      ))}
    </ul>
  );
}

const CONFIDENCE: Record<string, string> = {
  high: "border-ok/30 bg-ok/[0.06] text-ok",
  medium: "border-caution/50 bg-caution/[0.07] text-caution",
  low: "border-error/50 bg-error/15 text-error font-semibold",
};

export function ConfidenceBadge({ value }: { value: string }) {
  return (
    <span className={`inline-block rounded-full border px-2 py-0.5 text-xs ${CONFIDENCE[value] ?? ""}`}>
      {value === "low" ? "⚠ low" : value}
    </span>
  );
}

export function Pill({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <span className={`inline-block rounded-full border bg-canvas px-2 py-0.5 text-xs text-ink/80 ${className}`}>
      {children}
    </span>
  );
}

/** Numbers as stored (mm, µm), without float noise. */
export const num = (v: number | null | undefined) =>
  v == null ? "–" : String(Math.round(v * 10000) / 10000);

export const when = (iso?: string | null) => (iso ? new Date(iso).toLocaleString("en-IN") : "");

/** The page's write function: sends operations, returns true when stored. */
export type ApplyPatch = (ops: PatchOperation[], okText?: string) => Promise<boolean>;

/** A readable sentence for any API error of this screen (422 lists the first problems). */
export function describeError(err: unknown): string {
  const e = err as ApiError;
  const errors = (e.details?.errors as { path?: string; problem?: string }[] | undefined) ?? [];
  const detail = errors
    .slice(0, 3)
    .map((x) => `${x.path ?? ""} ${x.problem ?? ""}`.trim())
    .join("; ");
  return `${e.message}${detail ? `: ${detail}` : ""} (${e.code})`;
}

export const inputCls =
  "rounded-md border border-line bg-canvas px-1.5 py-0.5 text-sm text-ink disabled:opacity-50 disabled:text-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent-light";
export const buttonCls =
  "rounded-md border border-line bg-surface px-3 py-1 text-sm font-medium text-ink transition-colors duration-200 ease-out hover:border-accent disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:border-line";

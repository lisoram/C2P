/**
 * Small shared pieces of the part-model review screen (interim UI, Module 2.5).
 */

import type { ApiError, PatchOperation } from "@/lib/api";
import type { GateIssue } from "@/lib/api/partModel";

export type Tone = "error" | "warn" | "ok" | "info";

export function Box({ tone, children }: { tone: Tone; children: React.ReactNode }) {
  const cls = {
    error: "border-red-200 bg-red-50 text-red-700",
    warn: "border-amber-200 bg-amber-50 text-amber-800",
    ok: "border-green-200 bg-green-50 text-green-800",
    info: "border-blue-200 bg-blue-50 text-blue-800",
  }[tone];
  return <div className={`rounded-lg border p-3 text-sm ${cls}`}>{children}</div>;
}

export function Panel({
  title,
  issues,
  right,
  children,
  id,
}: {
  title: string;
  issues?: GateIssue[];
  right?: React.ReactNode;
  children: React.ReactNode;
  id?: string;
}) {
  const blocked = (issues?.length ?? 0) > 0;
  return (
    <section
      id={id}
      className={`rounded-xl border bg-white p-4 text-sm shadow-sm ${blocked ? "border-red-300 ring-1 ring-red-200" : ""}`}
    >
      <div className="mb-2 flex items-center justify-between gap-2">
        <h2 className="font-semibold text-slate-900">{title}</h2>
        {right}
      </div>
      {blocked && <IssueList issues={issues!} />}
      {children}
    </section>
  );
}

/** Gate issues shown next to the thing they are about; warnings (they do not block) in amber. */
export function IssueList({ issues, warning = false }: { issues: GateIssue[]; warning?: boolean }) {
  if (issues.length === 0) return null;
  return (
    <ul className="mb-2 space-y-0.5">
      {issues.map((i, n) => (
        <li key={n} className={`flex gap-1.5 text-xs ${warning ? "text-amber-800" : "text-red-700"}`}>
          <span aria-hidden>{warning ? "⚠" : "⛔"}</span>
          <span>{i.message}</span>
        </li>
      ))}
    </ul>
  );
}

const CONFIDENCE: Record<string, string> = {
  high: "border-green-200 bg-green-50 text-green-800",
  medium: "border-amber-200 bg-amber-50 text-amber-800",
  low: "border-red-300 bg-red-100 text-red-800 font-semibold",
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
    <span className={`inline-block rounded-full border bg-slate-50 px-2 py-0.5 text-xs text-slate-600 ${className}`}>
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
  "rounded border border-slate-300 px-1.5 py-0.5 text-sm disabled:bg-slate-100 disabled:text-slate-500";
export const buttonCls =
  "rounded-md border border-slate-300 bg-white px-3 py-1 text-sm font-medium hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50";

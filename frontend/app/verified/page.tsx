"use client";

/**
 * The shelf: every drawing of the project that has a verification, newest change first.
 * Open one to view its data, edit it again, or look at earlier versions. A confirmed drawing's
 * row also has the next-step button "Go to part model" (Figma "Next step buttons", 2c).
 * Styled like the design's Project · drawings list (5:255).
 */

import Link from "next/link";
import { rowLock } from "@/components/shell/stepRules";
import { useEffect, useState } from "react";

import InProject from "@/components/projects/InProject";
import { STEPS } from "@/components/shell/steps";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import NextStep from "@/components/ui/NextStep";
import { ApiError, listVerifications, type VerifiedDrawing } from "@/lib/api";

const VERIFY = STEPS.find((s) => s.key === "verify")!;

type Filter = "verified" | "editing" | "in_review" | "all";

const FILTERS: { key: Filter; label: string; match: (d: VerifiedDrawing) => boolean }[] = [
  { key: "verified", label: "Verified", match: (d) => d.confirmed_version != null },
  { key: "editing", label: "Being edited", match: (d) => d.editing },
  { key: "in_review", label: "Not yet verified", match: (d) => d.confirmed_version == null },
  { key: "all", label: "All", match: () => true },
];

function state(d: VerifiedDrawing): { text: string; cls: string } {
  if (d.status === "confirmed") return { text: `verified · v${d.confirmed_version}`, cls: "border-ink text-ink" };
  if (d.editing) return { text: `editing (v${d.confirmed_version} valid)`, cls: "border-caution/60 text-caution" };
  if (d.status === "blocked_missing_fields") return { text: "in review · problems to fix", cls: "border-error/60 text-error" };
  return { text: "in review", cls: "border-accent-light text-accent-light" };
}

export default function VerifiedPage() {
  return <InProject title="Verified drawings">{(project) => <List projectId={project.project_id} />}</InProject>;
}

function List({ projectId }: { projectId: string }) {
  const [rows, setRows] = useState<VerifiedDrawing[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("verified");
  const [query, setQuery] = useState("");

  useEffect(() => {
    listVerifications(projectId)
      .then(setRows)
      .catch((e: ApiError) => setError(`${e.message} (${e.code})`));
  }, [projectId]);

  const match = FILTERS.find((f) => f.key === filter)!.match;
  const shown = (rows ?? []).filter(
    (d) => match(d) && d.file_name.toLowerCase().includes(query.trim().toLowerCase()),
  );

  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1.5">
            <h1 className={ui.title}>Verified drawings</h1>
            <p className={ui.subtitle}>Open a drawing to view it, edit its verified data, or see earlier versions.</p>
          </div>
          <Link href={`/upload?project=${projectId}`} className={ui.primary}>
            + Upload a drawing
          </Link>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {FILTERS.map((f) => (
            <button
              key={f.key}
              onClick={() => setFilter(f.key)}
              aria-pressed={filter === f.key}
              className={`${ui.chip} ${filter === f.key ? ui.chipOn : ui.chipOff}`}
            >
              {f.label} ({(rows ?? []).filter(f.match).length})
            </button>
          ))}
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by file name"
            aria-label="Search by file name"
            className={`${ui.input} ml-auto w-64 py-1.5`}
          />
        </div>

        {error && <Callout tone="error">{error}</Callout>}
        {!rows && !error && <p className="text-sm text-muted">Loading…</p>}

        {rows && (
          <div className={`${ui.card} overflow-x-auto`}>
            {shown.length === 0 ? (
              rows.length === 0 ? (
                <div className="space-y-3 px-5 py-4 text-sm text-muted">
                  <p>No drawings yet.</p>
                  <Link href={`/upload?project=${projectId}`} className={ui.primary}>
                    Upload a drawing
                  </Link>
                </div>
              ) : (
                <p className="px-5 py-4 text-sm text-muted">Nothing here yet.</p>
              )
            ) : (
              <table className="w-full text-left text-sm text-ink">
                <thead className="border-b border-line">
                  <tr>
                    <th className={ui.listTh}>Drawing</th>
                    <th className={ui.listTh}>State</th>
                    <th className={ui.listTh}>Last verified</th>
                    <th className={ui.listTh}>Last change</th>
                    <th className={ui.listTh}>
                      <span className="sr-only">Open</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((d) => {
                    const s = state(d);
                    return (
                      <tr key={d.verification_id} className={ui.row}>
                        <td className={ui.listTd}>
                          <span className="font-semibold">{d.file_name}</span>
                          <span className="ml-2 text-xs uppercase text-muted">{d.file_type}</span>
                        </td>
                        <td className={ui.listTd}>
                          <span className={`${ui.pill} ${s.cls}`}>{s.text}</span>
                        </td>
                        <td className={`${ui.listTd} text-muted`}>
                          {d.verified_at ? new Date(d.verified_at).toLocaleString("en-IN") : "—"}
                        </td>
                        <td className={`${ui.listTd} text-muted`}>{new Date(d.updated_at).toLocaleString("en-IN")}</td>
                        <td className={`${ui.listTd} text-right`}>
                          {rowLock("part-model", d.drawing_id, d).open ? (
                            <div className="flex items-center justify-end gap-5">
                              <Link href={VERIFY.forDrawing(d.drawing_id)} className={ui.quiet}>
                                Open<span className="sr-only">: {d.file_name}</span>
                              </Link>
                              <NextStep step="part-model" drawingId={d.drawing_id} variant="row" context={d.file_name} />
                            </div>
                          ) : (
                            <Link href={VERIFY.forDrawing(d.drawing_id)} className={ui.nextStep}>
                              {d.editing ? "Continue editing" : "Review"} →
                            </Link>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        )}
      </main>
    </div>
  );
}

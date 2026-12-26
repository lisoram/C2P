"use client";

/**
 * Report history (Figma "Report history", 5:757): every plan version of one drawing, newest
 * first. Open shows the version on the process plan page; Download gives the process sheet
 * PDF of an approved version. Built only from the existing plan-version calls: the design's
 * named reports ("Report 3 · Fewer setups") need backend support, so rows are named by
 * version (see docs/design/figma-design-notes.md).
 */

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import SheetLink from "@/components/SheetLink";
import { describeError } from "@/components/part-model/ui";
import { when } from "@/components/process-plan/parts";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { OkIcon } from "@/components/ui/icons";
import {
  ApiError,
  getPlanVersion,
  listPlanVersions,
  sheetUrl,
  type ProcessPlan,
  type VersionSummary,
} from "@/lib/api/processPlan";

const STATUS: Record<VersionSummary["status"], { cls: string; text: string }> = {
  approved: { cls: "border-ink text-ink", text: "Approved" },
  draft: { cls: "border-line text-muted", text: "Draft" },
  discarded: { cls: "border-line text-muted line-through", text: "Discarded" },
};

/** "planned … by …" and the approval or discard, from the summary and the full version. */
function facts(v: VersionSummary, full: ProcessPlan | null | undefined): string[] {
  const out = [`Planned ${when(v.created_at)}${full?.created_by ? ` by ${full.created_by}` : ""}`];
  if (v.status === "approved") out.push(`approved ${when(v.approved_at)}${v.approved_by ? ` by ${v.approved_by}` : ""}`);
  if (v.status === "discarded")
    out.push(`discarded ${when(v.discarded_at)}${full?.discarded_by ? ` by ${full.discarded_by}` : ""}`);
  return out;
}

export default function ReportPage() {
  const { id } = useParams<{ id: string }>();
  const [versions, setVersions] = useState<VersionSummary[] | null>(null);
  const [full, setFull] = useState<Record<number, ProcessPlan | null>>({});
  const [none, setNone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [approved, setApproved] = useState<string | null>(null);

  // arriving from "Approve plan" on the process plan page (?approved=N)
  useEffect(() => {
    setApproved(new URLSearchParams(window.location.search).get("approved"));
  }, []);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const list = [...(await listPlanVersions(id))].sort((a, b) => b.version - a.version);
        if (!live) return;
        setVersions(list);
        // who planned (and discarded) a version is only in the full version
        const plans = await Promise.all(list.map((v) => getPlanVersion(id, v.version).catch(() => null)));
        if (live) setFull(Object.fromEntries(list.map((v, i) => [v.version, plans[i]])));
      } catch (e) {
        if (!live) return;
        if (e instanceof ApiError && e.code === "PROCESS_PLAN_NOT_FOUND") setNone(true);
        else setError(describeError(e));
      }
    })();
    return () => {
      live = false;
    };
  }, [id]);

  const planPage = `/drawings/${id}/process-plan`;

  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1 space-y-1.5">
            <h1 className={ui.title}>Reports</h1>
            <p className={ui.subtitle}>Every plan generated for this drawing. Only approved plans can be downloaded.</p>
          </div>
          {versions && versions.length > 0 && (
            <>
              <Link href={planPage} className={ui.secondary}>
                Go to process plan
              </Link>
              <Link href={`/shop?drawing=${id}`} className={ui.secondary}>
                Plan again
              </Link>
            </>
          )}
        </div>

        {approved && (
          <Callout tone="ok" label="">
            v{approved} approved. The process sheet can be downloaded.
          </Callout>
        )}
        {error && <Callout tone="error">{error}</Callout>}
        {!versions && !none && !error && <p className="text-sm text-muted">Loading…</p>}

        {none && (
          <section className={`${ui.card} space-y-4 p-5 text-sm`}>
            <p className="text-ink">
              No plan yet for this drawing, so there is no report.{" "}
              <span className="text-muted">Make a plan on the process plan page; approved plans appear here to download.</span>
            </p>
            <Link href={planPage} className={ui.primary}>
              Go to process plan
            </Link>
          </section>
        )}

        {versions && versions.length > 0 && (
          <ul className={`${ui.card} overflow-hidden`} aria-label="Plan versions">
            {versions.map((v) => {
              const s = STATUS[v.status] ?? { cls: "border-line text-muted", text: v.status };
              const canDownload = v.status === "approved";
              const why = v.status === "draft" ? "Needs approval to download." : "Discarded: it can't be approved or downloaded.";
              return (
                <li key={v.version} className="flex flex-wrap items-center gap-4 border-b border-line px-5 py-4 last:border-b-0">
                  <div className="min-w-0 flex-1 space-y-1">
                    <p className="text-[15px] font-semibold text-ink">
                      Version {v.version}
                      {v.based_on_version ? <span className="font-normal text-muted"> · edited from v{v.based_on_version}</span> : null}
                    </p>
                    <p className="text-[13px] text-muted">
                      {facts(v, full[v.version]).join(", ")}. From part model v{v.part_model_version}.
                    </p>
                    {!canDownload && (
                      <p id={`why-${v.version}`} className="text-[13px] text-muted">
                        {why}
                      </p>
                    )}
                  </div>
                  <span className={`${ui.pill} inline-flex items-center gap-1 ${s.cls}`}>
                    {canDownload && <OkIcon />}
                    {s.text}
                  </span>
                  <Link href={`${planPage}?version=${v.version}`} className={ui.secondary} aria-label={`Open version ${v.version}`}>
                    Open
                  </Link>
                  {canDownload ? (
                    <SheetLink href={sheetUrl(id, v.version)} className={ui.primary} aria-label={`Download version ${v.version} (PDF)`}>
                      Download
                    </SheetLink>
                  ) : (
                    <button type="button" disabled className={ui.primary} aria-describedby={`why-${v.version}`}>
                      Download
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </main>
    </div>
  );
}

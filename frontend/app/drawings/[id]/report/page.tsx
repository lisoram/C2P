"use client";

/**
 * Report history (Figma "Report history", 5:757): every plan version of one drawing, newest
 * first. Open shows the version on the process plan page; Download gives the process sheet
 * PDF of an approved version. A row reads "Version N", followed by the name the user gave it
 * on the process plan page (the design's "Report 3 · Fewer setups"). Once a version is approved,
 * the work is finished: the title row's last button leads back to the project (secondary).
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
import { StepLink } from "@/components/shell/StepLock";
import NextStep from "@/components/ui/NextStep";
import { getDrawing } from "@/lib/api";
import { getProject, type Project } from "@/lib/api/projects";
import {
  ApiError,
  listPlanVersions,
  sheetUrl,
  versionLabel,
  type VersionSummary,
} from "@/lib/api/processPlan";

const STATUS: Record<VersionSummary["status"], { cls: string; text: string }> = {
  approved: { cls: "border-ink text-ink", text: "Approved" },
  draft: { cls: "border-line text-muted", text: "Draft" },
  discarded: { cls: "border-line text-muted line-through", text: "Discarded" },
};

/** "planned … by …" and the approval or discard. */
function facts(v: VersionSummary): string[] {
  const out = [`Planned ${when(v.created_at)}${v.created_by ? ` by ${v.created_by}` : ""}`];
  if (v.status === "approved") out.push(`approved ${when(v.approved_at)}${v.approved_by ? ` by ${v.approved_by}` : ""}`);
  if (v.status === "discarded")
    out.push(`discarded ${when(v.discarded_at)}${v.discarded_by ? ` by ${v.discarded_by}` : ""}`);
  return out;
}

export default function ReportPage() {
  const { id } = useParams<{ id: string }>();
  const [versions, setVersions] = useState<VersionSummary[] | null>(null);
  const [none, setNone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [approved, setApproved] = useState<string | null>(null);
  const [project, setProject] = useState<Project | null>(null);

  // a link with ?approved=N shows that version's approval (Approve plan no longer comes here)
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

  // the drawing's project, for "Back to <project>"; none found: no button
  useEffect(() => {
    let live = true;
    getDrawing(id)
      .then((d) => (d.project_id ? getProject(d.project_id) : null))
      .then((p) => live && p && setProject(p))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [id]);

  const planPage = `/drawings/${id}/process-plan`;
  const finished = !!versions?.some((v) => v.status === "approved");

  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-4">
          <div className="min-w-0 flex-1 basis-80 space-y-1.5">
            <h1 className={ui.title}>Reports</h1>
            <p className={ui.subtitle}>Every plan generated for this drawing. Only approved plans can be downloaded.</p>
          </div>
          {versions && versions.length > 0 && (
            <div className="ml-auto flex max-w-full flex-wrap items-center justify-end gap-3">
              <StepLink step="process-plan" drawingId={id} href={planPage} className={ui.secondary}>
                Go to process plan
              </StepLink>
              <StepLink step="shop" drawingId={id} href={`/shop?drawing=${id}`} className={ui.secondary}>
                Plan again
              </StepLink>
              {finished && project && (
                <NextStep href={`/projects/${project.project_id}`} label={`Back to ${project.name}`} variant="secondary" />
              )}
            </div>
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
            <StepLink step="process-plan" drawingId={id} href={planPage} className={ui.primary}>
              Go to process plan
            </StepLink>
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
                    <p className="break-words text-[15px] font-semibold text-ink">
                      {versionLabel(v)}
                      {v.based_on_version ? <span className="font-normal text-muted"> · edited from v{v.based_on_version}</span> : null}
                    </p>
                    <p className="text-[13px] text-muted">
                      {facts(v).join(", ")}. From part model v{v.part_model_version}.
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

"use client";

/**
 * Module 4 (interim UI): every drawing of the project with a confirmed part model, and the state of its
 * process plan. Open one to create, edit, approve or download it. Built from the existing
 * list calls, like the part-models page.
 * No Figma screen; styled like the design's Project · drawings list (5:255).
 */

import Link from "next/link";
import { RowOpen } from "@/components/shell/StepLock";
import { rowLock } from "@/components/shell/stepRules";
import { useEffect, useState } from "react";

import InProject from "@/components/projects/InProject";
import StatusBadge from "@/components/StatusBadge";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { listVerifications, type VerifiedDrawing } from "@/lib/api";
import { getPartModel, type PartModel } from "@/lib/api/partModel";
import { ApiError, listPlanVersions, type VersionSummary } from "@/lib/api/processPlan";

type Row = { drawing: VerifiedDrawing; model: PartModel | null; plans: VersionSummary[] | "error" | null };

export default function ProcessPlansPage() {
  return <InProject title="Process plans">{(project) => <List projectId={project.project_id} />}</InProject>;
}

function List({ projectId }: { projectId: string }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const verified = (await listVerifications(projectId)).filter((d) => d.confirmed_version != null);
        const models = await Promise.all(verified.map((d) => getPartModel(d.drawing_id).catch(() => null)));
        const withModel = verified
          .map((drawing, i) => ({ drawing, model: models[i] }))
          .filter((r) => r.model !== null); // a plan needs a confirmed version; the plan page says so
        setRows(withModel.map((r) => ({ ...r, plans: null })));
        const plans = await Promise.all(
          withModel.map((r) =>
            listPlanVersions(r.drawing.drawing_id).catch((e: ApiError) =>
              e.code === "PROCESS_PLAN_NOT_FOUND" ? [] : ("error" as const),
            ),
          ),
        );
        setRows(withModel.map((r, i) => ({ ...r, plans: plans[i] })));
      } catch (e) {
        const err = e as ApiError;
        setError(`${err.message} (${err.code})`);
      }
    })();
  }, [projectId]);

  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="space-y-1.5">
          <h1 className={ui.title}>Process plans</h1>
          <p className={ui.subtitle}>
            Drawings with a part model. A plan is made from the latest confirmed part model; approve it to download the
            process sheet.
          </p>
        </div>
        {error && <Callout tone="error">{error}</Callout>}
        {rows === null && !error && <p className="text-sm text-muted">Loading…</p>}
        {rows?.length === 0 && (
          <div className={`${ui.card} space-y-3 px-5 py-4 text-sm text-muted`}>
            <p>
              No confirmed part models yet.{" "}
              <Link href={`/part-models?project=${projectId}`} className={ui.link}>
                Confirm one
              </Link>{" "}
              first.
            </p>
            <Link href={`/upload?project=${projectId}`} className={ui.primary}>
              Upload a drawing
            </Link>
          </div>
        )}
        {rows && rows.length > 0 && (
          <div className={`${ui.card} overflow-hidden`}>
            <table className="w-full text-left text-sm text-ink">
              <thead className="border-b border-line">
                <tr>
                  <th className={ui.listTh}>Drawing</th>
                  <th className={ui.listTh}>Process plan</th>
                  <th className={ui.listTh}>
                    <span className="sr-only">Open</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map(({ drawing: d, model, plans }) => {
                  const live = Array.isArray(plans) ? plans.filter((p) => p.status !== "discarded") : [];
                  const last = live[live.length - 1];
                  return (
                    <tr key={d.drawing_id} className={ui.row}>
                      <td className={ui.listTd}>
                        <div className="truncate font-semibold">{d.file_name}</div>
                        <div className="mt-1 flex items-center gap-1.5 text-xs text-muted">
                          latest part model v{model?.version} <StatusBadge status={model?.status ?? ""} dark />
                        </div>
                      </td>
                      <td className={ui.listTd}>
                        {plans === null ? (
                          <span className="text-xs text-muted">…</span>
                        ) : plans === "error" ? (
                          <span className="text-xs text-error">could not load</span>
                        ) : last ? (
                          <span
                            className={`${ui.pill} ${
                              last.status === "approved" ? "border-ok/40 text-ok" : "border-caution/60 text-caution"
                            }`}
                          >
                            plan v{last.version} {last.status}
                            {last.approved_by ? ` by ${last.approved_by}` : ""}
                          </span>
                        ) : (
                          <span className="text-xs text-muted">no plan yet</span>
                        )}
                      </td>
                      <td className={`${ui.listTd} text-right`}>
                        <RowOpen
                          lock={rowLock("process-plan", d.drawing_id, d, model, plans !== "error" && !!plans?.some((p) => p.status === "approved"))}
                          href={`/drawings/${d.drawing_id}/process-plan`}
                          className={ui.nextStep}
                        >
                          Open →
                        </RowOpen>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </div>
  );
}

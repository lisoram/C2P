"use client";

/**
 * Module 2.5 (interim UI): every drawing of the project with a confirmed verification, and the state of its
 * part model. Open one to generate, review and confirm it.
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
import { ApiError, getPartModel, type PartModel } from "@/lib/api/partModel";

type Row = { drawing: VerifiedDrawing; model: PartModel | null | "error" };

export default function PartModelsPage() {
  return <InProject title="Part models">{(project) => <List projectId={project.project_id} />}</InProject>;
}

function List({ projectId }: { projectId: string }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const verified = (await listVerifications(projectId)).filter((d) => d.confirmed_version != null);
        setRows(verified.map((drawing) => ({ drawing, model: null })));
        const models = await Promise.all(
          verified.map((d) =>
            getPartModel(d.drawing_id).catch((e: ApiError) => (e.code === "PART_MODEL_NOT_FOUND" ? null : ("error" as const))),
          ),
        );
        setRows(verified.map((drawing, i) => ({ drawing, model: models[i] })));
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
          <h1 className={ui.title}>Part models</h1>
          <p className={ui.subtitle}>
            Drawings with confirmed verified data. Generate a part model (features + stock), review it, and confirm it for
            process planning.
          </p>
        </div>
        {error && <Callout tone="error">{error}</Callout>}
        {rows === null && !error && <p className="text-sm text-muted">Loading…</p>}
        {rows?.length === 0 && (
          <div className={`${ui.card} space-y-3 px-5 py-4 text-sm text-muted`}>
            <p>
              No verified drawings yet.{" "}
              <Link href={`/upload?project=${projectId}`} className={ui.link}>
                Upload one
              </Link>{" "}
              and confirm its verification first.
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
                  <th className={ui.listTh}>Part model</th>
                  <th className={ui.listTh}>
                    <span className="sr-only">Open</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map(({ drawing: d, model }) => (
                  <tr key={d.drawing_id} className={ui.row}>
                    <td className={ui.listTd}>
                      <div className="truncate font-semibold">{d.file_name}</div>
                      <div className="text-xs text-muted">
                        verified version {d.confirmed_version}
                        {d.editing ? " · being edited" : ""}
                      </div>
                    </td>
                    <td className={ui.listTd}>
                      {model === "error" ? (
                        <span className="text-xs text-error">could not load</span>
                      ) : model ? (
                        <span className="inline-flex items-center gap-2">
                          <StatusBadge status={model.status} dark />
                          <span className="text-xs text-muted">v{model.version}</span>
                        </span>
                      ) : (
                        <span className="text-xs text-muted">not generated</span>
                      )}
                    </td>
                    <td className={`${ui.listTd} text-right`}>
                      <RowOpen
                        lock={rowLock("part-model", d.drawing_id, d, model)}
                        href={`/drawings/${d.drawing_id}/part-model`}
                        className={ui.nextStep}
                      >
                        Open →
                      </RowOpen>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </div>
  );
}

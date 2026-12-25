"use client";

/**
 * Module 4 (interim UI): every drawing with a confirmed part model, and the state of its
 * process plan. Open one to create, edit, approve or download it. Built from the existing
 * list calls, like the part-models page.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

import StatusBadge from "@/components/StatusBadge";
import { listVerifications, type VerifiedDrawing } from "@/lib/api";
import { getPartModel, type PartModel } from "@/lib/api/partModel";
import { ApiError, listPlanVersions, type VersionSummary } from "@/lib/api/processPlan";

type Row = { drawing: VerifiedDrawing; model: PartModel | null; plans: VersionSummary[] | "error" | null };

export default function ProcessPlansPage() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const verified = (await listVerifications()).filter((d) => d.confirmed_version != null);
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
  }, []);

  return (
    <main className="mx-auto max-w-4xl space-y-4 p-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Process plans</h1>
        <p className="text-sm text-slate-500">
          Drawings with a part model. A plan is made from the latest confirmed part model; approve it to download the process
          sheet.
        </p>
      </div>
      {error && <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}
      {rows === null && !error && <p className="text-slate-500">Loading…</p>}
      {rows?.length === 0 && (
        <p className="text-slate-500">
          No confirmed part models yet. <Link href="/part-models" className="text-blue-700 underline">Confirm one</Link> first.
          <br />
          <Link href="/upload" className="mt-3 inline-block rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700">
            Upload a drawing
          </Link>
        </p>
      )}
      {rows && rows.length > 0 && (
        <ul className="divide-y rounded-xl border bg-white shadow-sm">
          {rows.map(({ drawing: d, model, plans }) => {
            const live = Array.isArray(plans) ? plans.filter((p) => p.status !== "discarded") : [];
            const last = live[live.length - 1];
            return (
              <li key={d.drawing_id} className="flex items-center justify-between gap-3 p-3 text-sm">
                <div className="min-w-0">
                  <div className="truncate font-medium text-slate-900">{d.file_name}</div>
                  <div className="flex items-center gap-1 text-xs text-slate-500">
                    latest part model v{model?.version} <StatusBadge status={model?.status ?? ""} />
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  {plans === null ? (
                    <span className="text-xs text-slate-400">…</span>
                  ) : plans === "error" ? (
                    <span className="text-xs text-red-700">could not load</span>
                  ) : last ? (
                    <span
                      className={`rounded-full border px-2 py-0.5 text-xs font-medium ${
                        last.status === "approved"
                          ? "border-green-300 bg-green-50 text-green-800"
                          : "border-amber-300 bg-amber-50 text-amber-800"
                      }`}
                    >
                      plan v{last.version} {last.status}
                      {last.approved_by ? ` by ${last.approved_by}` : ""}
                    </span>
                  ) : (
                    <span className="text-xs text-slate-400">no plan yet</span>
                  )}
                  <Link
                    href={`/drawings/${d.drawing_id}/process-plan`}
                    className="rounded-md border border-slate-300 bg-white px-3 py-1 text-sm font-medium hover:bg-slate-50"
                  >
                    Open →
                  </Link>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </main>
  );
}

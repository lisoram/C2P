"use client";

/**
 * Module 2.5 (interim UI): every drawing with a confirmed verification, and the state of its
 * part model. Open one to generate, review and confirm it.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

import StatusBadge from "@/components/StatusBadge";
import { listVerifications, type VerifiedDrawing } from "@/lib/api";
import { ApiError, getPartModel, type PartModel } from "@/lib/api/partModel";

type Row = { drawing: VerifiedDrawing; model: PartModel | null | "error" };

export default function PartModelsPage() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const verified = (await listVerifications()).filter((d) => d.confirmed_version != null);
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
  }, []);

  return (
    <main className="mx-auto max-w-4xl space-y-4 p-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Part models</h1>
        <p className="text-sm text-slate-500">
          Drawings with confirmed verified data. Generate a part model (features + stock), review it, and confirm it for
          process planning.
        </p>
      </div>
      {error && <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}
      {rows === null && !error && <p className="text-slate-500">Loading…</p>}
      {rows?.length === 0 && (
        <p className="text-slate-500">
          No verified drawings yet. <Link href="/upload" className="text-blue-700 underline">Upload one</Link> and confirm its
          verification first.
          <br />
          <Link href="/upload" className="mt-3 inline-block rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700">
            Upload a drawing
          </Link>
        </p>
      )}
      {rows && rows.length > 0 && (
        <ul className="divide-y rounded-xl border bg-white shadow-sm">
          {rows.map(({ drawing: d, model }) => (
            <li key={d.drawing_id} className="flex items-center justify-between gap-3 p-3 text-sm">
              <div className="min-w-0">
                <div className="truncate font-medium text-slate-900">{d.file_name}</div>
                <div className="text-xs text-slate-500">verified version {d.confirmed_version}{d.editing ? " · being edited" : ""}</div>
              </div>
              <div className="flex items-center gap-3">
                {model === "error" ? (
                  <span className="text-xs text-red-700">could not load</span>
                ) : model ? (
                  <>
                    <StatusBadge status={model.status} />
                    <span className="text-xs text-slate-500">v{model.version}</span>
                  </>
                ) : (
                  <span className="text-xs text-slate-400">not generated</span>
                )}
                <Link
                  href={`/drawings/${d.drawing_id}/part-model`}
                  className="rounded-md border border-slate-300 bg-white px-3 py-1 text-sm font-medium hover:bg-slate-50"
                >
                  Open →
                </Link>
              </div>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}

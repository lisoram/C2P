"use client";

/**
 * The shelf: every drawing that has a verification, newest change first.
 * Open one to view its data, edit it again, or look at earlier versions.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

import { ApiError, listVerifications, type VerifiedDrawing } from "@/lib/api";

type Filter = "verified" | "editing" | "in_review" | "all";

const FILTERS: { key: Filter; label: string; match: (d: VerifiedDrawing) => boolean }[] = [
  { key: "verified", label: "Verified", match: (d) => d.confirmed_version != null },
  { key: "editing", label: "Being edited", match: (d) => d.editing },
  { key: "in_review", label: "Not yet verified", match: (d) => d.confirmed_version == null },
  { key: "all", label: "All", match: () => true },
];

function state(d: VerifiedDrawing): { text: string; cls: string } {
  if (d.status === "confirmed") return { text: `verified · v${d.confirmed_version}`, cls: "bg-green-50 text-green-800 border-green-200" };
  if (d.editing) return { text: `editing (v${d.confirmed_version} valid)`, cls: "bg-amber-50 text-amber-800 border-amber-200" };
  if (d.status === "blocked_missing_fields") return { text: "in review · problems to fix", cls: "bg-red-50 text-red-700 border-red-200" };
  return { text: "in review", cls: "bg-slate-50 text-slate-700 border-slate-200" };
}

export default function VerifiedPage() {
  const [rows, setRows] = useState<VerifiedDrawing[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("verified");
  const [query, setQuery] = useState("");

  useEffect(() => {
    listVerifications()
      .then(setRows)
      .catch((e: ApiError) => setError(`${e.message} (${e.code})`));
  }, []);

  const match = FILTERS.find((f) => f.key === filter)!.match;
  const shown = (rows ?? []).filter(
    (d) => match(d) && d.file_name.toLowerCase().includes(query.trim().toLowerCase()),
  );

  return (
    <main className="mx-auto max-w-4xl space-y-4 p-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Verified drawings</h1>
          <p className="text-sm text-slate-500">
            Open a drawing to view it, edit its verified data, or see earlier versions.
          </p>
        </div>
        <Link href="/upload" className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700">
          + Upload a drawing
        </Link>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            onClick={() => setFilter(f.key)}
            className={`rounded-full border px-3 py-1 text-xs ${
              filter === f.key ? "border-slate-900 bg-slate-900 text-white" : "bg-white hover:bg-slate-50"
            }`}
          >
            {f.label} ({(rows ?? []).filter(f.match).length})
          </button>
        ))}
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search by file name"
          className="ml-auto rounded-md border px-3 py-1 text-sm"
        />
      </div>

      {error && <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}
      {!rows && !error && <p className="text-slate-500">Loading…</p>}

      {rows && (
        <div className="overflow-hidden rounded-xl border bg-white shadow-sm">
          {shown.length === 0 ? (
            rows.length === 0 ? (
              <div className="p-4 text-sm text-slate-500">
                <p>No drawings yet.</p>
                <Link href="/upload" className="mt-3 inline-block rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-700">
                  Upload a drawing
                </Link>
              </div>
            ) : (
              <p className="p-4 text-sm text-slate-400">Nothing here yet.</p>
            )
          ) : (
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-2">Drawing</th>
                  <th className="px-4 py-2">State</th>
                  <th className="px-4 py-2">Last verified</th>
                  <th className="px-4 py-2">Last change</th>
                  <th className="px-4 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y">
                {shown.map((d) => {
                  const s = state(d);
                  return (
                    <tr key={d.verification_id} className="hover:bg-slate-50">
                      <td className="px-4 py-2">
                        <span className="font-medium">{d.file_name}</span>
                        <span className="ml-2 text-xs uppercase text-slate-400">{d.file_type}</span>
                      </td>
                      <td className="px-4 py-2">
                        <span className={`rounded-full border px-2 py-0.5 text-xs ${s.cls}`}>{s.text}</span>
                      </td>
                      <td className="px-4 py-2 text-xs text-slate-500">
                        {d.verified_at ? new Date(d.verified_at).toLocaleString("en-IN") : "—"}
                      </td>
                      <td className="px-4 py-2 text-xs text-slate-500">{new Date(d.updated_at).toLocaleString("en-IN")}</td>
                      <td className="px-4 py-2 text-right">
                        <Link href={`/drawings/${d.drawing_id}`} className="text-blue-700 hover:underline">
                          {d.status === "confirmed" ? "Open" : d.editing ? "Continue editing" : "Review"} →
                        </Link>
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
  );
}

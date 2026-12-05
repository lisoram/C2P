"use client";

/**
 * Upload a drawing, wait for extraction, then go to its verification page.
 * Extraction runs in the background on the server; this page polls the status.
 */

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import StatusBadge from "@/components/StatusBadge";
import {
  ApiError,
  getDrawing,
  getUploadConfig,
  uploadDrawing,
  type Drawing,
  type UploadConfig,
} from "@/lib/api";
import { forgetDrawing, loadRecent, rememberDrawing, type RecentDrawing } from "@/lib/recent";

const POLL_MS = 2500;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default function UploadPage() {
  const router = useRouter();
  const [config, setConfig] = useState<UploadConfig | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [drawing, setDrawing] = useState<Drawing | null>(null);
  const [recent, setRecent] = useState<RecentDrawing[]>([]);
  const [openId, setOpenId] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    setRecent(loadRecent());
    getUploadConfig()
      .then(setConfig)
      .catch((e: ApiError) => setError(e.message));
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, []);

  function poll(id: string) {
    timer.current = setTimeout(async () => {
      try {
        const d = await getDrawing(id);
        setDrawing(d);
        if (d.status === "uploaded") poll(id);
      } catch (e) {
        setError((e as ApiError).message);
      }
    }, POLL_MS);
  }

  function pick(f: File | null) {
    setError(null);
    setDrawing(null);
    if (f && config) {
      const ext = "." + (f.name.split(".").pop() ?? "").toLowerCase();
      if (!config.accepted_extensions.includes(ext)) {
        setError(`${ext} files are not accepted. Accepted: ${config.accepted_extensions.join(", ")}`);
        f = null;
      } else if (f.size > config.max_upload_mb * 1024 * 1024) {
        setError(`The file is larger than ${config.max_upload_mb} MB.`);
        f = null;
      }
    }
    setFile(f);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const d = await uploadDrawing(file);
      setDrawing(d);
      setRecent(rememberDrawing({
        drawing_id: d.drawing_id,
        file_name: d.file_name,
        uploaded_at: d.created_at,
      }));
      poll(d.drawing_id);
    } catch (err) {
      const apiErr = err as ApiError;
      setError(`${apiErr.message} (${apiErr.code})`);
    } finally {
      setBusy(false);
    }
  }

  function openById(e: React.FormEvent) {
    e.preventDefault();
    const id = openId.trim();
    if (!UUID.test(id)) {
      setError("That is not a drawing ID (expected a UUID).");
      return;
    }
    router.push(`/drawings/${id}`);
  }

  return (
    <main className="mx-auto max-w-2xl space-y-6 p-6">
      <h1 className="text-2xl font-bold text-slate-900">Upload a drawing</h1>

      <form onSubmit={submit} className="space-y-4 rounded-xl border bg-white p-5 shadow-sm">
        <input
          type="file"
          accept={config?.accepted_extensions.join(",")}
          onChange={(e) => pick(e.target.files?.[0] ?? null)}
          className="block w-full text-sm file:mr-4 file:rounded-md file:border-0 file:bg-slate-900 file:px-4 file:py-2 file:text-white hover:file:bg-slate-700"
        />
        {config && (
          <p className="text-xs text-slate-500">
            Accepted: {config.accepted_extensions.join(", ")} · up to {config.max_upload_mb} MB
          </p>
        )}
        <button
          type="submit"
          disabled={!file || busy || drawing?.status === "uploaded"}
          className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-500 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy ? "Uploading…" : "Upload and extract"}
        </button>
      </form>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>
      )}

      {drawing && (
        <div className="space-y-2 rounded-xl border bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="font-medium">{drawing.file_name}</span>
            <StatusBadge status={drawing.status} />
          </div>
          {drawing.status === "uploaded" && (
            <p className="text-sm text-slate-500">
              Gemini is reading the drawing. This usually takes under a minute, sometimes a few.
            </p>
          )}
          {drawing.status === "failed" && (
            <p className="text-sm text-red-700">
              {drawing.error_code}: {drawing.error_detail}
            </p>
          )}
          {(drawing.status === "extracted" || drawing.status === "verified") && (
            <Link
              href={`/drawings/${drawing.drawing_id}`}
              className="inline-block rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700"
            >
              Verify the extraction →
            </Link>
          )}
        </div>
      )}

      <section className="space-y-3 rounded-xl border bg-white p-5 shadow-sm">
        <h2 className="font-semibold text-slate-900">Open a drawing</h2>
        <form onSubmit={openById} className="flex gap-2">
          <input
            value={openId}
            onChange={(e) => setOpenId(e.target.value)}
            placeholder="Drawing ID"
            className="flex-1 rounded-md border px-3 py-1.5 font-mono text-sm"
          />
          <button className="rounded-md border px-3 py-1.5 text-sm hover:bg-slate-50">Open</button>
        </form>
        {recent.length > 0 && (
          <ul className="divide-y text-sm">
            {recent.map((d) => (
              <li key={d.drawing_id} className="flex items-center justify-between py-2">
                <Link href={`/drawings/${d.drawing_id}`} className="text-blue-700 hover:underline">
                  {d.file_name}
                </Link>
                <span className="flex items-center gap-3 text-xs text-slate-400">
                  {new Date(d.uploaded_at).toLocaleString("en-IN")}
                  <button
                    onClick={() => setRecent(forgetDrawing(d.drawing_id))}
                    className="hover:text-red-600"
                    title="Remove from this list (does not delete the drawing)"
                  >
                    ✕
                  </button>
                </span>
              </li>
            ))}
          </ul>
        )}
        {recent.length === 0 && (
          <p className="text-xs text-slate-400">Drawings you upload from this browser are listed here.</p>
        )}
      </section>
    </main>
  );
}

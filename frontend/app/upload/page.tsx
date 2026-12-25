"use client";

/**
 * Upload a drawing, wait for extraction, then go to its verification page.
 * Extraction runs in the background on the server; this page polls the status.
 *
 * Dark Figma design ("Upload" frame): title row, a drop zone with "Choose a file", then
 * "Upload and read". Below it, kept from before in the same style: the upload's status and
 * "Open a drawing" (by ID, and the drawings uploaded from this browser).
 */

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import StatusBadge from "@/components/StatusBadge";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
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
  const [dragging, setDragging] = useState(false);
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

  const formats = config
    ? config.accepted_extensions.map((x) => x.replace(/^\./, "").toUpperCase())
    : [];
  const formatText = formats.length
    ? `${formats.slice(0, -1).join(", ")}${formats.length > 1 ? " or " : ""}${formats[formats.length - 1]}. Up to ${config?.max_upload_mb} MB.`
    : "";

  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="space-y-1.5">
          <h1 className={ui.title}>Upload a drawing</h1>
          <p className={ui.subtitle}>It is read automatically. You check the result before anything is planned.</p>
        </div>

        <form onSubmit={submit} className="space-y-5">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              pick(e.dataTransfer.files?.[0] ?? null);
            }}
            className={`flex flex-col items-center justify-center gap-3.5 rounded-2xl border border-dashed bg-surface px-6 py-12 text-center transition-colors duration-200 ease-out md:py-16 ${
              dragging ? "border-accent-light bg-rail-active" : "border-accent"
            }`}
          >
            <p className="font-display text-[22px] font-bold text-ink">Drop your drawing here</p>
            {formatText && <p className="text-sm text-muted">{formatText}</p>}
            <label className={`${ui.secondary} cursor-pointer focus-within:outline focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-accent-light`}>
              Choose a file
              <input
                type="file"
                accept={config?.accepted_extensions.join(",")}
                onChange={(e) => pick(e.target.files?.[0] ?? null)}
                className="sr-only"
              />
            </label>
            {file && (
              <p className="text-[13px] text-ink">
                Chosen: <span className="font-semibold">{file.name}</span>{" "}
                <span className="text-muted">({(file.size / (1024 * 1024)).toFixed(1)} MB)</span>
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" disabled={!file || busy || drawing?.status === "uploaded"} className={ui.primary}>
              {busy ? "Uploading…" : "Upload and read"}
            </button>
            <p className="text-[13px] text-muted">Reading usually takes under a minute.</p>
          </div>
        </form>

        {error && <Callout tone="error">{error}</Callout>}

        {drawing && (
          <div className={`${ui.card} space-y-2 p-5 animate-fade-in`}>
            <div className="flex items-center justify-between gap-3">
              <span className="font-semibold text-ink">{drawing.file_name}</span>
              <StatusBadge status={drawing.status} dark />
            </div>
            {drawing.status === "uploaded" && (
              <p className="text-sm text-muted">
                Gemini is reading the drawing. This usually takes under a minute, sometimes a few.
              </p>
            )}
            {drawing.status === "failed" && (
              <p className="text-sm text-error">
                {drawing.error_code}: {drawing.error_detail}
              </p>
            )}
            {(drawing.status === "extracted" || drawing.status === "verified") && (
              <Link href={`/drawings/${drawing.drawing_id}`} className={ui.primary}>
                Verify the extraction →
              </Link>
            )}
          </div>
        )}

        <section className={`${ui.card} overflow-hidden`}>
          <div className={ui.cardHead}>
            <h2 className={ui.cardTitle}>Open a drawing</h2>
          </div>
          <div className="space-y-3 p-4">
            <form onSubmit={openById} className="flex gap-2">
              <input
                value={openId}
                onChange={(e) => setOpenId(e.target.value)}
                placeholder="Drawing ID"
                aria-label="Drawing ID"
                className={`min-w-0 flex-1 font-mono ${ui.input}`}
              />
              <button className={ui.secondary}>Open</button>
            </form>
            {recent.length > 0 && (
              <ul className="divide-y divide-line text-sm">
                {recent.map((d) => (
                  <li key={d.drawing_id} className="flex items-center justify-between py-2">
                    <Link href={`/drawings/${d.drawing_id}`} className={ui.link}>
                      {d.file_name}
                    </Link>
                    <span className="flex items-center gap-3 text-xs text-muted">
                      {new Date(d.uploaded_at).toLocaleString("en-IN")}
                      <button
                        onClick={() => setRecent(forgetDrawing(d.drawing_id))}
                        className="transition-colors duration-200 ease-out hover:text-error"
                        title="Remove from this list (does not delete the drawing)"
                        aria-label={`Remove ${d.file_name} from this list`}
                      >
                        ✕
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {recent.length === 0 && (
              <p className="text-xs text-muted">Drawings you upload from this browser are listed here.</p>
            )}
          </div>
        </section>
      </main>
    </div>
  );
}

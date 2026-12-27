"use client";

/**
 * Upload a drawing into a project (?project=), wait for extraction, then go to its
 * verification page. With no project chosen there is nothing to upload into.
 * Extraction runs in the background on the server; this page polls the status.
 *
 * Dark Figma design ("Upload" frame): title row, a drop zone with "Choose a file", then
 * "Upload and read". Below it, kept from before in the same style: the upload's status.
 */

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import EmptyState from "@/components/projects/EmptyState";
import StatusBadge from "@/components/StatusBadge";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import NextStep from "@/components/ui/NextStep";
import {
  ApiError,
  getDrawing,
  getUploadConfig,
  uploadDrawing,
  type Drawing,
  type UploadConfig,
} from "@/lib/api";
import { getProject, type Project } from "@/lib/api/projects";

const POLL_MS = 2500;

export default function UploadPage() {
  return (
    <Suspense>
      <ForProject />
    </Suspense>
  );
}

/** A fresh form for each project: nothing chosen for one is carried to another. */
function ForProject() {
  const projectId = useSearchParams().get("project");
  return <Upload key={projectId ?? ""} projectId={projectId} />;
}

function Upload({ projectId }: { projectId: string | null }) {
  const [project, setProject] = useState<Project | null>(null);
  const [missing, setMissing] = useState(false);
  const [config, setConfig] = useState<UploadConfig | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [drawing, setDrawing] = useState<Drawing | null>(null);
  const [dragging, setDragging] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (projectId)
      getProject(projectId)
        .then(setProject)
        .catch((e: ApiError) => {
          if (e.code === "PROJECT_NOT_FOUND" || e.code === "VALIDATION_ERROR") setMissing(true);
          else setError(e.message);
        });
  }, [projectId]);

  useEffect(() => {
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
    if (!file || !projectId) return;
    setBusy(true);
    setError(null);
    try {
      const d = await uploadDrawing(file, projectId);
      setDrawing(d);
      poll(d.drawing_id);
    } catch (err) {
      const apiErr = err as ApiError;
      setError(`${apiErr.message} (${apiErr.code})`);
    } finally {
      setBusy(false);
    }
  }

  const formats = config
    ? config.accepted_extensions.map((x) => x.replace(/^\./, "").toUpperCase())
    : [];
  const formatText = formats.length
    ? `${formats.slice(0, -1).join(", ")}${formats.length > 1 ? " or " : ""}${formats[formats.length - 1]}. Up to ${config?.max_upload_mb} MB.`
    : "";

  if (!projectId || missing)
    return (
      <div className={ui.page}>
        <main className={ui.content}>
          <div className="space-y-1.5">
            <h1 className={ui.title}>Upload a drawing</h1>
            <p className={ui.subtitle}>Drawings are uploaded into a project.</p>
          </div>
          <EmptyState
            title={missing ? "Project not found" : "No project chosen"}
            message="Open a project, then upload drawings into it."
          >
            <Link href="/projects" className={ui.primary}>
              Go to your projects
            </Link>
          </EmptyState>
        </main>
      </div>
    );

  // read: the next step (Verify) is the title row's red button, and Upload and read is secondary
  const read = !!drawing && (drawing.status === "extracted" || drawing.status === "verified");

  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-4">
          <div className="min-w-0 flex-1 basis-80 space-y-1.5">
            <h1 className={ui.title}>Upload a drawing</h1>
            <p className={ui.subtitle}>It is read automatically. You check the result before anything is planned.</p>
          </div>
          {/* always there, so its status line is in the page before the link appears */}
          <div className="ml-auto flex max-w-full flex-wrap items-center justify-end gap-3">
            <NextStep step="verify" drawingId={drawing?.drawing_id ?? ""} shown={read} announce={read} />
          </div>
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
            <button type="submit" disabled={!project || !file || busy || drawing?.status === "uploaded"} className={read ? ui.secondary : ui.primary}>
              {busy ? "Uploading…" : "Upload and read"}
            </button>
            <p className="text-[13px] text-muted">Reading usually takes under a minute.</p>
          </div>
        </form>

        {error && <Callout tone="error">{error}</Callout>}
        {project && (
          <p className="text-sm">
            <Link href={`/projects/${project.project_id}`} className={ui.link}>
              ← Back to {project.name}
            </Link>
          </p>
        )}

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
          </div>
        )}
      </main>
    </div>
  );
}

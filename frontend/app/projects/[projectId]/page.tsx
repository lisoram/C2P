"use client";

/**
 * One project's drawings with their status and next step (Figma "Project · drawings" 5:255),
 * or the empty folder ("Project · empty" 48:1285). Someone else's project reads as not found.
 */

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { addedAt } from "@/components/projects/dates";
import EmptyState from "@/components/projects/EmptyState";
import RenameDialog from "@/components/projects/RenameDialog";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { ErrorIcon } from "@/components/ui/icons";
import {
  getProject,
  listProjectDrawings,
  PROJECT_RENAMED,
  type Project,
  type ProjectDrawing,
} from "@/lib/api/projects";
import { ApiError } from "@/lib/api/request";

const POLL_MS = 4000; // while a drawing is being read

const STATUS: Record<ProjectDrawing["stage"], { label: string; cls: string }> = {
  reading: { label: "Reading…", cls: "border-line text-muted" },
  failed: { label: "Failed", cls: "border-error/60 text-error" },
  to_verify: { label: "To verify", cls: "border-accent-light text-accent-light" },
  verified: { label: "Verified", cls: "border-ink text-ink" },
  planned: { label: "Planned", cls: "border-ink text-ink" },
};

function nextStep(d: ProjectDrawing, projectId: string): { label: string; href: string | null } {
  const drawing = `/drawings/${d.drawing_id}`;
  switch (d.next_step) {
    case "wait":
      return { label: "Wait", href: null };
    case "upload_again":
      return { label: "Upload again", href: `/upload?project=${projectId}` };
    case "verify":
      return { label: "Verify", href: drawing };
    case "part_model":
      return { label: "Part model", href: `${drawing}/part-model` };
    case "process_plan":
      return { label: "Process plan", href: `${drawing}/process-plan` };
    case "see_reports":
      return { label: "See reports", href: `${drawing}/report` };
  }
}

export default function ProjectPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const router = useRouter();
  const [project, setProject] = useState<Project | null>(null);
  const [drawings, setDrawings] = useState<ProjectDrawing[] | null>(null);
  const [missing, setMissing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [renaming, setRenaming] = useState(false);

  const failed = useCallback((e: ApiError) => {
    // an address that isn't an id at all answers 422: there is no such project either
    if (e.code === "PROJECT_NOT_FOUND" || e.code === "VALIDATION_ERROR") setMissing(true);
    else setError(`${e.message} (${e.code})`);
  }, []);

  useEffect(() => {
    getProject(projectId).then(setProject).catch(failed);
    listProjectDrawings(projectId).then(setDrawings).catch(failed);
  }, [projectId, failed]);

  useEffect(() => {
    if (!drawings?.some((d) => d.stage === "reading")) return;
    const timer = setTimeout(() => listProjectDrawings(projectId).then(setDrawings).catch(failed), POLL_MS);
    return () => clearTimeout(timer);
  }, [drawings, projectId, failed]);

  const close = useCallback(() => setRenaming(false), []);

  if (missing)
    return (
      <div className={ui.page}>
        <main className={ui.content}>
          <h1 className={ui.title}>Project not found</h1>
          <p className={ui.subtitle}>There is no project at this address.</p>
          <Link href="/projects" className={ui.primary}>
            Go to your projects
          </Link>
        </main>
      </div>
    );

  const upload = `/upload?project=${projectId}`;
  const count = drawings?.length ?? 0;

  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="min-w-0 space-y-1.5">
            <h1 className={`${ui.title} break-words`}>{project?.name ?? "…"}</h1>
            <p className={ui.subtitle}>
              {!drawings
                ? "Loading…"
                : count === 0
                  ? "No drawings in this project yet."
                  : count === 1
                    ? "1 drawing. Open it to carry on where it stopped."
                    : `${count} drawings. Open one to carry on where it stopped.`}
            </p>
          </div>
          <div className="flex gap-3">
            <button type="button" onClick={() => setRenaming(true)} disabled={!project} className={ui.secondary}>
              Rename
            </button>
            {count > 0 && (
              <Link href={upload} className={ui.primary}>
                Upload drawing
              </Link>
            )}
          </div>
        </div>

        {error && <Callout tone="error">{error}</Callout>}
        {drawings?.length === 0 && (
          <EmptyState
            title="This folder is empty"
            message="Upload your first drawing to start. It will appear here with its status and next step."
          >
            <Link href={upload} className={ui.primary}>
              Upload drawing
            </Link>
          </EmptyState>
        )}
        {drawings && drawings.length > 0 && (
          <div className={`${ui.card} overflow-x-auto`}>
            <table className="w-full min-w-[720px] table-fixed text-left text-sm text-ink">
              <colgroup>
                <col className="w-[40%]" />
                <col className="w-[18%]" />
                <col className="w-[22%]" />
                <col className="w-[20%]" />
              </colgroup>
              <thead className="border-b border-line">
                <tr>
                  <th className={ui.listTh}>Drawing</th>
                  <th className={ui.listTh}>Status</th>
                  <th className={ui.listTh}>Added</th>
                  <th className={ui.listTh}>Next step</th>
                </tr>
              </thead>
              <tbody>
                {drawings.map((d) => {
                  const status = STATUS[d.stage];
                  const next = nextStep(d, projectId);
                  return (
                    <tr
                      key={d.drawing_id}
                      // the whole row opens the next step, as in the design; the link does it for keyboards
                      onClick={(e) => {
                        if (next.href && !(e.target as HTMLElement).closest("a")) router.push(next.href);
                      }}
                      className={`${ui.row} ${next.href ? "cursor-pointer" : ""}`}
                    >
                      <td className={`${ui.listTd} truncate font-semibold`} title={d.file_name}>
                        {d.file_name}
                      </td>
                      <td className={ui.listTd}>
                        <span className={`${ui.pill} ${status.cls}`}>
                          {d.stage === "failed" && <ErrorIcon className="mr-1 align-[-2px]" />}
                          {status.label}
                        </span>
                      </td>
                      <td className={`${ui.listTd} text-muted`}>{addedAt(d.created_at)}</td>
                      <td className={ui.listTd}>
                        {next.href ? (
                          <Link href={next.href} className={ui.nextStep} aria-label={`${next.label}: ${d.file_name}`}>
                            {next.label}
                          </Link>
                        ) : (
                          <span className="font-semibold text-accent-light">{next.label}</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {renaming && project && (
          <RenameDialog
            project={project}
            onClose={close}
            onRenamed={(renamed) => {
              setProject(renamed);
              setRenaming(false);
              window.dispatchEvent(new CustomEvent(PROJECT_RENAMED, { detail: renamed }));
            }}
          />
        )}
      </main>
    </div>
  );
}

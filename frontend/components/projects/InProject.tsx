"use client";

/**
 * A list page inside a project (?project=). It shows that project's drawings only; with no
 * project chosen it shows an empty state instead of a list.
 */

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import EmptyState from "@/components/projects/EmptyState";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { getProject, type Project } from "@/lib/api/projects";
import { ApiError } from "@/lib/api/request";

type Props = { title: string; children: (project: Project) => React.ReactNode };

export default function InProject(props: Props) {
  return (
    <Suspense>
      <ForProject {...props} />
    </Suspense>
  );
}

/** A fresh page for each project: nothing loaded for one is shown under another. */
function ForProject(props: Props) {
  const projectId = useSearchParams().get("project");
  return <Loaded key={projectId ?? ""} projectId={projectId} {...props} />;
}

function Loaded({ projectId, title, children }: Props & { projectId: string | null }) {
  const [project, setProject] = useState<Project | null>(null);
  const [missing, setMissing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!projectId) return;
    getProject(projectId)
      .then(setProject)
      .catch((e: ApiError) => {
        if (e.code === "PROJECT_NOT_FOUND" || e.code === "VALIDATION_ERROR") setMissing(true);
        else setError(`${e.message} (${e.code})`);
      });
  }, [projectId]);

  if (project) return <>{children(project)}</>;
  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <h1 className={ui.title}>{title}</h1>
        {!projectId || missing ? (
          <EmptyState
            title={missing ? "Project not found" : "No project chosen"}
            message="Open a project to see its drawings here."
          >
            <Link href="/projects" className={ui.primary}>
              Open a project
            </Link>
          </EmptyState>
        ) : error ? (
          <Callout tone="error">{error}</Callout>
        ) : (
          <p className="text-sm text-muted">Loading…</p>
        )}
      </main>
    </div>
  );
}

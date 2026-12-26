"use client";

/** Your projects (Figma "Projects" 5:198), where you land after Log in. */

import Link from "next/link";
import { useEffect, useState } from "react";

import { updatedAgo } from "@/components/projects/dates";
import EmptyState from "@/components/projects/EmptyState";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { listProjects, type Project } from "@/lib/api/projects";
import { ApiError } from "@/lib/api/request";

export default function ProjectsPage() {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listProjects()
      .then(setProjects)
      .catch((e: ApiError) => setError(`${e.message} (${e.code})`));
  }, []);

  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1.5">
            <h1 className={ui.title}>Your projects</h1>
            <p className={ui.subtitle}>A project is a folder of drawings.</p>
          </div>
          <Link href="/projects/new" className={ui.primary}>
            + New project
          </Link>
        </div>

        {error && <Callout tone="error">{error}</Callout>}
        {!projects && !error && <p className="text-sm text-muted">Loading…</p>}
        {projects?.length === 0 && (
          <EmptyState title="No projects yet" message="A project is a folder of drawings. Create your first one to start.">
            <Link href="/projects/new" className={ui.primary}>
              Create a project
            </Link>
          </EmptyState>
        )}
        {projects && projects.length > 0 && (
          <ul className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {projects.map((p) => (
              <li key={p.project_id} className="min-w-0">
                <Link
                  href={`/projects/${p.project_id}`}
                  className="flex h-full flex-col items-start gap-3 rounded-[14px] border border-line bg-surface p-6 transition-colors duration-200 ease-out hover:border-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light"
                >
                  <span className="h-2 w-9 rounded-[3px] bg-accent" aria-hidden />
                  <span className="w-full truncate text-[19px] font-semibold text-ink">{p.name}</span>
                  <span className="text-sm text-ink">
                    {p.drawing_count} drawing{p.drawing_count === 1 ? "" : "s"}
                  </span>
                  <span className="text-[13px] text-muted">{updatedAgo(p.updated_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </main>
    </div>
  );
}

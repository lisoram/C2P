"use client";

/**
 * The Report step with no drawing chosen. Reports are the plan versions of one drawing, so
 * this page says so and leads to the drawings with a process plan.
 */

import Link from "next/link";

import InProject from "@/components/projects/InProject";
import { ui } from "@/components/ui/design";

export default function ReportsPage() {
  return <InProject title="Reports">{(project) => <NoDrawing projectId={project.project_id} />}</InProject>;
}

function NoDrawing({ projectId }: { projectId: string }) {
  return (
    <div className={ui.page}>
      <main className={ui.content}>
        <div className="space-y-1.5">
          <h1 className={ui.title}>Reports</h1>
          <p className={ui.subtitle}>Every plan generated for a drawing. Only approved plans can be downloaded.</p>
        </div>
        <section className={`${ui.card} space-y-4 p-5 text-sm`}>
          <p className="text-ink">
            No drawing chosen. <span className="text-muted">Reports belong to one drawing: choose it from the process plans.</span>
          </p>
          <Link href={`/process-plans?project=${projectId}`} className={ui.primary}>
            Choose a drawing
          </Link>
        </section>
      </main>
    </div>
  );
}

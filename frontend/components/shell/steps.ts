/**
 * The six workflow steps of the left icon bar (Figma "Step bar"), and where each one leads.
 *
 * With a drawing chosen (a /drawings/[id] page, or Shop setup opened from one), a step opens
 * that drawing's page. With none, it opens the step's list page for the project on screen
 * (?project=); with no project either, the list page shows its empty state. Upload always
 * means "into the project on screen". The Report step opens the drawing's Report history
 * (its plan versions); with no drawing, a page that asks to choose one.
 */

export type StepKey = "upload" | "verify" | "part-model" | "shop" | "process-plan" | "report";

export type Step = {
  key: StepKey;
  name: string;
  /** The design's text under the step when its details are open. */
  description: string;
  icon: string;
  /** Where the step leads with no drawing chosen, and that page's name (for the breadcrumb). */
  list: string;
  listName: string;
  /** Where the step leads for a chosen drawing. */
  forDrawing: (id: string) => string;
};

export const STEPS: Step[] = [
  {
    key: "upload",
    name: "Upload",
    description: "Add a drawing to start.",
    icon: "/rocetri/step-upload.svg",
    list: "/upload",
    listName: "Upload",
    forDrawing: () => "/upload",
  },
  {
    key: "verify",
    name: "Verify",
    description: "Review the details read from the drawing.",
    icon: "/rocetri/step-verify.svg",
    list: "/verified",
    listName: "Verified drawings",
    forDrawing: (id) => `/drawings/${id}`,
  },
  {
    key: "part-model",
    name: "Part model",
    description: "Check features and stock for the part.",
    icon: "/rocetri/step-part-model.svg",
    list: "/part-models",
    listName: "Part models",
    forDrawing: (id) => `/drawings/${id}/part-model`,
  },
  {
    key: "shop",
    name: "Shop setup",
    description: "Review available tools and machines.",
    icon: "/rocetri/step-shop-setup.svg",
    list: "/shop",
    listName: "Shop setup",
    forDrawing: (id) => `/shop?drawing=${id}`,
  },
  {
    key: "process-plan",
    name: "Process plan",
    description: "Review the order of machining steps.",
    icon: "/rocetri/step-process-plan.svg",
    list: "/process-plans",
    listName: "Process plans",
    forDrawing: (id) => `/drawings/${id}/process-plan`,
  },
  {
    key: "report",
    name: "Report",
    description: "View generated reports.",
    icon: "/rocetri/step-report.svg",
    list: "/reports",
    listName: "Reports",
    forDrawing: (id) => `/drawings/${id}/report`,
  },
];

const DRAWING = /^\/drawings\/([^/]+)(\/part-model|\/process-plan|\/report)?\/?$/;

/** The step the page belongs to and the drawing chosen, from the address. */
export function where(pathname: string, search: string): { step: StepKey | null; drawingId: string | null } {
  const m = DRAWING.exec(pathname);
  if (m) {
    const step: StepKey =
      m[2] === "/part-model" ? "part-model" : m[2] === "/process-plan" ? "process-plan" : m[2] === "/report" ? "report" : "verify";
    return { step, drawingId: decodeURIComponent(m[1]) };
  }
  const drawing = new URLSearchParams(search).get("drawing");
  if (pathname === "/shop") return { step: "shop", drawingId: drawing || null };
  if (pathname === "/upload") return { step: "upload", drawingId: null };
  // the design highlights Upload on a project's page
  if (/^\/projects\/(?!new\/?$)[^/]+\/?$/.test(pathname)) return { step: "upload", drawingId: null };
  if (pathname === "/verified") return { step: "verify", drawingId: null };
  if (pathname === "/part-models") return { step: "part-model", drawingId: null };
  if (pathname === "/process-plans") return { step: "process-plan", drawingId: null };
  if (pathname === "/reports") return { step: "report", drawingId: null };
  return { step: null, drawingId: null };
}

export function hrefOf(step: Step, drawingId: string | null, projectId: string | null): string {
  if (drawingId && step.key !== "upload") return step.forDrawing(drawingId);
  return projectId ? `${step.list}?project=${projectId}` : step.list;
}

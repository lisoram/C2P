"use client";

/**
 * The signed-in frame of the Figma design ("Floating bars v3 (plain)"): a floating top bar
 * (logo, breadcrumbs, the user's name and profile circle) and a floating side bar with the six
 * steps. See docs/design/figma-design-notes.md.
 *
 * Breadcrumb: Projects / project / drawing / step.
 *
 * Top bar: 56 px, 16 px from the top, lined up with the page content (max-w-[1440px], px-8,
 * after the 68 px left column). Its sticky wrapper (#app-header, --app-header-h = 72 px) lets
 * clicks through beside the bar; a fade in the page colour behind it hides what scrolls past.
 *
 * Side bar: fixed, 23 px from the left, centred in the window (never closer than 12 px to the
 * top bar). A step opens that step's page for the drawing on screen, or the project's list page
 * when no drawing is chosen (steps.ts). The arrow at the bottom widens it (64 to 192 px, over the
 * page) to show the step names; the arrow, a click outside, Escape or opening a page closes it.
 * One list serves both widths; Projects is always its first row. The 68 px column stays empty,
 * so the page never moves. The Projects pages (/projects, /projects/new, /projects/{id}) have
 * no side bar.
 * The logo opens Projects. The project on screen comes from the address (/projects/{id} or
 * ?project=) or, on a drawing's pages, from the drawing.
 * The landing page (/), Log in and Sign up show without the bars. System status (/status) has
 * no link here; it opens by its address.
 */

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { RequireLogin, SessionProvider, useSession } from "@/components/auth/Session";
import { DrawingWindowProvider } from "@/components/drawing/DrawingWindow";
import { ConfirmHost } from "@/components/ui/ConfirmDialog";
import { getDrawing } from "@/lib/api";
import { getProject, PROJECT_RENAMED, type Project } from "@/lib/api/projects";
import { AUTH_PATHS } from "@/lib/api/request";

import { StepGuard, StepLockProvider, useStepLocks } from "./StepLock";
import type { Lock } from "./stepRules";
import { hrefOf, STEPS, where, type StepKey } from "./steps";
import UserMenu from "./UserMenu";

const focus =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light";

export default function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  // the landing page, Log in and Sign up are whole screens of their own and public;
  // everything else needs a login
  if (pathname === "/" || AUTH_PATHS.includes(pathname)) return <>{children}</>;
  // the popped-out drawing's owner sits above the pages, so it stays open between Verify and
  // Part model of the same drawing (components/drawing/DrawingWindow.tsx)
  return (
    <SessionProvider>
      <DrawingWindowProvider>
        <Frame>{children}</Frame>
      </DrawingWindowProvider>
    </SessionProvider>
  );
}

function Frame({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const session = useSession();
  const loggedOut = session === undefined || session === null; // not known yet, or nobody
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(false);
  const [drawing, setDrawing] = useState<{ id: string; name: string; projectId: string | null } | null>(null);
  const rail = useRef<HTMLElement>(null);

  // opening a page closes the open side bar
  useEffect(() => setOpen(false), [pathname]);

  const { step, drawingId } = where(pathname, search);
  const inPath = /^\/projects\/([^/]+)\/?$/.exec(pathname)?.[1];
  const projectId = drawingId
    ? drawing?.id === drawingId
      ? drawing.projectId
      : null
    : inPath && inPath !== "new"
      ? inPath
      : new URLSearchParams(search).get("project");
  const [project, setProject] = useState<Project | null>(null);
  const [notFound, setNotFound] = useState<string | null>(null); // a project id with no project

  useEffect(() => {
    if (loggedOut || !projectId) return;
    let live = true;
    getProject(projectId)
      .then((p) => live && setProject(p))
      .catch(() => live && setNotFound(projectId));
    return () => {
      live = false;
    };
    // again on each page: a first drawing uploaded opens the steps after Upload
  }, [loggedOut, projectId, pathname]);

  useEffect(() => {
    const renamed = (e: Event) => setProject((e as CustomEvent<Project>).detail);
    window.addEventListener(PROJECT_RENAMED, renamed);
    return () => window.removeEventListener(PROJECT_RENAMED, renamed);
  }, []);

  useEffect(() => {
    if (loggedOut || !drawingId || drawing?.id === drawingId) return;
    let live = true;
    getDrawing(drawingId)
      .then((d) => live && setDrawing({ id: drawingId, name: d.file_name, projectId: d.project_id ?? null }))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [loggedOut, drawingId, drawing?.id]);

  // the open panel closes on a click outside it or Escape
  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => {
      if (rail.current && !rail.current.contains(e.target as Node)) setOpen(false);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("mousedown", down);
      document.removeEventListener("keydown", key);
    };
  }, [open]);

  const current = STEPS.findIndex((s) => s.key === step);
  // Projects and New project: no side bar and no 68 px column (inside a project it shows)
  const onProjects = pathname === "/projects" || pathname === "/projects/new";
  // the project on screen's drawing count: undefined while it loads, null with no project
  const projectDrawings = !projectId || notFound === projectId ? null : project?.project_id === projectId ? project.drawing_count : undefined;
  const name = drawingId && drawing?.id === drawingId ? drawing.name : drawingId ? "…" : null;
  const crumbs: { label: string; href?: string }[] = [];
  const projectName = project && project.project_id === projectId ? project.name : notFound === projectId ? "Not found" : "…";
  if (pathname === "/status") crumbs.push({ label: "System status" });
  else if (pathname === "/profile") crumbs.push({ label: "Profile" });
  else if (pathname === "/projects") crumbs.push({ label: "Projects" });
  else if (pathname === "/projects/new")
    crumbs.push({ label: "Projects", href: "/projects" }, { label: "New project" });
  else if (inPath) crumbs.push({ label: "Projects", href: "/projects" }, { label: projectName });
  else if (current >= 0) {
    const s = STEPS[current];
    if (projectId || drawingId)
      crumbs.push(
        { label: "Projects", href: "/projects" },
        { label: projectName, href: projectId ? `/projects/${projectId}` : undefined },
      );
    if (drawingId)
      crumbs.push({ label: name ?? "", href: `/drawings/${drawingId}` }, { label: s.name });
    else crumbs.push({ label: s.listName });
  }

  return (
    <StepLockProvider drawingId={drawingId} page={pathname + search}>
      {/* the query string (Shop setup opened from a drawing): /shop to /shop?drawing= keeps the pathname */}
      <Suspense fallback={null}>
        <SearchWatcher onChange={setSearch} />
      </Suspense>
      {/* the app's "Are you sure?" dialog (askConfirm) */}
      <ConfirmHost />
      {/* sticky, exactly --app-header-h high: sticky panels, scroll margins and the process
          plan's chat measure it. Clicks beside the bar go through to the page. */}
      <div id="app-header" className="pointer-events-none sticky top-0 z-[35] flex h-[var(--app-header-h)] font-sans">
        {/* the page colour behind the bar, fading out by 84 px */}
        <div aria-hidden className="absolute inset-x-0 top-0 h-[84px] bg-[linear-gradient(to_bottom,theme(colors.canvas)_60px,transparent_84px)]" />
        {!onProjects && <div className="w-[68px] shrink-0" />}
        <div className="relative min-w-0 flex-1">
          <div className="mx-auto w-full max-w-[1440px] px-8 pt-4">
            <header className="pointer-events-auto flex h-14 items-center gap-6 rounded-full border border-bar-line bg-bar pl-4 pr-[7px] shadow-bar">
              <Link href="/projects" className={`flex shrink-0 items-center gap-2 rounded-full ${focus}`} aria-label="Rocetri, go to your projects">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src="/rocetri/rocetri-symbol.svg" width={32} height={32} alt="" />
                <span className="font-display text-[20px] font-bold text-ink">Rocetri</span>
              </Link>
              <nav aria-label="Breadcrumb" className="min-w-0 flex-1 truncate text-[13px] text-muted">
                {crumbs.map((c, i) => (
                  <span key={i}>
                    {i > 0 && <span className="mx-2" aria-hidden>/</span>}
                    {c.href ? (
                      <Link href={c.href} className={`rounded transition-colors duration-200 ease-out hover:text-ink ${focus}`}>
                        {c.label}
                      </Link>
                    ) : (
                      <span aria-current={i === crumbs.length - 1 ? "page" : undefined}>{c.label}</span>
                    )}
                  </span>
                ))}
              </nav>
              <UserMenu />
            </header>
          </div>
        </div>
      </div>

      {/* the side bar: over the page, the 68 px column below keeps the page in place. Not on the
          Projects pages (no drawing or step is chosen there yet) */}
      {!onProjects && (
        <nav
          ref={rail}
          aria-label="Workflow"
          className={`fixed left-[23px] top-[max(calc(var(--app-header-h)+12px),calc((var(--full-h)-522px)/2))] z-[35] flex h-[min(522px,calc(var(--full-h)-var(--app-header-h)-24px))] flex-col gap-3 overflow-hidden rounded-[32px] border border-bar-line bg-bar p-[9px] font-sans shadow-bar transition-[width] duration-200 ease-in-out motion-reduce:transition-none ${
            open ? "w-[192px]" : "w-16"
          }`}
        >
          <Steps step={step} drawingId={drawingId} projectId={projectId} open={open} projectDrawings={projectDrawings} />
          <button
            type="button"
            aria-expanded={open}
            aria-label={open ? "Collapse the step names" : "Show the step names"}
            title={open ? undefined : "Show the step names"}
            onClick={() => setOpen((o) => !o)}
            className={`mt-auto flex h-11 w-full shrink-0 items-center gap-3 rounded-[14px] border border-bar-line bg-bar-tile px-[11px] text-bar-soft transition-colors duration-200 ease-out hover:text-ink ${focus}`}
          >
            <Arrow left={open} />
            <span
              aria-hidden
              className={`whitespace-nowrap text-sm transition-opacity duration-200 ease-in-out motion-reduce:transition-none ${open ? "opacity-100" : "opacity-0"}`}
            >
              Collapse
            </span>
          </button>
        </nav>
      )}

      <div className="flex">
        {!onProjects && <div className="w-[68px] shrink-0" />}
        <div className="min-w-0 flex-1">
          {/* Profile doesn't wait for the login check: its Log out must be there even if that
              hangs. A visitor who is not logged in is still sent to Log in. */}
          {pathname === "/profile" ? (
            children
          ) : (
            <RequireLogin>
              <StepGuard step={step}>{children}</StepGuard>
            </RequireLogin>
          )}
        </div>
      </div>
    </StepLockProvider>
  );
}

function SearchWatcher({ onChange }: { onChange: (search: string) => void }) {
  const query = useSearchParams().toString();
  useEffect(() => onChange(query ? `?${query}` : ""), [query, onChange]);
  return null;
}

const ROW = `flex h-11 w-full shrink-0 items-center gap-3 rounded-[14px] px-3 transition-colors duration-200 ease-out ${focus}`;

/** Projects (with a divider under it), then the six steps: one list for both widths. Short
 *  windows: the gaps shrink first (each step row is 62 px, at least 48), then it scrolls.
 *  A locked step is not a link: its icon and name are faded (35%), with no hover and a normal
 *  cursor; the reason is in the tooltip and for screen readers, and it is still reachable by
 *  keyboard. While the facts load, the later steps look the same. A step that opens fades to
 *  full white in 0.2 s. Projects is never faded. */
function Steps({
  step,
  drawingId,
  projectId,
  open,
  projectDrawings,
}: {
  step: StepKey | null;
  drawingId: string | null;
  projectId: string | null;
  open: boolean;
  projectDrawings: number | null | undefined;
}) {
  const { locks } = useStepLocks();
  const lockOf = (key: StepKey): Lock | null => {
    if (key === "upload") return { open: true };
    if (!drawingId) {
      // no drawing chosen: in a project with no drawings, only Upload (and Shop setup, for the
      // tools) open; with no project, the list pages are for choosing one
      if (key === "shop" || projectDrawings === null) return { open: true };
      if (projectDrawings === undefined) return null; // the project is still loading
      return projectDrawings > 0 ? { open: true } : { open: false, reason: "Upload a drawing to this project first." };
    }
    return key === "verify" ? { open: true } : locks ? locks[key] : null;
  };
  // the steps that were not open on the last render: they fade in when they open
  const shut = useRef(new Set<StepKey>());
  const wasShut = new Set(shut.current);
  useEffect(() => {
    shut.current = new Set(STEPS.filter((s) => !lockOf(s.key)?.open).map((s) => s.key));
  });
  const fade = `transition-opacity duration-200 ease-in-out motion-reduce:transition-none ${open ? "opacity-100" : "opacity-0"}`;
  return (
    <ul className="flex min-h-0 shrink flex-col overflow-y-auto overflow-x-hidden [scrollbar-width:none]">
      {/* always first, never locked: back to the projects */}
      <li className="flex shrink-0 flex-col">
        <Link href="/projects" title={open ? undefined : "Projects"} className={`${ROW} hover:bg-bar-tile`}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/rocetri/projects.svg" width={20} height={20} alt="" className="shrink-0" />
          <span className={`whitespace-nowrap text-sm text-ink ${fade}`}>Projects</span>
        </Link>
        <div aria-hidden className="mx-1 mt-[9px] h-px shrink-0 bg-bar-line" />
      </li>
      {STEPS.map((s, i) => {
        const here = s.key === step;
        const to = drawingId ? s.name : `${s.name}: ${s.listName}`;
        const lock = lockOf(s.key);
        const icon = (
          <span className="flex size-5 shrink-0 items-center justify-center">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={s.icon} width={s.key === "shop" ? 23 : 20} height={s.key === "shop" ? 23 : 20} alt="" className="max-w-none" />
          </span>
        );
        const name = (
          <span className={`whitespace-nowrap text-sm text-ink ${here ? "font-medium" : ""} ${fade}`}>
            {s.name}
            {!drawingId && <span className="sr-only">: {s.listName}</span>}
          </span>
        );
        return (
          <li key={s.key} className={`flex min-h-12 shrink items-end ${i === 0 ? "basis-[53px]" : "basis-[62px]"}`}>
            {lock?.open ? (
              <Link
                href={hrefOf(s, drawingId, projectId)}
                title={open ? undefined : to}
                aria-current={here ? "page" : undefined}
                className={`${ROW} ${here ? "bg-accent" : "hover:bg-bar-tile"} ${wasShut.has(s.key) ? "animate-unlock" : ""}`}
              >
                {icon}
                {name}
              </Link>
            ) : (
              <span
                role="link"
                aria-disabled="true"
                tabIndex={0}
                title={lock ? `${s.name} is locked: ${lock.reason}` : `${s.name}: checking the steps before it…`}
                className={`${ROW} cursor-default`}
              >
                <span className="flex items-center gap-3 opacity-35">
                  {icon}
                  {name}
                </span>
                <span className="sr-only">{lock ? `, locked. ${lock.reason}` : ", checking the steps before it"}</span>
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** The side bar's arrow: right to widen it, left to make it narrow again. */
function Arrow({ left }: { left: boolean }) {
  return (
    <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0">
      <path d={left ? "M12 5l-5 5 5 5" : "M8 5l5 5-5 5"} />
    </svg>
  );
}

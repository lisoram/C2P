"use client";

/**
 * The signed-in frame of the Figma design: the app header (logo, breadcrumbs) and the left
 * icon bar ("App rail"). See docs/design/figma-design-notes.md.
 *
 * Breadcrumb: Projects / project / drawing / step.
 *
 * Icon bar: a step icon opens that step's page for the drawing on screen, or the project's
 * list page when no drawing is chosen (steps.ts). As in the design there is no separate toggle: a click
 * on the bar's empty space opens the "Workflow" panel (216 px, over the page) with the step
 * names; a step's chevron shows its description; a click outside, Escape or opening a page
 * closes it. Keyboard users get a "Show step names" button when they tab into the bar.
 * System status (/status, for testing) is a small link at the bottom (where the design puts
 * Profile), in the development server only. The header's
 * right end has the user's name and the Profile button (UserMenu); Log out is on Profile.
 * The logo opens Projects. The project on screen comes from the address (/projects/{id} or
 * ?project=) or, on a drawing's pages, from the drawing.
 * The landing page (/), Log in and Sign up show without the header and the bar.
 */

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { RequireLogin, SessionProvider, useSession } from "@/components/auth/Session";
import { DrawingWindowProvider } from "@/components/drawing/DrawingWindow";
import { getDrawing } from "@/lib/api";
import { getProject, PROJECT_RENAMED, type Project } from "@/lib/api/projects";
import { AUTH_PATHS } from "@/lib/api/request";

import { hrefOf, STEPS, where, type StepKey } from "./steps";
import UserMenu from "./UserMenu";

// next dev only: a built site has no link to System status, which costs a model call to open
const SHOW_STATUS_LINK = process.env.NODE_ENV === "development";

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
  const [details, setDetails] = useState<Set<StepKey>>(new Set());
  const [drawing, setDrawing] = useState<{ id: string; name: string; projectId: string | null } | null>(null);
  const rail = useRef<HTMLElement>(null);

  // the query string (Shop setup opened from a drawing), read after the page changes
  useEffect(() => {
    setSearch(window.location.search);
    setOpen(false);
  }, [pathname]);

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
  }, [loggedOut, projectId]);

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

  const stepHref = (s: (typeof STEPS)[number]) => hrefOf(s, drawingId, projectId);

  function toggleDetails(key: StepKey) {
    setDetails((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  return (
    <>
      <header
        id="app-header"
        className="sticky top-0 z-40 flex h-[var(--app-header-h)] items-center gap-6 border-b border-line bg-surface px-8 font-sans"
      >
        <Link href="/projects" className={`flex shrink-0 items-center gap-2.5 rounded-lg ${focus}`} aria-label="Rocetri, go to your projects">
          <span className="relative block size-11 overflow-hidden rounded-lg">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/rocetri/rocetri-symbol.svg" width={40} height={40} alt="" className="absolute left-[2px] top-[2px]" />
          </span>
          <span className="font-display text-[22px] font-bold text-ink">Rocetri</span>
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

      <div className="flex">
        {/* the bar keeps 68 px in the page; the open panel lies over the page */}
        <div className="relative z-30 w-[68px] shrink-0 bg-surface">
          <div className="sticky top-[var(--app-header-h)] h-[calc(var(--full-h)-var(--app-header-h))]">
            <nav
              ref={rail}
              aria-label="Workflow"
              onClick={(e) => {
                if (!open && !(e.target as HTMLElement).closest("a, button")) setOpen(true);
              }}
              className={`absolute inset-y-0 left-0 z-40 flex flex-col overflow-hidden bg-surface py-3 font-sans transition-[width,box-shadow] duration-200 ease-out motion-reduce:transition-none ${
                open ? "w-[216px] cursor-default shadow-2xl shadow-black/60" : "w-[68px] cursor-pointer"
              }`}
            >
              <button
                type="button"
                aria-expanded={open}
                onClick={() => setOpen((o) => !o)}
                className="sr-only rounded-md bg-canvas px-2 py-1 text-xs text-ink focus:not-sr-only focus:absolute focus:left-2 focus:top-1 focus:z-10"
              >
                {open ? "Hide step names" : "Show step names"}
              </button>

              <div className="relative min-h-0 flex-1">
                {/* compact: icons only */}
                <ul
                  aria-hidden={open}
                  className={`absolute inset-x-0 top-0 flex w-[68px] flex-col items-center gap-1.5 pt-2 transition-opacity duration-150 ease-out ${
                    open ? "pointer-events-none opacity-0" : "opacity-100"
                  }`}
                >
                  {STEPS.map((s) => {
                    const here = s.key === step;
                    const to = drawingId ? s.name : `${s.name}: ${s.listName}`;
                    return (
                      <li key={s.key}>
                        <Link
                          href={stepHref(s)}
                          tabIndex={open ? -1 : 0}
                          title={to}
                          aria-current={here ? "page" : undefined}
                          className={`flex size-11 items-center justify-center rounded-lg border transition-colors duration-200 ease-out ${focus} ${
                            here ? "border-rail-active-line bg-rail-active" : "border-transparent bg-canvas hover:border-line"
                          }`}
                        >
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img src={s.icon} width={18} height={18} alt="" />
                          <span className="sr-only">{to}</span>
                        </Link>
                      </li>
                    );
                  })}
                </ul>

                {/* open: the "Workflow" panel */}
                <div
                  aria-hidden={!open}
                  className={`absolute inset-y-0 left-0 flex w-[216px] flex-col gap-1.5 overflow-y-auto px-3 py-1 transition-opacity duration-200 ease-out ${
                    open ? "opacity-100" : "pointer-events-none opacity-0"
                  }`}
                >
                  <div className="flex h-[30px] shrink-0 items-center justify-between px-2 text-[11px] text-muted">
                    <span className="font-semibold tracking-[1.2px]">WORKFLOW</span>
                    {current >= 0 && (
                      <span>
                        {String(current + 1).padStart(2, "0")} / {String(STEPS.length).padStart(2, "0")}
                      </span>
                    )}
                  </div>
                  {STEPS.map((s, i) => {
                    const here = i === current;
                    const past = current >= 0 && i < current;
                    const shown = details.has(s.key);
                    const href = stepHref(s);
                    return (
                      <div
                        key={s.key}
                        className={`flex shrink-0 items-start gap-2 rounded-lg border ${
                          here ? "border-rail-active-line bg-rail-active" : "border-transparent"
                        }`}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex h-11 items-center gap-2 pl-2">
                            <Link
                              href={href}
                              tabIndex={open ? 0 : -1}
                              aria-current={here ? "page" : undefined}
                              className={`flex h-11 min-w-0 flex-1 items-center gap-2 rounded-md ${focus}`}
                            >
                              <span className="flex size-7 shrink-0 items-center justify-center rounded-[7px] bg-canvas">
                                {/* eslint-disable-next-line @next/next/no-img-element */}
                                <img src={s.icon} width={18} height={18} alt="" />
                              </span>
                              <span className="truncate text-[13px] font-semibold leading-[18px] text-ink">{s.name}</span>
                            </Link>
                            <button
                              type="button"
                              tabIndex={open ? 0 : -1}
                              aria-expanded={shown}
                              aria-label={`${shown ? "Hide" : "Show"} what ${s.name} is for`}
                              onClick={() => toggleDetails(s.key)}
                              className={`h-11 w-[22px] shrink-0 rounded ${focus}`}
                            >
                              {/* eslint-disable-next-line @next/next/no-img-element */}
                              <img src={shown ? "/rocetri/chevron-up.svg" : "/rocetri/chevron-down.svg"} width={22} height={44} alt="" />
                            </button>
                          </div>
                          {/* the design's details: smart animate, 0.18 s, ease out */}
                          <div
                            className={`grid transition-[grid-template-rows,opacity] duration-[180ms] ease-out motion-reduce:transition-none ${
                              shown ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"
                            }`}
                          >
                            <div className="overflow-hidden">
                              <p className="pb-2.5 pl-11 pr-2 text-xs leading-4 text-muted">{s.description}</p>
                            </div>
                          </div>
                        </div>
                        {past && (
                          <Link
                            href={href}
                            tabIndex={open ? 0 : -1}
                            title={`Return to ${s.name}`}
                            aria-label={`Return to ${s.name}`}
                            className={`flex h-11 w-[30px] shrink-0 items-center justify-center rounded-md bg-canvas text-[13px] font-semibold text-muted transition-colors duration-200 ease-out hover:text-ink ${focus}`}
                          >
                            ↵
                          </Link>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* bottom: System status, small */}
              {SHOW_STATUS_LINK && (
                <div className="shrink-0 px-3 pt-2.5">
                  <Link
                    href="/status"
                    title="System status"
                    aria-current={pathname === "/status" ? "page" : undefined}
                    className={`flex h-11 items-center gap-2.5 rounded-lg ${focus}`}
                  >
                    <span
                      className={`flex size-11 shrink-0 items-center justify-center rounded-[10px] border text-muted transition-colors duration-200 ease-out hover:text-ink ${
                        pathname === "/status" ? "border-rail-active-line bg-rail-active text-ink" : "border-line bg-canvas"
                      }`}
                    >
                      <StatusIcon />
                    </span>
                    <span
                      className={`whitespace-nowrap text-xs text-muted transition-opacity duration-200 ease-out ${open ? "opacity-100" : "opacity-0"}`}
                    >
                      System status
                    </span>
                  </Link>
                </div>
              )}
            </nav>
          </div>
        </div>

        <div className="min-w-0 flex-1">
          {/* Profile doesn't wait for the login check: its Log out must be there even if that
              hangs. A visitor who is not logged in is still sent to Log in. */}
          {pathname === "/profile" ? children : <RequireLogin>{children}</RequireLogin>}
        </div>
      </div>
    </>
  );
}

/** A pulse line (not in the design: System status has no icon there). */
function StatusIcon() {
  return (
    <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M1.5 8.5h3l1.8-4.5 3.4 8 1.8-3.5h3" />
    </svg>
  );
}

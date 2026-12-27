"use client";

/**
 * The drawing popped out of the page ("Pop out" on the image), like a video call's floating
 * picture: in its own small window that stays on top (Document Picture-in-Picture), or, in a
 * browser without it (or if the browser refuses), in a frame floating over the page.
 *
 * The owner lives in AppShell, above the pages, so the window stays open between Verify and
 * Part model of the same drawing. There is only ever one drawing panel: it is rendered here,
 * through a portal, into one `host` element, and only that element is moved between the page's
 * place for it (DrawingSlot), the small window and the floating frame. So zoom, position, the PDF
 * page and the loaded pictures stay as they are.
 *
 * - Popped out, the drawing counts as closed on the page (its column goes) and the page shows
 *   "Bring drawing back" (useDrawingWindow).
 * - Put back (the button, Escape, or closing the window with its X): back into the page's place
 *   for it. A page that has no place for it yet (still loading) gets it once it has.
 * - Another drawing, any other page, or a full page load (log out) closes it.
 *
 * `now.current` always holds where the drawing is. It is set together with the state in every
 * handler (go), never later in an effect: when the drawing pops out, the page's DrawingSlot is
 * removed in the same commit, and its cleanup must already see that the drawing is out, or it
 * would close the panel.
 */

import { usePathname } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";

import DrawingPanel, { type Place, type Popout } from "./DrawingPanel";

type Active = { drawingId: string; place: Place };
type Rect = { x: number; y: number; w: number; h: number };
type Edge = "n" | "s" | "e" | "w" | "ne" | "nw" | "se" | "sw";

/** The small window: start size, and the size "Bigger" asks for (window pixels, inside). */
const SMALL = { w: 460, h: 380 };
const BIG = { w: 980, h: 760 };
/** The floating frame (in the page's pixels, like every size on the site). */
const MIN_W = 280;
const MIN_H = 230;
const MARGIN = 24;
const ABOVE_ASSISTANT = 88; // starts above the assistant's round button (bottom right, 48 px)

/** Document Picture-in-Picture (not in TypeScript's DOM types yet). */
type PipApi = {
  requestWindow(options: { width: number; height: number; preferInitialWindowPlacement?: boolean }): Promise<Window>;
};

type Api = {
  dock: (drawingId: string, slot: HTMLElement) => void;
  undock: (slot: HTMLElement) => void;
  register: (drawingId: string, close: () => void) => () => void;
  popOut: () => void;
  putBack: () => void;
  close: () => void;
  toggleBig: () => void;
};

const Context = createContext<{ api: Api; active: Active | null } | null>(null);

export function DrawingWindowProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [active, setActive] = useState<Active | null>(null);
  const [big, setBig] = useState(false);
  const [focus, setFocus] = useState(0);
  const [rect, setRect] = useState<Rect | null>(null);
  const now = useRef<Active | null>(null);
  const bigNow = useRef(false);
  const host = useRef<HTMLDivElement | null>(null);
  const park = useRef<HTMLDivElement>(null); // hidden: where the drawing waits for a place
  const slot = useRef<HTMLElement | null>(null);
  const pageClose = useRef<{ drawingId: string; close: () => void } | null>(null);
  const pip = useRef<Window | null>(null);
  const pipHide = useRef<() => void>(() => undefined);
  const asking = useRef(false);

  const api = useMemo<Api>(() => {
    /** Every change of where the drawing is goes through here (see the note at the top). */
    function go(next: Active | null) {
      now.current = next;
      setActive(next);
    }
    function sized(toBig: boolean) {
      bigNow.current = toBig;
      setBig(toBig);
    }
    function ensureHost() {
      if (!host.current) {
        host.current = document.createElement("div");
        host.current.className = "flex h-full min-h-0 flex-col";
      }
      return host.current;
    }
    function shutPip() {
      const w = pip.current;
      pip.current = null;
      if (w) {
        w.removeEventListener("pagehide", pipHide.current);
        if (!w.closed) w.close();
      }
    }
    /** Back to the page: into its place if it has one, otherwise waiting (parked) for it. */
    function back() {
      const cur = now.current;
      if (!cur) return;
      const h = ensureHost();
      if (slot.current) slot.current.append(h);
      else park.current?.append(h);
      go({ ...cur, place: "page" });
      sized(false);
      setFocus((n) => n + 1);
    }
    function close() {
      shutPip();
      host.current?.remove();
      go(null);
      sized(false);
    }
    function float(cur: Active) {
      park.current?.append(ensureHost()); // the frame takes it when it appears
      setRect(clampRect({ x: Infinity, y: Infinity, ...SMALL }, bounds()));
      go({ ...cur, place: "float" });
      sized(false);
      setFocus((n) => n + 1);
    }
    return {
      dock(drawingId, el) {
        slot.current = el;
        const cur = now.current;
        if (cur && cur.drawingId !== drawingId) close();
        if (!now.current) go({ drawingId, place: "page" });
        if (now.current!.place === "page") el.append(ensureHost());
      },
      undock(el) {
        if (slot.current !== el) return;
        slot.current = null;
        // still in the page: the page closed it (or left). Out of the page: nothing to do.
        if (now.current?.place === "page") close();
      },
      register(drawingId, closeIt) {
        const entry = { drawingId, close: closeIt };
        pageClose.current = entry;
        return () => {
          if (pageClose.current === entry) pageClose.current = null;
        };
      },
      popOut() {
        const cur = now.current;
        if (!cur || cur.place !== "page" || asking.current) return;
        const pipApi = (window as Window & { documentPictureInPicture?: PipApi }).documentPictureInPicture;
        let request: Promise<Window> | null = null;
        try {
          // called at once in the click: the browser only opens it during a user action
          // preferInitialWindowPlacement: it starts at 460 x 380 each time, not at the last size
          request = pipApi
            ? pipApi.requestWindow({ width: SMALL.w, height: SMALL.h, preferInitialWindowPlacement: true })
            : null;
        } catch {
          request = null;
        }
        if (!request) return float(cur);
        asking.current = true;
        request.then(
          (w) => {
            asking.current = false;
            const still = now.current;
            if (!still || still.drawingId !== cur.drawingId || still.place !== "page") return w.close();
            try {
              prepare(w);
            } catch {
              // never leave an empty window: float it in the page instead
              w.close();
              return float(still);
            }
            const hide = () => {
              if (pip.current !== w) return;
              pip.current = null;
              back(); // closed with its X (or the browser's "back to tab")
            };
            pip.current = w;
            pipHide.current = hide;
            w.addEventListener("pagehide", hide);
            w.document.body.append(ensureHost());
            go({ ...still, place: "pip" });
            sized(false);
            setFocus((n) => n + 1);
          },
          () => {
            asking.current = false;
            const still = now.current;
            if (still && still.drawingId === cur.drawingId && still.place === "page") float(still);
          },
        );
      },
      putBack() {
        const cur = now.current;
        if (!cur || cur.place === "page") return;
        const w = pip.current;
        pip.current = null;
        back();
        if (w) {
          w.removeEventListener("pagehide", pipHide.current);
          if (!w.closed) w.close();
        }
      },
      close,
      toggleBig() {
        const cur = now.current;
        const toBig = !bigNow.current;
        if (cur?.place === "pip" && pip.current) {
          const w = pip.current;
          // the label follows what the browser really did (only while that window is still the one)
          resizePip(w, toBig, (big) => pip.current === w && sized(big));
        } else if (cur?.place === "float") {
          setRect((r) => r && clampRect({ ...r, ...(toBig ? BIG : SMALL) }, bounds()));
          sized(toBig);
        }
      },
    };
  }, []);

  // another drawing or another page closes it (Verify and Part model of the same drawing keep it)
  useEffect(() => {
    const cur = now.current;
    if (!cur) return;
    const m = /^\/drawings\/([^/]+)(\/part-model)?\/?$/.exec(pathname);
    if (!m || decodeURIComponent(m[1]) !== cur.drawingId) api.close();
  }, [pathname, api]);

  // the page itself goes away (a full load, closing the tab): the small window goes too; a page
  // brought back from the browser's back/forward cache must not think it is still open
  useEffect(() => {
    const hide = () => {
      if (now.current?.place === "pip") api.putBack();
    };
    const show = (e: PageTransitionEvent) => {
      if (e.persisted && now.current?.place === "pip" && (!pip.current || pip.current.closed)) api.putBack();
    };
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", show);
    return () => {
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", show);
      api.close();
    };
  }, [api]);

  const value = useMemo(() => ({ api, active }), [api, active]);

  const popout: Popout | undefined = active
    ? { place: active.place, toggle: active.place === "page" ? api.popOut : api.putBack, big, resize: api.toggleBig, focus }
    : undefined;

  return (
    <Context.Provider value={value}>
      {children}
      {active &&
        host.current &&
        createPortal(
          <DrawingPanel
            key={active.drawingId}
            drawingId={active.drawingId}
            popout={popout}
            onClose={() => {
              // the panel's ✕ and Escape: popped out, they put it back; in the page, the page closes it
              const cur = now.current;
              if (cur && cur.place !== "page") return api.putBack();
              const page = pageClose.current;
              if (cur && page && page.drawingId === cur.drawingId) page.close();
              else api.close();
            }}
          />,
          host.current,
        )}
      <div ref={park} hidden />
      {active?.place === "float" && rect && <Floating rect={rect} setRect={setRect} host={host.current} />}
    </Context.Provider>
  );
}

/**
 * For Verify and Part model: whether this drawing is popped out, and how to bring it back or close
 * it. `onClose` is the page's own "close the drawing" (the panel's ✕ and Escape in the page).
 */
export function useDrawingWindow(drawingId: string, onClose: () => void) {
  const ctx = useContext(Context);
  const latest = useRef(onClose);
  latest.current = onClose;
  const register = ctx?.api.register;
  useEffect(() => register?.(drawingId, () => latest.current()), [register, drawingId]);
  const active = ctx?.active;
  return {
    out: !!active && active.drawingId === drawingId && active.place !== "page",
    putBack: () => ctx?.api.putBack(),
    close: () => ctx?.api.close(),
  };
}

/** Closes the popped-out drawing window, if one is open (a page that turns out to be locked). */
export function useCloseDrawingWindow() {
  const ctx = useContext(Context);
  const out = !!ctx?.active && ctx.active.place !== "page";
  const close = ctx?.api.close;
  return useCallback(() => {
    if (out) close?.();
  }, [out, close]);
}

/** The drawing's place in the page: the panel is shown here while it is not popped out. */
export function DrawingSlot({ drawingId }: { drawingId: string }) {
  const ctx = useContext(Context);
  const el = useRef<HTMLDivElement>(null);
  const api = ctx?.api;
  useLayoutEffect(() => {
    const node = el.current;
    if (!api || !node) return;
    api.dock(drawingId, node);
    return () => api.undock(node);
  }, [api, drawingId]);
  // as tall as the panel inside wants, up to the page's maximum (the panel shrinks to fit it)
  return <div ref={el} className="flex min-h-0 flex-col" />;
}

/** The small window gets the page's styles (as text: it then needs nothing from the network),
 *  its fonts, its dark page classes and its full height. */
function prepare(w: Window) {
  const doc = w.document;
  let fontsShared = true;
  document.fonts.forEach((face) => {
    try {
      doc.fonts.add(face);
    } catch {
      fontsShared = false;
    }
  });
  for (const sheet of Array.from(document.styleSheets)) {
    try {
      const style = doc.createElement("style");
      style.textContent = Array.from(sheet.cssRules)
        .filter((rule) => !(fontsShared && rule instanceof CSSFontFaceRule))
        .map((rule) => rule.cssText)
        .join("\n");
      doc.head.append(style);
    } catch {
      // a style sheet from another site can't be read: link it instead
      if (sheet.href) {
        const link = doc.createElement("link");
        link.rel = "stylesheet";
        link.href = sheet.href;
        doc.head.append(link);
      }
    }
  }
  doc.title = "Drawing";
  doc.documentElement.lang = document.documentElement.lang;
  doc.body.className = `${document.body.className} dark-page h-[var(--full-h)] overflow-hidden`;
}

/**
 * Bigger / Smaller for the small window, from a click inside it. Browsers limit how big a page
 * may make it (Chrome and Edge: about a quarter of the screen's area), and asking for more than
 * that can come out shorter than before; so "Bigger" asks for 980 x 760 scaled down to that
 * limit. `done(big)` gets what really happened: the button says "Smaller" only once the window
 * did get bigger (a browser may also refuse). Any size by hand still works.
 */
function resizePip(w: Window, toBig: boolean, done: (big: boolean) => void) {
  const dw = w.outerWidth - w.innerWidth;
  const dh = w.outerHeight - w.innerHeight;
  const before = { w: w.innerWidth, h: w.innerHeight };
  let outer = toBig ? { w: BIG.w + dw, h: BIG.h + dh } : { w: SMALL.w + dw, h: SMALL.h + dh };
  if (toBig) {
    const k = Math.min(1, Math.sqrt((w.screen.width * w.screen.height) / 4 / (outer.w * outer.h)));
    outer = { w: Math.floor(outer.w * k), h: Math.floor(outer.h * k) };
  }
  w.resizeTo(outer.w, outer.h);
  if (!toBig) return done(false);
  // the size arrives with resize events (none if refused): look once they have stopped
  const finish = () => {
    w.removeEventListener("resize", settle);
    const grew = w.innerWidth >= before.w && w.innerHeight >= before.h && (w.innerWidth > before.w || w.innerHeight > before.h);
    done(grew);
  };
  let timer = w.setTimeout(finish, 1000);
  const settle = () => {
    w.clearTimeout(timer);
    timer = w.setTimeout(finish, 150);
  };
  w.addEventListener("resize", settle);
}

/** The window's size in the page's pixels (the site is drawn at --ui-scale). */
function bounds() {
  const z = document.documentElement.currentCSSZoom || 1;
  return { W: window.innerWidth / z, H: window.innerHeight / z };
}

/** Not smaller than the minimum, and inside the window. x/y Infinity: the start place, bottom right. */
function clampRect(r: Rect, { W, H }: { W: number; H: number }): Rect {
  const w = Math.max(MIN_W, Math.min(r.w, W));
  const h = Math.max(MIN_H, Math.min(r.h, H));
  const x = r.x === Infinity ? W - w - MARGIN : r.x;
  const y = r.y === Infinity ? H - h - ABOVE_ASSISTANT : r.y;
  return { w, h, x: Math.min(Math.max(0, x), Math.max(0, W - w)), y: Math.min(Math.max(0, y), Math.max(0, H - h)) };
}

function dragRect(start: Rect, mode: Edge | "move", dx: number, dy: number, b: { W: number; H: number }): Rect {
  if (mode === "move") return clampRect({ ...start, x: start.x + dx, y: start.y + dy }, b);
  let { x, y, w, h } = start;
  if (mode.includes("e")) w = Math.max(MIN_W, Math.min(w + dx, b.W - x));
  if (mode.includes("s")) h = Math.max(MIN_H, Math.min(h + dy, b.H - y));
  if (mode.includes("w")) {
    const right = x + w;
    x = Math.min(Math.max(0, x + dx), right - MIN_W);
    w = right - x;
  }
  if (mode.includes("n")) {
    const bottom = y + h;
    y = Math.min(Math.max(0, y + dy), bottom - MIN_H);
    h = bottom - y;
  }
  return { x, y, w, h };
}

const EDGES: Record<Edge, string> = {
  n: "-top-1 inset-x-3 h-2 cursor-ns-resize",
  s: "-bottom-1 inset-x-3 h-2 cursor-ns-resize",
  e: "-right-1 inset-y-3 w-2 cursor-ew-resize",
  w: "-left-1 inset-y-3 w-2 cursor-ew-resize",
  ne: "-right-1 -top-1 size-3 cursor-nesw-resize",
  nw: "-left-1 -top-1 size-3 cursor-nwse-resize",
  se: "-bottom-1 -right-1 size-3 cursor-nwse-resize",
  sw: "-bottom-1 -left-1 size-3 cursor-nesw-resize",
};

/** The floating frame, for browsers without Document Picture-in-Picture: moved by its bar,
 *  resized from every edge and corner, never smaller than 280 x 230 nor outside the window. */
function Floating({
  rect,
  setRect,
  host,
}: {
  rect: Rect;
  setRect: React.Dispatch<React.SetStateAction<Rect | null>>;
  host: HTMLDivElement | null;
}) {
  const drag = useRef<{ mode: Edge | "move"; x: number; y: number; start: Rect } | null>(null);
  const attach = useCallback((el: HTMLDivElement | null) => {
    if (el && host) el.append(host);
  }, [host]);

  useEffect(() => {
    const fit = () => setRect((r) => r && clampRect(r, bounds()));
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [setRect]);

  const handle = (mode: Edge | "move") => ({
    onPointerDown: (e: React.PointerEvent<HTMLElement>) => {
      if (e.button !== 0) return;
      e.preventDefault();
      e.currentTarget.setPointerCapture(e.pointerId);
      drag.current = { mode, x: e.clientX, y: e.clientY, start: rect };
    },
    onPointerMove: (e: React.PointerEvent<HTMLElement>) => {
      const d = drag.current;
      if (!d || d.mode !== mode) return;
      const z = e.currentTarget.currentCSSZoom || 1;
      setRect(dragRect(d.start, mode, (e.clientX - d.x) / z, (e.clientY - d.y) / z, bounds()));
    },
    onPointerUp: () => (drag.current = null),
    onPointerCancel: () => (drag.current = null),
  });

  return (
    <div
      role="dialog"
      aria-label="Drawing"
      data-drawing-float
      className="fixed z-[45] flex flex-col rounded-xl border border-line bg-surface shadow-2xl shadow-black/60 animate-fade-in"
      style={{ left: rect.x, top: rect.y, width: rect.w, height: rect.h }}
    >
      <div
        {...handle("move")}
        data-drag-bar
        title="Drag to move"
        className="flex h-7 shrink-0 cursor-move touch-none select-none items-center rounded-t-xl border-b border-line bg-canvas px-3 text-[11px] font-semibold tracking-[1.2px] text-muted"
      >
        DRAWING
      </div>
      <div ref={attach} className="min-h-0 flex-1 overflow-hidden rounded-b-xl" />
      {(Object.keys(EDGES) as Edge[]).map((edge) => (
        <div key={edge} {...handle(edge)} data-edge={edge} aria-hidden className={`absolute z-10 touch-none ${EDGES[edge]}`} />
      ))}
    </div>
  );
}

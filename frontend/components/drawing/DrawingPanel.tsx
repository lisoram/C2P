"use client";

/**
 * The uploaded drawing beside the data, to compare them: zoom, fit, drag to move, and the
 * pages of a PDF. It fills its parent, which decides where it goes. Page, zoom and position
 * stay while it is hidden.
 *
 * A PDF page arrives as a picture of the whole page. Zoomed in past that picture's detail,
 * the part on screen is asked for again, larger, and laid over it (useSharpPart).
 *
 * Keyboard, with the drawing focused: + and - zoom, 0 fits, the arrows move, Page Up and
 * Page Down turn the page. Escape anywhere in the panel closes it.
 *
 * Mouse positions and getBoundingClientRect are in window pixels; positions here are in the
 * page's, which the site's zoom (--ui-scale) makes smaller: divide by currentCSSZoom.
 *
 * "Pop out" (the button on the picture) moves this same panel into its own small window, or a
 * frame floating over the page (DrawingWindow.tsx, which renders it). It can then be in another
 * window: its ResizeObserver, timers and pixel ratio are that window's (the page's stop while
 * another tab is in front). Popped out, Escape puts it back, and Bigger / Smaller replaces ✕.
 */

import { useEffect, useRef, useState } from "react";

import { ui } from "@/components/ui/design";
import { PictureInPictureIcon } from "@/components/ui/icons";
import { ApiError } from "@/lib/api";
import { getPreview, getPreviewPage, MAX_DPI, MAX_SIDE_PX, type Preview, type Region } from "@/lib/api/preview";

const STEP = 1.25;      // one press of + or -
const PAN = 60;         // one press of an arrow, in pixels
const MAX_PIXEL = 4;    // an image can be enlarged until one of its pixels is this wide
const MAX_POINT = 12;   // a PDF, until one of its points (1/72 inch) is this wide: 900%
const POINT = 96 / 72;  // screen pixels per point at a PDF's 100%
const PAGE_WIDTH = 1600;  // the picture of a whole PDF page
const SETTLE_MS = 250;  // how long the view must rest before a sharper part is asked for
const MARGIN = 0.2;     // drawn around what is on screen, so that a small drag stays sharp

type Size = { w: number; h: number };
type View = { scale: number; x: number; y: number };

type Loaded =
  | { state: "loading" }
  | { state: "error"; message: string }
  | { state: "nothing"; message: string }
  | { state: "image"; url: string; size: Size }
  | { state: "pdf"; pages: Size[] };

/** In the page, in its own window (Document Picture-in-Picture), or floating over the page. */
export type Place = "page" | "pip" | "float";

/** The pop-out controls, from DrawingWindow. */
export type Popout = {
  place: Place;
  /** Pop out, or Put back. */
  toggle: () => void;
  /** Bigger / Smaller, while out. */
  big: boolean;
  resize: () => void;
  /** Changes each time the Pop out / Put back button should take the focus. */
  focus: number;
};

const isOut = (popout?: Popout) => !!popout && popout.place !== "page";

export default function DrawingPanel({
  drawingId,
  onClose,
  popout,
}: {
  drawingId: string;
  onClose: () => void;
  popout?: Popout;
}) {
  const [loaded, setLoaded] = useState<Loaded>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    let url: string | null = null;
    setLoaded({ state: "loading" });
    (async () => {
      const preview: Preview = await getPreview(drawingId);
      if (preview.kind === "none")
        return { state: "nothing", message: `There is no preview for ${preview.file_type.toUpperCase()} files.` } as const;
      const pages = preview.pages.map((p) => ({ w: p.width, h: p.height }));
      if (preview.kind === "pdf")
        return pages.length
          ? ({ state: "pdf", pages } as const)
          : ({ state: "nothing", message: "This PDF has no pages." } as const);
      const blob = await getPreviewPage(drawingId, 1);
      if (!live) return null;
      url = URL.createObjectURL(blob);
      return { state: "image", url, size: pages[0] } as const;
    })()
      .then((next) => live && next && setLoaded(next))
      .catch((err: ApiError) => live && setLoaded({ state: "error", message: err.message }));
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [drawingId, attempt]);

  return (
    <section
      aria-label="Uploaded drawing"
      onKeyDown={(e) => {
        if (e.key !== "Escape") return;
        e.stopPropagation();
        onClose();
      }}
      // popped out, the window or frame is the card
      className={`flex h-full min-h-0 flex-col overflow-hidden ${isOut(popout) ? "bg-surface" : `${ui.card} animate-panel-in`}`}
    >
      {loaded.state === "image" ? (
        <Viewer url={loaded.url} size={loaded.size} onClose={onClose} popout={popout} />
      ) : loaded.state === "pdf" ? (
        <Pdf drawingId={drawingId} pages={loaded.pages} onClose={onClose} popout={popout} />
      ) : (
        // nothing to look at (no preview, loading, an error): no Pop out button
        <>
          <Bar onClose={onClose} popout={popout} />
          <div
            className={`flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center text-sm text-muted ${
              isOut(popout) ? "" : "min-h-[16rem]"
            }`}
          >
            <p role={loaded.state === "error" ? "alert" : "status"}>
              {loaded.state === "loading" ? "Loading the drawing…" : loaded.message}
            </p>
            {loaded.state === "error" && (
              <button onClick={() => setAttempt((n) => n + 1)} className={ui.small}>
                Try again
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}

/** The panel's top row: the controls (if any) and Close; popped out, Bigger / Smaller instead. */
function Bar({ children, onClose, popout }: { children?: React.ReactNode; onClose: () => void; popout?: Popout }) {
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2">
      {children ?? <h2 className={ui.cardTitle}>Drawing</h2>}
      {popout && isOut(popout) ? (
        <button
          onClick={popout.resize}
          title={popout.big ? "Back to the small size" : "Make it bigger (the browser may limit how big)"}
          className={`ml-auto ${ui.small}`}
        >
          {popout.big ? "Smaller" : "Bigger"}
        </button>
      ) : (
        <button onClick={onClose} aria-label="Close the drawing" title="Close (Escape)" className={`ml-auto ${ui.small}`}>
          ✕
        </button>
      )}
    </div>
  );
}

/** The pages of a PDF, one at a time. */
function Pdf({ drawingId, pages, onClose, popout }: { drawingId: string; pages: Size[]; onClose: () => void; popout?: Popout }) {
  const [page, setPage] = useState(1);
  const [picture, setPicture] = useState<{ page: number; url?: string; error?: string } | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const stop = new AbortController();
    let url: string | undefined;
    getPreviewPage(drawingId, page, { width: PAGE_WIDTH, signal: stop.signal })
      .then((blob) => {
        if (stop.signal.aborted) return;
        url = URL.createObjectURL(blob);
        setPicture({ page, url });
      })
      .catch((err: ApiError) => !stop.signal.aborted && setPicture({ page, error: err.message }));
    return () => {
      stop.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [drawingId, page, attempt]);

  const turn = (by: number) => setPage((n) => Math.min(pages.length, Math.max(1, n + by)));
  const current = picture?.page === page ? picture : null; // not the page just left

  return (
    <Viewer
      url={current?.url ?? null}
      size={pages[page - 1]}
      page={page}
      onClose={onClose}
      popout={popout}
      pdf={{
        sharpen: (region, width, signal) => getPreviewPage(drawingId, page, { region, width, signal }),
        turn,
        message: current?.error,
        retry: () => {
          setPicture(null);
          setAttempt((n) => n + 1);
        },
      }}
      pager={
        pages.length > 1 && (
          <div className="flex items-center gap-1.5">
            <button onClick={() => turn(-1)} disabled={page === 1} aria-label="Previous page" title="Previous page (Page Up)" className={ui.small}>
              ‹
            </button>
            <span role="status" className="whitespace-nowrap text-xs tabular-nums text-muted">
              <span className="sr-only">Page </span>
              {page} / {pages.length}
            </span>
            <button onClick={() => turn(1)} disabled={page === pages.length} aria-label="Next page" title="Next page (Page Down)" className={ui.small}>
              ›
            </button>
          </div>
        )
      }
    />
  );
}

type Sharpen = (region: Region, width: number, signal: AbortSignal) => Promise<Blob>;

type Part = { page: number; url: string; region: Region; detail: number };

/**
 * A sharper picture of the part of a PDF page that is on screen, once the view has rested
 * and only if the whole page's picture is too coarse for it. `detail` counts pixels per
 * point. The last part stays until the next arrives: it is placed on the page, so it moves
 * and zooms with it.
 */
function useSharpPart(
  sharpen: Sharpen | undefined,
  {
    page,
    view,
    area,
    size,
    base,
    box,
    where,
  }: { page: number; view: View; area: Size | null; size: Size; base: number; box: React.RefObject<HTMLDivElement | null>; where: Place },
) {
  const [part, setPart] = useState<Part | null>(null);
  const [failed, setFailed] = useState(false);
  const ask = useRef(sharpen);
  ask.current = sharpen;
  const wanted = !!sharpen;

  useEffect(() => () => {
    if (part) URL.revokeObjectURL(part.url);
  }, [part]);

  useEffect(() => {
    setFailed(false);
    if (!wanted || !area || !base) return;
    // the window the drawing is in (its own, when popped out): its pixel ratio and its timers,
    // which keep running while the page's tab is behind another
    const win = box.current?.ownerDocument.defaultView ?? window;
    // screen pixels per page pixel: the browser's, times the site's own zoom (--ui-scale)
    const dpr = (win.devicePixelRatio || 1) * (box.current?.currentCSSZoom || 1);
    const need = Math.min(view.scale * dpr, MAX_DPI / 72);
    if (need <= (base / size.w) * 1.05) return; // the whole page's picture is fine

    // what is on screen, as fractions of the page
    const w = size.w * view.scale;
    const h = size.h * view.scale;
    const left = Math.max(0, -view.x / w);
    const top = Math.max(0, -view.y / h);
    const right = Math.min(1, (area.w - view.x) / w);
    const bottom = Math.min(1, (area.h - view.y) / h);
    const x = Math.max(0, left - (right - left) * MARGIN);
    const y = Math.max(0, top - (bottom - top) * MARGIN);
    const region = {
      x: Math.min(x, 0.995),
      y: Math.min(y, 0.995),
      w: Math.max(0.005, Math.min(1, right + (right - left) * MARGIN) - x),
      h: Math.max(0.005, Math.min(1, bottom + (bottom - top) * MARGIN) - y),
    };
    const detail = Math.min(need, MAX_SIDE_PX / (region.w * size.w), MAX_SIDE_PX / (region.h * size.h));
    const held = part?.page === page ? part : null;
    if (
      held && held.detail >= detail * 0.95 &&
      held.region.x <= left && held.region.y <= top &&
      held.region.x + held.region.w >= right - 1e-6 && held.region.y + held.region.h >= bottom - 1e-6
    )
      return;

    const stop = new AbortController();
    const wait = win.setTimeout(() => {
      const width = Math.min(MAX_SIDE_PX, Math.max(50, Math.round(region.w * size.w * detail)));
      ask.current!(region, width, stop.signal)
        .then((blob) => {
          if (!stop.signal.aborted) setPart({ page, url: URL.createObjectURL(blob), region, detail });
        })
        .catch(() => !stop.signal.aborted && setFailed(true));
    }, SETTLE_MS);
    return () => {
      win.clearTimeout(wait);
      stop.abort();
    };
  }, [wanted, page, view.scale, view.x, view.y, area, size, base, part, box, where]);

  return { part: part?.page === page ? part : null, failed };
}

/** One picture to zoom and move: an image, or a page of a PDF. `size` is in the picture's own
 *  units (pixels, or points), and `view.scale` is screen pixels per unit. */
function Viewer({
  url,
  size,
  page = 1,
  pdf,
  pager,
  onClose,
  popout,
}: {
  url: string | null; // null: still coming
  size: Size;
  page?: number;
  pdf?: { sharpen: Sharpen; turn: (by: number) => void; message?: string; retry: () => void };
  pager?: React.ReactNode;
  onClose: () => void;
  popout?: Popout;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [area, setArea] = useState<Size | null>(null);
  const [chosen, setChosen] = useState<View | null>(null); // null: fitted to the panel
  const drag = useRef<{ x: number; y: number } | null>(null);
  const [base, setBase] = useState(0); // the whole picture's width in pixels
  const popButton = useRef<HTMLButtonElement>(null);
  const where = popout?.place ?? "page";
  const out = isOut(popout);

  // a new page starts fitted
  useEffect(() => {
    setChosen(null);
    setBase(0);
  }, [page]);

  // watched from the window it is in: moved into the small window, a new watcher there
  useEffect(() => {
    const el = box.current!;
    const view = el.ownerDocument.defaultView ?? window;
    const watch = new view.ResizeObserver(() => {
      // hidden behind the other tab, it measures nothing: keep what it was
      if (el.clientWidth && el.clientHeight) setArea({ w: el.clientWidth, h: el.clientHeight });
    });
    watch.observe(el);
    return () => watch.disconnect();
  }, [where]);

  // after popping out or putting back, the button (now "Put back" / "Pop out") takes the focus;
  // only for a request made while this picture is on screen, not an old one when it next opens
  const focusAsked = popout?.focus ?? 0;
  const focusSeen = useRef(focusAsked);
  useEffect(() => {
    if (focusAsked === focusSeen.current) return;
    focusSeen.current = focusAsked;
    popButton.current?.focus();
  }, [focusAsked]);

  const fit = area ? Math.min(area.w / size.w, area.h / size.h) : 1;
  const max = Math.max(pdf ? MAX_POINT : MAX_PIXEL, fit * 8);

  /** Keeps the drawing in the panel: no gap at an edge it could fill. Smaller than the
   *  panel, it is centred sideways and stays at the top, where it is seen first. */
  function place(v: View): View {
    if (!area) return v;
    const w = size.w * v.scale;
    const h = size.h * v.scale;
    return {
      scale: v.scale,
      x: w <= area.w ? (area.w - w) / 2 : Math.min(0, Math.max(area.w - w, v.x)),
      y: h <= area.h ? 0 : Math.min(0, Math.max(area.h - h, v.y)),
    };
  }

  const view = place(chosen ?? { scale: fit, x: 0, y: 0 });
  const { part, failed } = useSharpPart(pdf?.sharpen, { page, view, area, size, base, box, where });

  /** Zoom by `factor`, keeping the point (px, py) of the panel where it is. */
  function zoom(factor: number, px = (area?.w ?? 0) / 2, py = (area?.h ?? 0) / 2) {
    setChosen((old) => {
      const v = place(old ?? { scale: fit, x: 0, y: 0 });
      const scale = Math.min(max, Math.max(fit, v.scale * factor));
      if (scale <= fit) return null;
      const k = scale / v.scale;
      return place({ scale, x: px - (px - v.x) * k, y: py - (py - v.y) * k });
    });
  }

  function move(dx: number, dy: number) {
    setChosen((old) => (old ? place({ scale: old.scale, x: old.x + dx, y: old.y + dy }) : old));
  }

  // the wheel zooms the drawing instead of scrolling the page; React's own listener can't stop that
  const wheel = useRef<(e: WheelEvent) => void>(() => undefined);
  wheel.current = (e) => {
    e.preventDefault();
    const rect = box.current!.getBoundingClientRect();
    const z = box.current!.currentCSSZoom || 1;
    zoom(Math.exp((-e.deltaY / z) * 0.002), (e.clientX - rect.left) / z, (e.clientY - rect.top) / z);
  };
  useEffect(() => {
    const el = box.current!;
    const on = (e: WheelEvent) => wheel.current(e);
    el.addEventListener("wheel", on, { passive: false });
    return () => el.removeEventListener("wheel", on);
  }, []);

  function key(e: React.KeyboardEvent) {
    if (e.ctrlKey || e.metaKey || e.altKey) return; // the browser's own zoom
    const actions: Record<string, () => void> = {
      "+": () => zoom(STEP),
      "=": () => zoom(STEP),
      "-": () => zoom(1 / STEP),
      "0": () => setChosen(null),
      ArrowLeft: () => move(PAN, 0),
      ArrowRight: () => move(-PAN, 0),
      ArrowUp: () => move(0, PAN),
      ArrowDown: () => move(0, -PAN),
    };
    if (pdf) Object.assign(actions, { PageUp: () => pdf.turn(-1), PageDown: () => pdf.turn(1) });
    const action = actions[e.key];
    if (!action) return;
    e.preventDefault();
    action();
  }

  const release = () => (drag.current = null);

  return (
    <>
      <Bar onClose={onClose} popout={popout}>
        <button onClick={() => zoom(1 / STEP)} disabled={view.scale <= fit} aria-label="Zoom out" title="Zoom out (-)" className={ui.small}>
          −
        </button>
        <button onClick={() => zoom(STEP)} disabled={view.scale >= max} aria-label="Zoom in" title="Zoom in (+)" className={ui.small}>
          +
        </button>
        <button onClick={() => setChosen(null)} title="Fit to the panel (0)" className={ui.small}>
          Fit
        </button>
        <span className="text-xs tabular-nums text-muted" title="100% is the drawing's own size">
          {Math.round((view.scale / (pdf ? POINT : 1)) * 100)}%
        </span>
        {pager}
      </Bar>
      <div
        ref={box}
        tabIndex={0}
        role="group"
        aria-label={`Drawing. Plus and minus zoom, zero fits, the arrow keys move${pdf ? ", Page Up and Page Down turn the page" : ""}.`}
        onKeyDown={key}
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          drag.current = { x: e.clientX, y: e.clientY };
        }}
        onPointerMove={(e) => {
          if (!drag.current) return;
          const z = e.currentTarget.currentCSSZoom || 1;
          move((e.clientX - drag.current.x) / z, (e.clientY - drag.current.y) / z);
          drag.current = { x: e.clientX, y: e.clientY };
        }}
        onPointerUp={release}
        onPointerCancel={release}
        onLostPointerCapture={release}
        // in the page, as tall as the drawing at the panel's width (the page sets a maximum, and
        // then it shrinks); popped out, it fills its window
        style={out ? undefined : { aspectRatio: `${size.w} / ${size.h}` }}
        className={`relative min-h-0 ${out ? "flex-1" : "flex-initial"} touch-none select-none overflow-hidden bg-canvas focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-light ${
          chosen ? "cursor-grab active:cursor-grabbing" : ""
        }`}
      >
        {/* sized, not scaled with a transform, so the browser draws it from the full picture */}
        {url && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            key={url}
            src={url}
            alt="The uploaded drawing"
            draggable={false}
            onLoad={(e) => setBase(e.currentTarget.naturalWidth)}
            className="absolute max-w-none"
            style={{
              left: view.x,
              top: view.y,
              width: size.w * view.scale,
              height: size.h * view.scale,
              visibility: area ? "visible" : "hidden",
            }}
          />
        )}
        {url && part && (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={part.url}
            alt=""
            data-sharp
            draggable={false}
            className="absolute max-w-none"
            style={{
              left: view.x + part.region.x * size.w * view.scale,
              top: view.y + part.region.y * size.h * view.scale,
              width: part.region.w * size.w * view.scale,
              height: part.region.h * size.h * view.scale,
            }}
          />
        )}
        {!url && (
          <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center text-sm text-muted">
            <p role={pdf?.message ? "alert" : "status"}>{pdf?.message ?? "Loading the page…"}</p>
            {pdf?.message && (
              <button onClick={pdf.retry} className={ui.small}>
                Try again
              </button>
            )}
          </div>
        )}
        {failed && (
          <p role="alert" className="absolute inset-x-2 bottom-2 rounded-md border border-line bg-surface px-2 py-1 text-xs text-caution">
            This part could not be sharpened. Move or zoom to try again.
          </p>
        )}
        {popout && (
          // on the picture, so the wheel still zooms over it; a press on it starts no drag
          <button
            ref={popButton}
            type="button"
            onClick={popout.toggle}
            onPointerDown={(e) => e.stopPropagation()}
            aria-label={out ? "Put back" : "Pop out"}
            title={out ? "Put back" : "Pop out"}
            className="absolute right-2 top-2 z-10 flex size-[42px] items-center justify-center rounded-lg bg-black/60 text-ink transition-colors duration-200 ease-out hover:bg-black/80 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light"
          >
            <PictureInPictureIcon className="text-[20px]" />
          </button>
        )}
      </div>
    </>
  );
}

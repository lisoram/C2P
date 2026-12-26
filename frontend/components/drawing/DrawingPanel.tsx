"use client";

/**
 * The uploaded drawing beside the data, to compare them: zoom, fit, drag to move. It fills
 * its parent, which decides where it goes. Zoom and position stay while it is hidden.
 *
 * Keyboard, with the drawing focused: + and - zoom, 0 fits, the arrows move. Escape anywhere
 * in the panel closes it.
 */

import { useEffect, useRef, useState } from "react";

import { ui } from "@/components/ui/design";
import { ApiError } from "@/lib/api";
import { getPreview, getPreviewPage, type Preview } from "@/lib/api/preview";

const STEP = 1.25;      // one press of + or -
const PAN = 60;         // one press of an arrow, in pixels
const MAX_PIXEL = 4;    // an image can be enlarged until one of its pixels is this wide

type Size = { w: number; h: number };
type View = { scale: number; x: number; y: number };

type Loaded =
  | { state: "loading" }
  | { state: "error"; message: string }
  | { state: "nothing"; message: string }
  | { state: "image"; url: string; size: Size };

export default function DrawingPanel({ drawingId, onClose }: { drawingId: string; onClose: () => void }) {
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
      if (preview.kind === "pdf")
        return { state: "nothing", message: "The preview for PDF files is not built yet." } as const;
      const blob = await getPreviewPage(drawingId, 1);
      if (!live) return null;
      url = URL.createObjectURL(blob);
      const { width, height } = preview.pages[0];
      return { state: "image", url, size: { w: width, h: height } } as const;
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
      className={`flex h-full min-h-0 flex-col overflow-hidden ${ui.card} animate-panel-in`}
    >
      {loaded.state === "image" ? (
        <Viewer url={loaded.url} size={loaded.size} onClose={onClose} />
      ) : (
        <>
          <Bar onClose={onClose} />
          <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center text-sm text-muted">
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

/** The panel's top row: the controls (if any) and Close. */
function Bar({ children, onClose }: { children?: React.ReactNode; onClose: () => void }) {
  return (
    <div className="flex items-center gap-2 border-b border-line px-3 py-2">
      {children ?? <h2 className={ui.cardTitle}>Drawing</h2>}
      <button onClick={onClose} aria-label="Close the drawing" title="Close (Escape)" className={`ml-auto ${ui.small}`}>
        ✕
      </button>
    </div>
  );
}

function Viewer({ url, size, onClose }: { url: string; size: Size; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [area, setArea] = useState<Size | null>(null);
  const [chosen, setChosen] = useState<View | null>(null); // null: fitted to the panel
  const drag = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => {
    const el = box.current!;
    const watch = new ResizeObserver(() => {
      // hidden behind the other tab, it measures nothing: keep what it was
      if (el.clientWidth && el.clientHeight) setArea({ w: el.clientWidth, h: el.clientHeight });
    });
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  const fit = area ? Math.min(area.w / size.w, area.h / size.h) : 1;
  const max = Math.max(MAX_PIXEL, fit * 8);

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
    zoom(Math.exp(-e.deltaY * 0.002), e.clientX - rect.left, e.clientY - rect.top);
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
    const action = actions[e.key];
    if (!action) return;
    e.preventDefault();
    action();
  }

  const release = () => (drag.current = null);

  return (
    <>
      <Bar onClose={onClose}>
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
          {Math.round(view.scale * 100)}%
        </span>
      </Bar>
      <div
        ref={box}
        tabIndex={0}
        role="group"
        aria-label="Drawing. Plus and minus zoom, zero fits, the arrow keys move."
        onKeyDown={key}
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          drag.current = { x: e.clientX, y: e.clientY };
        }}
        onPointerMove={(e) => {
          if (!drag.current) return;
          move(e.clientX - drag.current.x, e.clientY - drag.current.y);
          drag.current = { x: e.clientX, y: e.clientY };
        }}
        onPointerUp={release}
        onPointerCancel={release}
        onLostPointerCapture={release}
        className={`relative min-h-0 flex-1 touch-none select-none overflow-hidden bg-canvas focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent-light ${
          chosen ? "cursor-grab active:cursor-grabbing" : ""
        }`}
      >
        {/* sized, not scaled with a transform, so the browser draws it from the full picture */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={url}
          alt="The uploaded drawing"
          draggable={false}
          className="absolute max-w-none"
          style={{
            left: view.x,
            top: view.y,
            width: size.w * view.scale,
            height: size.h * view.scale,
            visibility: area ? "visible" : "hidden",
          }}
        />
      </div>
    </>
  );
}

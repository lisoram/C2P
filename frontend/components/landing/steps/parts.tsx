/**
 * The pieces the small app window is made of. The window is drawn at a fixed size and scaled to
 * fit, so everything sits at plain px positions and a pointer or a value can travel between them.
 * The narrow window is for phones: no side bar and fewer columns.
 */

import type { CSSProperties, ReactNode } from "react";

import { ease, mix, progress } from "../hero/timeline";
import { FILE, STEPS } from "./content";

export type Box = { x: number; y: number; w: number; h: number };
export type Point = { x: number; y: number };
/** What every page gets: how far its story has gone (0 to 1), and which window it is in. */
export type PageProps = { p: number; narrow: boolean };

export const WINDOW = { wide: { width: 920, height: 600 }, narrow: { width: 380, height: 560 } };
/** The page's edges inside the window. */
export const EDGE = { wide: { left: 88, right: 904 }, narrow: { left: 14, right: 366 } };

export const at = ({ x, y, w, h }: Box): CSSProperties => ({ left: x, top: y, width: w, height: h });
export const middle = (box: Box): Point => ({ x: box.x + box.w * 0.6, y: box.y + box.h * 0.58 });
/** 0, up to 1 and back to 0: a button being pressed. */
export const press = (when: number, p: number) => progress(when - 0.02, when, p) * (1 - progress(when + 0.015, when + 0.05, p));

const SIDE = ["upload", "verify", "part-model", "shop-setup", "process-plan", "report"];

/** The app around a page: floating top bar, floating side bar. `step`: 0 for Upload. */
export function AppFrame({ step, narrow, children }: { step: number; narrow: boolean; children: ReactNode }) {
  const size = narrow ? WINDOW.narrow : WINDOW.wide;
  return (
    <div aria-hidden className="relative select-none overflow-hidden rounded-[20px] border border-line bg-canvas font-sans text-[13px] leading-[1.35] text-ink shadow-glow-card" style={size}>
      {children}
      <div className="absolute inset-x-3 top-3 flex h-10 items-center gap-2 rounded-full border border-bar-line bg-bar pl-3 pr-1.5 shadow-bar">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/rocetri/rocetri-symbol.svg" width={26} height={26} alt="" />
        <span className="font-display text-[15px] font-bold">Rocetri</span>
        <span className="ml-2 truncate text-[11px] text-bar-soft">{narrow ? FILE : `Projects / Pump assembly / ${FILE} / ${STEPS[step].page}`}</span>
        <span className="ml-auto size-7 rounded-full border border-bar-line bg-bar-avatar" />
      </div>
      {!narrow && (
        <div className="absolute left-3 top-[76px] flex w-[56px] flex-col gap-1.5 rounded-[28px] border border-bar-line bg-bar p-2 shadow-bar">
          <Icon src="/rocetri/projects.svg" />
          <span className="mx-1.5 h-px bg-bar-line" />
          {SIDE.map((icon, i) => (
            <Icon key={icon} src={`/rocetri/step-${icon}.svg`} here={i === step} locked={i > step} />
          ))}
        </div>
      )}
    </div>
  );
}

function Icon({ src, here = false, locked = false }: { src: string; here?: boolean; locked?: boolean }) {
  return (
    <span className={`flex size-[38px] items-center justify-center rounded-[13px] ${here ? "bg-accent" : ""} ${locked ? "opacity-35" : ""}`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} width={18} height={18} alt="" />
    </span>
  );
}

export function PageTitle({ narrow, title, text }: { narrow: boolean; title: string; text: string }) {
  return (
    <div className="absolute" style={{ left: narrow ? EDGE.narrow.left : EDGE.wide.left, top: narrow ? 64 : 72 }}>
      <p className={`font-display font-bold leading-tight ${narrow ? "text-[21px]" : "text-[27px]"}`}>{title}</p>
      {!narrow && <p className="mt-0.5 text-[12.5px] text-muted">{text}</p>}
    </div>
  );
}

type ButtonProps = { box: Box; on?: number; pressed?: number; quiet?: boolean; children: ReactNode };

/** `on`: 0 when it cannot be used yet, 1 when it can. */
export function Button({ box, on = 1, pressed = 0, quiet = false, children }: ButtonProps) {
  return (
    <div
      className={`absolute flex items-center justify-center whitespace-nowrap rounded-lg text-[13px] font-semibold ${quiet ? "border border-line bg-surface" : "bg-accent"}`}
      style={{ ...at(box), opacity: mix(0.35, 1, on), transform: `scale(${1 - pressed * 0.07})`, filter: pressed ? `brightness(${1 + pressed * 0.35})` : undefined }}
    >
      {children}
    </div>
  );
}

/** A card that rises into place; `shown` 0 to 1. */
export function Card({ box, shown = 1, className = "", children }: { box: Box; shown?: number; className?: string; children?: ReactNode }) {
  return (
    <div className={`absolute overflow-hidden rounded-xl border border-line bg-surface ${className}`} style={{ ...at(box), opacity: shown, transform: `translateY(${(1 - shown) * 24}px)` }}>
      {children}
    </div>
  );
}

/** Columns of a table: name, and x from the card's left edge. */
export type Column = readonly [name: string, x: number];
export const TITLE_ROW = 34;
export const HEAD_ROW = 25;

export function TableHead({ title, columns }: { title: string; columns: readonly Column[] }) {
  return (
    <>
      <p className="flex items-center whitespace-nowrap px-3.5 font-semibold" style={{ height: TITLE_ROW }}>
        {title}
      </p>
      <div className="relative border-y border-line text-[11px] text-muted" style={{ height: HEAD_ROW }}>
        {columns.map(([name, x]) => (
          <Cell key={name} x={x}>
            {name}
          </Cell>
        ))}
      </div>
    </>
  );
}

export function Row({ height, tone, children }: { height: number; tone?: string; children: ReactNode }) {
  return (
    <div className="relative border-b border-line last:border-b-0" style={{ height, backgroundColor: tone }}>
      {children}
    </div>
  );
}

export function Cell({ x, shown = 1, children }: { x: number; shown?: number; children: ReactNode }) {
  return (
    <span className="absolute top-1/2 -translate-y-1/2 whitespace-nowrap" style={{ left: x, opacity: shown }}>
      {children}
    </span>
  );
}

export function Pill({ tone, children }: { tone: "caution" | "ok" | "plain"; children: ReactNode }) {
  const tones = { caution: "border-caution/60 text-caution", ok: "border-ok/50 text-ok", plain: "border-line text-ink" };
  return <span className={`inline-block whitespace-nowrap rounded-full border px-2 py-px text-[11.5px] ${tones[tone]}`}>{children}</span>;
}

export function Warning() {
  return (
    <svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round" className="shrink-0 text-caution">
      <path d="M8 2.2 14.6 13.6H1.4zM8 6.6v3M8 11.6v.1" />
    </svg>
  );
}

/** Stops of the pointer: when it is there, and where. It moves softly from each to the next. */
export type Stop = readonly [when: number, place: Point];

export function Pointer({ p, stops, gone = 1 }: { p: number; stops: readonly Stop[]; gone?: number }) {
  const first = stops[0][0];
  const alpha = ease(first - 0.03, first, p) * (1 - ease(gone, gone + 0.04, p));
  if (alpha <= 0) return null;
  let here = stops[0][1];
  for (let i = 1; i < stops.length; i++) {
    // It leaves late and travels for at most a tenth of the page's time.
    const [when, place] = stops[i];
    const k = ease(Math.max(stops[i - 1][0] + 0.02, when - 0.1), when, p);
    here = { x: mix(here.x, place.x, k), y: mix(here.y, place.y, k) };
  }
  return (
    <svg width="22" height="26" viewBox="0 0 22 26" className="absolute left-0 top-0 z-20 drop-shadow-lg" style={{ opacity: alpha, transform: `translate(${here.x}px,${here.y}px)` }}>
      <path d="M2 2v18.5l5-4.6 3.3 7.6 3.6-1.6-3.3-7.4h6.8z" fill="#f2f0f7" stroke="#14131a" strokeWidth="1.6" strokeLinejoin="round" />
    </svg>
  );
}

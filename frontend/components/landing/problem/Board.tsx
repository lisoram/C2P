/** What stays on the pin board while the cards pass: spare pins, and the heading on a sticky note. */

import type { ReactNode } from "react";

const INK = "#24222b";
const COLOURS = { red: "#dc2626", dark: "#4b4955", pale: "#f0a9a6" };
type Colour = keyof typeof COLOURS;

/** A push pin, its needle's end at 0, 0. */
export const PushPin = ({ colour = "red", turn = 0, x = 0, y = 0 }: { colour?: Colour | "white"; turn?: number; x?: number; y?: number }) => (
  <g transform={`translate(${x} ${y}) rotate(${turn})`} stroke={INK} strokeWidth="2.2" strokeLinejoin="round" strokeLinecap="round" fill={colour === "white" ? "#fffdfa" : COLOURS[colour]}>
    <path d="M0 0V-13" fill="none" />
    <path d="M-11-13Q0-8 11-13L9-19Q0-15-9-19Z" />
    <path d="M-6-18L-5-32H5L6-18Q0-15-6-18Z" />
    <path d="M-10-36Q-10-41 0-41T10-36Q10-31 0-31T-10-36Z" />
    <path d="M-2-27V-21" fill="none" stroke="#fff" strokeWidth="2" opacity="0.7" />
  </g>
);
/** A drawing pin seen from above. */
const FlatPin = ({ x, y, colour }: { x: number; y: number; colour: Colour }) => (
  <g transform={`translate(${x} ${y})`} stroke={INK} strokeWidth="2.2" fill={COLOURS[colour]}>
    <ellipse rx="10" ry="8.5" />
    <path d="M-4-3Q-1-6 3-4" fill="none" stroke="#fff" strokeWidth="2" opacity="0.7" strokeLinecap="round" />
  </g>
);

/** Spare pins, left in the board where the resting cards don't cover them: between the two, and along the edges. */
const PUSHED: [left: string, top: string, turn: number, colour: Colour][] = [
  ["45.5%", "61%", -26, "dark"],
  ["54.5%", "66%", 38, "red"],
  ["44.8%", "87%", 20, "pale"],
  ["55.4%", "91%", -30, "dark"],
];
const FLAT: [left: string, top: string, colour: Colour][] = [
  ["5%", "6.5%", "red"], ["13%", "5%", "dark"], ["32%", "7%", "pale"], ["66%", "5.5%", "dark"], ["86%", "7%", "pale"], ["95%", "5%", "red"],
  ["51.5%", "62%", "pale"], ["47.5%", "76%", "red"], ["8%", "96%", "pale"], ["30%", "95.5%", "red"], ["71%", "96%", "dark"], ["93%", "95.5%", "pale"],
];

export default function Board() {
  const pin = { width: 2, height: 2, className: "absolute overflow-visible" };
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 hidden lg:block">
      {FLAT.map(([left, top, colour]) => (
        <svg key={left} {...pin} style={{ left, top }}><FlatPin x={0} y={0} colour={colour} /></svg>
      ))}
      {PUSHED.map(([left, top, turn, colour]) => (
        <svg key={left} {...pin} style={{ left, top }}><PushPin turn={turn} colour={colour} /></svg>
      ))}
    </div>
  );
}

/** The section's heading, on a sticky note pinned to the top of the board. */
export function StickyNote({ children }: { children: ReactNode }) {
  return (
    <div className="relative rotate-[-2deg] drop-shadow-[0_8px_8px_#2b1b1f40]">
      <div className="border-2 border-nav-ink bg-[#ffd3cf] px-7 pb-5 pt-7 lg:w-[196px] lg:px-0 lg:pb-8 lg:pt-10 lg:text-center [clip-path:polygon(0_0,100%_0,100%_calc(100%-22px),calc(100%-22px)_100%,0_100%)]">{children}</div>
      {/* the corner that has come loose */}
      <svg aria-hidden viewBox="0 0 24 24" className="absolute bottom-0 right-0 size-6">
        <path d="M23 1L1 23L4 4Z" fill="#f3a9a4" stroke={INK} strokeWidth="2" strokeLinejoin="round" />
      </svg>
      <svg aria-hidden width="2" height="2" className="absolute left-1/2 top-[13px] overflow-visible">
        <PushPin turn={8} />
      </svg>
    </div>
  );
}

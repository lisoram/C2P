/** The drawn things of the storyboard: the engineer, papers, balloons. */

import type { ReactNode } from "react";

import { clamp, mix } from "../hero/timeline";

/** Pencil on paper: what looks like a colour is hatching from Defs. Red is the second pencil. */
export const C = {
  line: "#24222b", red: "#dc2626",
  paper: "#fffdfa", wall: "#fbf5ef", floor: "url(#hatch-light)", skin: "url(#hatch-skin)", light: "url(#hatch-light)", mid: "url(#hatch-mid)", dark: "url(#hatch-dark)", redFill: "url(#hatch-red)",
};

/** Hatching: `every` units a stroke, on `paper`. The strokes differ a little, as by hand. */
function Hatch({ id, angle, every, width, ink = C.line, paper = C.paper, cross = false }: { id: string; angle: number; every: number; width: number; ink?: string; paper?: string; cross?: boolean }) {
  const size = every * 6;
  const strokes = [0, 1, 2, 3, 4, 5].map((i) => {
    const x = (i + 0.5) * every;
    const off = [0.5, -0.8, 0.9, -0.3, 0.7, -0.6][i] * every * 0.16;
    return <path key={i} d={`M${x} 0Q${x + off * 2} 45 ${x} 90`} strokeWidth={width * [1, 0.75, 1.15, 0.9, 0.7, 1.1][i]} opacity={[0.8, 0.6, 0.9, 0.7, 0.55, 0.85][i]} />;
  });
  return (
    <pattern id={id} width={size} height={90} patternUnits="userSpaceOnUse" patternTransform={`rotate(${angle})`}>
      {paper !== "none" && <rect width={size} height={90} fill={paper} />}
      <g stroke={ink} fill="none">{strokes}</g>
      {cross && <g stroke={ink} strokeWidth={width * 0.8} opacity="0.6">{[9, 27, 45, 63, 81].map((y) => <path key={y} d={`M0 ${y}H${size}`} />)}</g>}
    </pattern>
  );
}

/** Hatchings, and the shaky hand: every line drawn twice, not quite in the same place. Three hands take turns. */
export const HANDS = 3;
export const Defs = () => (
  <defs>
    <Hatch id="hatch-skin" angle={38} every={11} width={1.5} ink="#8d7f78" paper="#fdf3ea" />
    <Hatch id="hatch-light" angle={42} every={11} width={2} ink="#8b8791" />
    <Hatch id="hatch-mid" angle={48} every={8} width={3} ink="#5a5762" />
    <Hatch id="hatch-hair" angle={70} every={5} width={3.2} ink="#2c2a33" paper="#96929c" />
    <Hatch id="hatch-dark" angle={36} every={6} width={4.6} paper="#85828c" cross />
    <Hatch id="hatch-red" angle={40} every={7} width={5} ink="#d01f1f" paper="#ec5b55" />
    <Hatch id="hatch-night" angle={-34} every={10} width={3.4} ink="#4a4753" paper="none" cross />
    {Array.from({ length: HANDS }, (_, i) => (
      <filter key={i} id={`hand-${i}`} x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
        <feTurbulence type="fractalNoise" baseFrequency="0.015" numOctaves={2} seed={3 + i * 7} result="shake" />
        <feDisplacementMap in="SourceGraphic" in2="shake" scale="6.5" xChannelSelector="R" yChannelSelector="G" result="first" />
        <feDisplacementMap in="SourceGraphic" in2="shake" scale="9" xChannelSelector="R" yChannelSelector="B" result="second" />
        <feBlend in="first" in2="second" mode="darken" />
      </filter>
    ))}
  </defs>
);

const stroke = { stroke: C.line, strokeWidth: 4, strokeLinejoin: "round", strokeLinecap: "round" } as const;

export type Mood = {
  /** 1 a big smile, 0 flat, -1 unhappy. */
  smile: number;
  /** 0 shut to 1 round. */
  open: number;
  /** Eyelids: 0 wide awake, 1 closed. */
  lids: number;
  /** Eyebrows: 1 worried (inner ends up), -1 stern, and how high. */
  worry: number;
  brow: number;
  look: [x: number, y: number];
  /** 0 neat to 1: hair on end, bags under the eyes, stubble. */
  tired: number;
};

/**
 * The engineer from the front, behind his desk: thirty years in the trade, thin on top, with a
 * moustache and a sweater vest. The operator is the same build, in a cap and overalls.
 */
export function Engineer({ mood, write = 0, tilt = 0, operator = false }: { mood: Mood; write?: number; tilt?: number; operator?: boolean }) {
  const { smile, open, lids, worry, brow, look, tired } = mood;
  const thin = { ...stroke, strokeWidth: 2.6, fill: "none" };
  const lip = 378;
  const width = 18 + smile * 12;
  const hair = operator ? C.dark : "url(#hatch-hair)";
  const mirrored = (draw: ReactNode) => [draw, <g key="right" transform="translate(1200 0) scale(-1 1)">{draw}</g>];
  return (
    <g>
      {/* body: round shoulders, a belly, shirt under a vest */}
      <path d="M424 534C420 458 474 428 552 412L648 412C726 428 780 458 776 534Z" fill={C.paper} {...stroke} />
      <path d="M556 384V416Q600 452 644 416V384Z" fill={C.skin} {...stroke} />
      <path d={operator ? "M500 534V452L532 432V474H668V432L700 452V534Z" : "M486 534C482 486 494 446 540 422L600 494L660 422C706 446 718 486 714 534Z"} fill={operator ? C.dark : C.mid} {...stroke} />
      {!operator && <path d="M600 494V534" {...thin} />}
      <path d="M550 406L600 452L574 474L532 424ZM650 406L600 452L626 474L668 424Z" fill={C.paper} {...stroke} />
      <g transform={`rotate(${tilt} 600 410)`}>
        {mirrored(<path key="ear" d="M522 300C500 290 494 318 503 334C510 348 522 346 526 340M512 312q-5 10 3 18" fill={C.skin} {...stroke} strokeWidth={3.4} />)}
        <path d="M526 262C524 204 560 184 600 184C640 184 676 204 674 262L682 322C686 372 644 402 600 402C556 402 514 372 518 322Z" fill={C.skin} {...stroke} />
        {/* second chin, cheeks, lines on the forehead */}
        <path d="M564 398Q600 424 636 398M548 344Q538 358 541 372M652 344Q662 358 659 372" {...thin} />
        <path d={`M566 ${222 - brow * 3}q34 -7 68 0M560 ${238 - brow * 4}q40 -8 80 0`} {...thin} opacity={0.45 + 0.5 * Math.max(worry, brow * 0.6, 0)} />
        <path d="M530 352Q548 396 600 400Q652 396 670 352Q640 384 600 386Q560 384 530 352Z" fill={C.mid} opacity={operator ? 0.7 : 0.6 * tired} />
        {/* hair: only at the sides, and a few strands combed over */}
        {mirrored(<path key="side" d={`M524 304C508 296 ${502 - tired * 10} 262 ${518 - tired * 6} 236Q${512 - tired * 26} ${226 - tired * 14} 532 222C542 236 540 264 536 288Z`} fill={hair} {...stroke} strokeWidth={3} />)}
        {!operator && <path d={`M536 214Q580 ${170 - tired * 16} 654 206M540 224Q590 ${182 - tired * 8} 660 214M548 206Q600 ${160 - tired * 30} ${640 + tired * 22} ${196 - tired * 22}`} {...thin} strokeWidth={3} />}
        {operator && <path d="M514 246C512 176 552 152 600 152C648 152 688 176 686 246L700 262Q600 228 500 262Z" fill={C.redFill} {...stroke} />}
        {/* eyes behind square glasses */}
        {[568, 632].map((x) => (
          <g key={x}>
            <path d={`M${x - 15} 298Q${x} 280 ${x + 15} 298Q${x} 312 ${x - 15} 298Z`} fill={lids > 0.9 ? C.skin : C.paper} stroke={C.line} strokeWidth={2.6} opacity={lids > 0.9 ? 0 : 1} />
            {lids < 0.9 && <circle cx={x + look[0] * 6} cy={297.5 + look[1] * 3} r={5.6} fill={C.line} />}
            <path d={lids > 0.9 ? `M${x - 15} 299Q${x} 308 ${x + 15} 299` : `M${x - 16} ${297 + lids * 4}Q${x} ${279 + lids * 26} ${x + 16} ${297 + lids * 4}`} {...stroke} fill="none" strokeWidth={3.6} />
            <path d={`M${x - 13} 316q13 8 26 0M${x - 10} 323q10 6 20 0`} {...thin} opacity={0.3 + 0.7 * tired} />
            <rect x={x - 25} y={279} width="50" height="39" rx="8" fill="none" {...stroke} strokeWidth={3.6} />
          </g>
        ))}
        <path d="M593 294q7-5 14 0M543 292l-18-4M657 292l18-4" {...stroke} fill="none" />
        {[-1, 1].map((side) => (
          <path key={side} d={`M${600 + side * 14} ${271 - brow * 9 - worry * 8}Q${600 + side * 34} ${260 - brow * 10} ${600 + side * 58} ${270 - brow * 8 + worry * 6}`} stroke={hair} strokeWidth={11} strokeLinecap="round" fill="none" />
        ))}
        {/* mouth, nose, moustache */}
        <path d={`M${600 - width} ${lip}Q600 ${lip + smile * 21 - open * 8} ${600 + width} ${lip}Q600 ${lip + smile * 21 + open * 26} ${600 - width} ${lip}Z`} fill={open > 0.08 ? C.dark : "none"} {...stroke} strokeWidth={3.4} />
        <path d={`M600 351C578 343 552 350 ${540 - smile * 3} ${371 - smile * 5}C560 377 584 377 600 367C616 377 640 377 ${660 + smile * 3} ${371 - smile * 5}C648 350 622 343 600 351Z`} fill={hair} {...stroke} strokeWidth={3} />
        <path d="M593 306Q588 326 582 334Q578 350 600 351Q622 350 618 334Q612 326 607 306" fill={C.skin} {...stroke} strokeWidth={3.4} />
      </g>
      {/* the hand that writes */}
      <g transform={`translate(${write * 7} ${Math.abs(write) * -3})`}>
        <path d="M762 474C800 496 790 520 730 520H690" fill="none" stroke={C.line} strokeWidth={48} strokeLinecap="round" />
        <path d="M762 474C800 496 790 520 730 520H690" fill="none" stroke={C.paper} strokeWidth={40} strokeLinecap="round" />
        <path d="M704 498q-6 20 0 42" {...thin} />
        <path d="M668 508L628 524L632 512L660 498Z" fill={C.redFill} {...stroke} strokeWidth={3} />
        <path d="M694 500Q670 494 660 508Q656 526 676 532H696Z" fill={C.skin} {...stroke} />
        <path d="M662 514h14M664 522h13" {...thin} />
      </g>
    </g>
  );
}

/** One sheet of notes, 118 wide, its middle at 0, 0. */
export const Sheet = ({ transform, kind = 0, opacity = 1 }: { transform: string; kind?: number; opacity?: number }) => (
  <g transform={transform} opacity={opacity}>
    <path d="M-59-39H59V39H-59Z" fill={C.paper} stroke={C.line} strokeWidth={3} strokeLinejoin="round" />
    {kind === 0 && <path d="M-46-24H34M-46-11H42M-46 2H22M-46 15H38" stroke="#aaa6ad" strokeWidth={3.4} strokeLinecap="round" />}
    {kind === 1 && <g fill="none" stroke="#aaa6ad" strokeWidth={3}><circle cx="-22" r="20" /><circle cx="-22" r="9" /><path d="M16-20h24v40h-24z" /></g>}
    {kind === 2 && <path d="M-44-22L-8 18M-8-22L-44 18M8-14H44M8 2H36" stroke={C.red} strokeWidth={5} strokeLinecap="round" />}
  </g>
);

/** The drawing itself: always red, so that it can be followed through the story. */
export const Drawing = ({ transform }: { transform: string }) => (
  <g transform={transform}>
    <path d="M-66-44H66V44H-66Z" fill={C.redFill} stroke={C.line} strokeWidth={4} strokeLinejoin="round" />
    <g fill="none" stroke="#fff" strokeWidth={4}><circle cx="-24" r="25" /><circle cx="-24" r="13" /><path d="M20-25h22v50h-22zM-56 0h64" /></g>
  </g>
);

/** What someone says. `tail`: where it points to. `pop`: 0 to 1, how far it has popped up. */
export function Balloon({ x, y, w, h = 74, tail, pop, size: letters = 32, children }: { x: number; y: number; w: number; h?: number; tail: [number, number]; pop: number; size?: number; children: ReactNode }) {
  if (pop <= 0) return null;
  const [cx, cy] = [x + w / 2, y + h / 2];
  const size = pop < 0.7 ? (pop / 0.7) * 1.08 : mix(1.08, 1, (pop - 0.7) / 0.3);
  const [tx, ty] = tail;
  const angle = Math.atan2(ty - cy, tx - cx);
  const [ox, oy] = [-Math.sin(angle) * 15, Math.cos(angle) * 15];
  const [bx, by] = [cx + Math.cos(angle) * Math.min(w, h * 2) * 0.24, cy + Math.sin(angle) * h * 0.3];
  const fill = C.paper;
  return (
    <g transform={`translate(${tx} ${ty}) scale(${size}) translate(${-tx} ${-ty})`}>
      <path d={`M${bx + ox} ${by + oy}L${tx} ${ty}L${bx - ox} ${by - oy}`} fill={fill} {...stroke} />
      <rect x={x} y={y} width={w} height={h} rx={h / 2.1} fill={fill} {...stroke} />
      <path d={`M${bx + ox * 0.8} ${by + oy * 0.8}L${mix(bx, tx, 0.75)} ${mix(by, ty, 0.75)}L${bx - ox * 0.8} ${by - oy * 0.8}`} fill={fill} />
      <text x={cx} y={cy + letters * 0.35} textAnchor="middle" fontSize={letters} className="font-display font-bold" fill={C.line}>{children}</text>
    </g>
  );
}

/** A sound, in big slanted letters. */
export const Sound = ({ x, y, size, pop, children }: { x: number; y: number; size: number; pop: number; children: string }) =>
  pop <= 0 ? null : (
    <text
      transform={`translate(${x} ${y}) rotate(-9) skewX(-12) scale(${0.5 + 0.5 * Math.min(1, pop * 1.6)})`}
      opacity={clamp((1 - pop) * 4)} textAnchor="middle" fontSize={size} className="font-display font-bold"
      fill={C.red} stroke={C.line} strokeWidth={9} paintOrder="stroke" strokeLinejoin="round"
    >
      {children}
    </text>
  );

/** What lies on the questions' drawing table, seen from above: pencils, a pen, a ruler and so on. All still. */

import type { CSSProperties, ReactNode } from "react";

const INK = "#0d0b11";
const RED = "#dc2626";
const DARK = "#3d3b47";
const STEEL = "#b9b6c2";
const PALE = "#efe9ea";
const line = { stroke: INK, strokeWidth: 2.4, strokeLinejoin: "round", strokeLinecap: "round" } as const;
const thin = { stroke: INK, strokeWidth: 1.6, strokeLinecap: "round", fill: "none" } as const;

/** How large the tools are beside the sheet. */
const SIZE = 0.78;

/** Lies with its middle at `left`, `top` of the table. `phone`: also there on narrow screens. */
function Lie({ left, top, turn = 0, width, height, phone = false, children }: { left: string; top: string; turn?: number; width: number; height: number; phone?: boolean; children: ReactNode }) {
  const style: CSSProperties = { left, top, width, height, transform: `translate(-50%, -50%) rotate(${turn}deg) scale(${SIZE})`, filter: "drop-shadow(3px 7px 5px #0008)" };
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className={`absolute max-w-none overflow-visible ${phone ? "" : "hidden lg:block"}`} style={style}>
      {children}
    </svg>
  );
}

/** Point to the right. */
const Pencil = ({ colour }: { colour: string }) => (
  <>
    <path d="M0 4Q0 1 3 1H16V21H3Q0 21 0 18Z" fill="#e58f8b" {...line} />
    <path d="M16 1H32V21H16Z" fill={STEEL} {...line} />
    <path d="M21 1V21M27 1V21" {...thin} />
    <path d="M32 1H206V21H32Z" fill={colour} {...line} />
    <path d="M34 7.5H204" stroke="#fff" strokeOpacity="0.35" strokeWidth="3" />
    <path d="M34 15H204" stroke="#000" strokeOpacity="0.25" strokeWidth="2" />
    <path d="M206 1L244 11L206 21Q211 17 206 14.5Q211 11 206 7.5Q211 5 206 1Z" fill="#e6c3a0" {...line} />
    <path d="M233 8L244 11L233 14Z" fill={INK} />
  </>
);

const Pen = () => (
  <>
    <path d="M8 2H96V22H8Q1 22 1 12T8 2Z" fill={DARK} {...line} />
    <path d="M96 3H184V21H96Z" fill="#26252d" {...line} />
    <path d="M96 3H103V21H96ZM176 3H184V21H176Z" fill={RED} {...line} />
    <path d="M184 6L204 9V15L184 18Z" fill={STEEL} {...line} />
    <path d="M204 12H216" {...line} />
    <path d="M14 -2H70Q74 -2 74 2T70 5H14Z" fill={STEEL} {...line} />
    <path d="M12 9H92M106 9H172" stroke="#fff" strokeOpacity="0.22" strokeWidth="3" />
  </>
);

const Ruler = () => (
  <>
    <path d="M1 1H399V45H1Z" fill={STEEL} {...line} />
    <path d="M3 5H397" stroke="#fff" strokeOpacity="0.55" strokeWidth="3" />
    <path d={Array.from({ length: 77 }, (_, i) => `M${10 + i * 5} 45v-${i % 10 === 0 ? 17 : i % 5 === 0 ? 12 : 7}`).join("")} {...thin} strokeWidth={1.2} />
    {Array.from({ length: 7 }, (_, i) => (
      <text key={i} x={64 + i * 50} y="22" fontSize="11" textAnchor="middle" fill={INK} className="font-display font-bold">{(i + 1) * 10}</text>
    ))}
    <circle cx="386" cy="16" r="5" fill="#2b1d24" {...line} />
  </>
);

const SetSquare = () => (
  <>
    <path d="M4 4L4 206H250Z M40 92V170H135Z" fillRule="evenodd" fill="#f3a9a4" fillOpacity="0.32" stroke="#f3b9b5" strokeWidth="2.6" strokeLinejoin="round" />
    <path d={Array.from({ length: 21 }, (_, i) => `M${20 + i * 10} 206v-${i % 5 ? 6 : 11}`).join("")} stroke="#f3b9b5" strokeWidth="1.5" />
    <path d="M9 18V200" stroke="#fff" strokeOpacity="0.35" strokeWidth="2.5" />
  </>
);

const Compass = () => (
  <>
    <path d="M60 34L20 186L27 188L70 38ZM80 34L122 170L115 173L70 38Z" fill={STEEL} {...line} />
    <path d="M23 186L20 212" {...line} fill="none" />
    <path d="M108 160L126 154L137 192L132 208L122 196Z" fill={RED} {...line} />
    <path d="M132 208L134 216" stroke={INK} strokeWidth="4" strokeLinecap="round" />
    <path d="M40 116Q74 132 101 114" {...line} strokeWidth={5} fill="none" />
    <circle cx="71" cy="125" r="7" fill={DARK} {...line} />
    <circle cx="70" cy="36" r="16" fill={DARK} {...line} />
    <circle cx="70" cy="36" r="5" fill={STEEL} {...line} />
    <path d="M65 2H75V21H65Z" fill={STEEL} {...line} />
  </>
);

const Eraser = () => (
  <>
    <path d="M6 2H34V44H6Q1 44 1 38V8Q1 2 6 2Z" fill="#f2b3af" {...line} />
    <path d="M34 2H86Q90 2 90 6V40Q90 44 86 44H34Z" fill={PALE} {...line} />
    <path d="M44 2H54V44H44Z" fill={RED} {...line} />
  </>
);

const Mug = () => (
  <>
    <path d="M100 44Q136 34 138 60T102 78" fill="none" stroke={INK} strokeWidth="17" strokeLinecap="round" />
    <path d="M100 44Q136 34 138 60T102 78" fill="none" stroke={RED} strokeWidth="11" strokeLinecap="round" />
    <circle cx="60" cy="60" r="56" fill={RED} {...line} />
    <circle cx="60" cy="60" r="45" fill="#7d1214" {...line} />
    <circle cx="60" cy="61" r="42" fill="#2a1510" />
    <path d="M30 48Q42 28 66 28" fill="none" stroke="#8b5a44" strokeWidth="4" strokeLinecap="round" />
  </>
);

const Nut = () => (
  <>
    <path d="M30 2L86 2L114 50L86 98L30 98L2 50Z" fill={STEEL} {...line} />
    <circle cx="58" cy="50" r="38" {...thin} />
    <circle cx="58" cy="50" r="27" fill="#2b1d24" {...line} />
    <circle cx="58" cy="50" r="22" {...thin} stroke="#77737f" />
    <path d="M33 10H80" stroke="#fff" strokeOpacity="0.6" strokeWidth="3.5" strokeLinecap="round" />
  </>
);

const Caliper = () => (
  <>
    <path d="M250 25H330V31H250Z" fill={DARK} {...line} />
    <path d="M22 14H280V42H22Z" fill={STEEL} {...line} />
    <path d="M1 14H34V42L22 100L10 74L1 42ZM16 14L26 -14L34 14Z" fill={STEEL} {...line} />
    <path d="M86 6H164V50H112L100 100L88 74L86 50ZM88 6L94 -14L104 6Z" fill={PALE} {...line} />
    <path d={Array.from({ length: 21 }, (_, i) => `M${172 + i * 5} 42v-${i % 5 ? 6 : 11}`).join("")} {...thin} strokeWidth={1.3} />
    <path d="M94 14H156V34H94Z" fill="#2a2932" {...line} />
    <text x="125" y="30" textAnchor="middle" fontSize="16" fill="#fff" className="font-display font-bold">40.00</text>
    <circle cx="146" cy="-1" r="7" fill={DARK} {...line} />
    <circle cx="150" cy="54" r="8" fill={RED} {...line} />
  </>
);

/** Curls from the sharpener. */
const Shavings = () => (
  <g {...line} fill="#e6c3a0" strokeWidth={1.8}>
    <path d="M4 20Q8 2 26 6T36 26Q24 14 14 24Z" />
    <path d="M44 36Q56 24 68 34T66 50Q58 40 48 46Z" />
    <path d="M8 26Q12 16 22 16M50 40Q56 34 62 38" stroke={RED} fill="none" />
  </g>
);

export default function Tools() {
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0">
      <Lie left="9.5%" top="28%" turn={-12} width={254} height={210}><SetSquare /></Lie>
      <Lie left="13.5%" top="46%" turn={-60} width={246} height={22}><Pencil colour={RED} /></Lie>
      <Lie left="16%" top="70%" turn={-52} width={246} height={22}><Pencil colour={DARK} /></Lie>
      <Lie left="6.5%" top="79%" turn={28} width={146} height={120}><Mug /></Lie>
      <Lie left="19.5%" top="91%" turn={14} width={72} height={52}><Shavings /></Lie>
      <Lie left="21%" top="10%" turn={-16} width={92} height={46}><Eraser /></Lie>

      <Lie left="96.3%" top="38%" turn={94} width={400} height={46}><Ruler /></Lie>
      <Lie left="80.5%" top="25%" turn={16} width={140} height={216}><Compass /></Lie>
      <Lie left="88%" top="43%" turn={-66} width={218} height={24}><Pen /></Lie>
      <Lie left="87%" top="83%" turn={-8} width={332} height={100}><Caliper /></Lie>
      <Lie left="89%" top="12%" turn={14} width={82} height={72}><svg viewBox="0 0 116 100" width="82" height="72" overflow="visible"><Nut /></svg></Lie>

      {/* on a phone: what fits above and below the sheet */}
      <div className="lg:hidden">
        <Lie phone left="24%" top="34px" turn={-5} width={246} height={22}><Pencil colour={RED} /></Lie>
        <Lie phone left="86%" top="36px" turn={12} width={92} height={46}><Eraser /></Lie>
        <Lie phone left="6%" top="calc(100% - 46px)" turn={20} width={146} height={120}><Mug /></Lie>
        <Lie phone left="98%" top="calc(100% - 40px)" turn={-24} width={218} height={24}><Pen /></Lie>
      </div>
    </div>
  );
}

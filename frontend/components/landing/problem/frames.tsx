/**
 * The storyboard's frames. Each is a picture at time t, from 0 to SECONDS, that ends in the still
 * it shows while the others play. The words claim no figures: the days are this one story's.
 */

import type { ReactNode } from "react";

import { ease, mix, progress } from "../hero/timeline";
import { Balloon, C, Drawing, Engineer, Sheet, Sound, type Mood } from "./art";

export const SECONDS = 4.4;
/** What a frame shows of the drawn world, 16:10. */
export const VIEW = "240 118 720 450";

type Frame = { title: string; text: string; answer?: boolean; alt: string; draw: (t: number) => ReactNode };

const CALM: Mood = { smile: 0.6, open: 0, lids: 0, worry: 0, brow: 0, look: [0, 0.1], tired: 0 };
const blink = (t: number, ...at: number[]) => (at.some((b) => t > b && t < b + 0.13) ? 1 : 0);
const pop = (from: number, t: number) => progress(from, from + 0.28, t);
const rand = (i: number) => Math.abs((Math.sin(i * 127.1 + 11.7) * 43758.5453) % 1);

const Room = ({ night = 0 }: { night?: number }) => (
  <>
    <path d="M200 80h800v560h-800z" fill={C.wall} />
    <path d="M200 80h800v560h-800z" fill="url(#hatch-night)" opacity={night * 0.55} />
  </>
);
/** A few quick strokes of shade behind someone. */
const Shade = ({ x = 0 }: { x?: number }) => <path d="M716 210L812 262L846 372L850 520H690L704 340Z" transform={`translate(${x} 0)`} fill="url(#hatch-light)" opacity="0.6" />;
const Desk = () => (
  <>
    <path d="M270 522h660l26 30h-712z" fill={C.light} stroke={C.line} strokeWidth="4" strokeLinejoin="round" />
    <path d="M240 552h720v60h-720z" fill={C.dark} stroke={C.line} strokeWidth="4" />
  </>
);
const Mug = ({ x, t }: { x: number; t: number }) => (
  <g transform={`translate(${x} 536)`} strokeLinecap="round">
    <path d="M14-30q19 0 16 14t-19 12" fill="none" stroke={C.line} strokeWidth="4" />
    <path d="M-18-38h36l-4 40h-28z" fill={C.redFill} stroke={C.line} strokeWidth="4" strokeLinejoin="round" />
    {[-6, 7].map((dx) => <path key={dx} d={`M${dx} -50q${7 * Math.sin(t * 3 + dx)} -11 0 -22t0 -20`} fill="none" stroke={C.line} strokeWidth="3.5" opacity="0.45" />)}
  </g>
);
function Calendar({ x, y, day }: { x: number; y: number; day: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect width="136" height="154" rx="7" fill={C.paper} stroke={C.line} strokeWidth="4" />
      <path d="M0 7q0-7 7-7h122q7 0 7 7v34H0z" fill={C.redFill} stroke={C.line} strokeWidth="4" />
      <text x="68" y="30" textAnchor="middle" className="font-display text-[26px] font-bold" fill="#fff">Day</text>
      <text x="68" y="126" textAnchor="middle" className="font-display text-[80px] font-bold" fill={C.line}>{day}</text>
    </g>
  );
}
/** Loose sheets in a heap up to `top`; `grown`: 0 to 1, how much of it has fallen. */
function Heap({ count, top, grown, seed = 0 }: { count: number; top: number; grown: number; seed?: number }) {
  return Array.from({ length: count }, (_, i) => {
    const up = i / (count - 1);
    const k = progress(up * 0.86, up * 0.86 + 0.14, grown);
    if (k <= 0) return null;
    const x = 600 + (rand(i + seed) * 2 - 1) * mix(330, 105, up ** 0.75);
    const y = mix(560, top, up ** 0.9) + (rand(i + seed + 200) - 0.5) * 24;
    return <Sheet key={i} kind={i % 5 === 2 ? 1 : i % 7 === 3 ? 2 : 0} transform={`translate(${x} ${mix(60, y, k * k)}) rotate(${(rand(i + seed + 400) - 0.5) * 54 + (1 - k) * 80}) scale(1.12 ${mix(1.12, 0.96, k)})`} />;
  });
}

function arrives(t: number) {
  const drop = progress(0.2, 0.85, t) ** 2;
  const hit = t > 0.85 && t < 1.2 ? Math.sin((t - 0.85) * 60) * 8 * (1 - (t - 0.85) / 0.35) : 0;
  const glad = ease(1.7, 2, t);
  return (
    <g transform={`translate(0 ${hit})`}>
      <Room />
      <Shade />
      <Engineer mood={{ ...CALM, look: t < 0.85 ? [-0.5, mix(-0.9, 0.8, drop)] : [-0.2, 0.2], open: t > 0.85 && t < 1.4 ? 0.8 : glad * Math.max(0, 0.35 * Math.sin(t * 15)) * (t < 2.6 ? 1 : 0), brow: t > 0.85 && t < 1.5 ? 1 : 0, lids: blink(t, 3.1), smile: 0.8 }} />
      <Desk />
      <Mug x={850} t={t} />
      <Drawing transform={`translate(${mix(260, 470, drop)} ${mix(40, 530, drop)}) rotate(${mix(-40, -5, drop)}) scale(1.25 ${mix(1.25, 0.8, drop)})`} />
      <Sound x={420} y={450} size={92} pop={progress(0.85, 1.8, t)}>THUD!</Sound>
      <Balloon x={262} y={150} w={234} h={84} tail={[244, 330]} pop={pop(1.1, t)}>Plan this?</Balloon>
      <Balloon x={716} y={236} w={168} h={84} tail={[652, 374]} pop={pop(2, t)}>Easy.</Balloon>
    </g>
  );
}

function decides(t: number) {
  const k = ease(0.3, 3, t);
  const ask = Math.floor(t * 1.4) % 2;
  return (
    <>
      <Room />
      <Shade />
      <Engineer mood={{ ...CALM, smile: mix(0.4, -0.35, k), worry: k, look: t < 3.6 ? [ask ? 0.9 : -0.9, -0.3] : [0, -0.6], lids: blink(t, 1.9, 3.9), tired: 0.25 * k }} tilt={5 * Math.sin(t * 1.7) * (1 - ease(3.6, 4.4, t))} write={0} />
      <Desk />
      <Drawing transform="translate(470 530) rotate(-5) scale(1.25 0.8)" />
      <Balloon x={258} y={146} w={232} h={80} tail={[540, 250]} pop={pop(0.35, t)}>Which tool?</Balloon>
      <Balloon x={706} y={146} w={246} h={80} tail={[660, 250]} pop={pop(1.15, t)}>Which order?</Balloon>
      <Balloon x={246} y={292} w={252} h={80} tail={[528, 362]} pop={pop(1.95, t)}>Which setup?</Balloon>
      <Balloon x={722} y={292} w={226} h={80} tail={[672, 362]} pop={pop(2.75, t)}>In stock?</Balloon>
    </>
  );
}

function days(t: number) {
  const k = progress(0.1, 3.9, t);
  const worn = ease(0.6, 3.6, t);
  return (
    <>
      <Room night={k < 1 ? 0.5 - 0.5 * Math.cos(k * Math.PI * 11) : 0.9} />
      <Calendar x={272} y={146} day={1 + Math.floor(k * 11)} />
      <Engineer mood={{ ...CALM, smile: mix(0.3, -0.85, worn), worry: worn, tired: worn, lids: Math.max(0.45 * worn, blink(t, 1.6, 4.1)), look: [0.4 * Math.sin(t * 3) * (1 - k), 0.7 - k * 0.5] }} write={k < 1 ? Math.sin(t * 26) : 0} tilt={4 * k} />
      <Desk />
      <Heap count={40} top={424} grown={k} />
    </>
  );
}

/** The machine and its operator: asleep beside it, or awake while it runs. */
function Shop({ t, runs }: { t: number; runs: boolean }) {
  const nod = Math.sin(t * 1.7);
  const cut = runs ? Math.sin(t * 2.6) * 34 : 0;
  return (
    <>
      <Room />
      <path d="M200 520h800v100h-800z" fill={C.floor} />
      <g stroke={C.line} strokeWidth="4" strokeLinejoin="round" transform={runs ? `translate(${Math.sin(t * 50) * 1.4} 0)` : undefined}>
        <path d="M580 540V214q0-26 26-26h300q26 0 26 26v326z" fill={C.light} />
        <path d="M612 226h186v178h-186z" fill={C.dark} />
        <path d="M824 226h78v84h-78z" fill={C.paper} />
        <path d="M646 384h118v-28h-118z" fill={C.paper} />
        <path d={`M${694 + cut} 226v${runs ? 84 : 66}M${668 + cut} ${runs ? 296 : 292}h52v22h-52z`} fill={C.paper} />
        {runs && <path d={`M${688 + cut} 318h12v34h-12z`} fill={C.redFill} />}
        <circle cx="844" cy="346" r="15" fill={C.paper} /><circle cx="884" cy="346" r="15" fill={runs ? C.redFill : C.paper} />
        <path d="M612 430h290" />
      </g>
      {runs && [0, 1, 2, 3, 4, 5].map((i) => {
        const k = (t * 1.7 + i / 6) % 1;
        return <path key={i} d="M-6 0q6-8 12 0" fill="none" stroke="#fff" strokeWidth="3" transform={`translate(${694 + cut + (i % 2 ? 1 : -1) * k * (28 + i * 5)} ${350 - 60 * k + 80 * k * k}) rotate(${k * 300})`} />;
      })}
      <text x="863" y="279" textAnchor="middle" className="font-display text-[30px] font-bold" fill={C.red} opacity={runs || Math.sin(t * 5) > -0.3 || t > 4.2 ? 1 : 0.15}>{runs ? "RUN" : "IDLE"}</text>
      {!runs && <path d="M798 226l-52 0M798 226l-40 34M798 226l-8 54M766 228q-2 22 18 32M780 227q0 12 12 18" fill="none" stroke="#fff" strokeWidth="2.5" opacity="0.75" />}
      <g transform={`translate(-52 ${118 + nod * 3}) scale(0.78)`}>
        <Engineer
          operator
          mood={runs ? { ...CALM, smile: 0.9, open: 0.25, brow: 0.5, look: [0.9, -0.1], lids: blink(t, 1.4, 3.2) } : { ...CALM, smile: -0.1, lids: 1, open: 0.18 + 0.12 * nod, worry: 0.3 }}
          tilt={runs ? nod * 2 : 9 + nod * 3}
        />
        <path d="M430 520h340v60h-340z" fill={C.light} stroke={C.line} strokeWidth="5" strokeLinejoin="round" />
      </g>
      {!runs && [0, 1, 2].map((i) => {
        const k = (0.25 + t * 0.35 + i / 3) % 1;
        return <text key={i} x={462 + k * 74} y={246 - k * 96} fontSize={30 + k * 34} opacity={Math.sin(k * Math.PI)} className="font-display font-bold" fill={C.line}>z</text>;
      })}
    </>
  );
}
const waits = (t: number) => <Shop t={t} runs={false} />;

function again(t: number) {
  const falls = [0.3, 1.2, 2.1];
  const jolt = falls.reduce((sum, at) => sum + (t > at + 0.4 && t < at + 0.65 ? Math.sin((t - at) * 70) * 5 : 0), 0);
  return (
    <g transform={`translate(0 ${jolt})`}>
      <Room night={0.9} />
      <Engineer mood={{ ...CALM, smile: -0.9, worry: 1, tired: 1, lids: Math.max(0.42, blink(t, 2.9, 3.7)), look: t < 2.7 ? [0.5, -0.9] : [0, 0] }} />
      <Desk />
      <Heap count={54} top={352} grown={1} seed={31} />
      {falls.map((at, i) => {
        const k = progress(at, at + 0.4, t) ** 2;
        return k > 0 ? <Drawing key={at} transform={`translate(${mix(900, 800 - i * 5, k)} ${mix(20, 470 - i * 46, k)}) rotate(${mix(50, [-7, 5, -3][i], k)}) scale(1.2 ${mix(1.2, 0.8, k)})`} /> : null;
      })}
      <Balloon x={262} y={142} w={266} h={84} tail={[244, 340]} pop={pop(2.7, t)}>And these too?</Balloon>
    </g>
  );
}

/** Rocetri on the engineer's screen, with him beside it. The screen's inside is 296 wide, from 648, 208. */
function AtScreen({ t, mood, children }: { t: number; mood: Partial<Mood>; children: ReactNode }) {
  return (
    <>
      <Room />
      <g transform="translate(-162 0)">
        <Engineer mood={{ ...CALM, smile: 0.7, look: [0.95, 0], lids: blink(t, 0.7, 2.9), ...mood }} tilt={2 * Math.sin(t * 1.6)} />
      </g>
      <Desk />
      <g stroke={C.line} strokeWidth="4" strokeLinejoin="round">
        <path d="M770 480h52v44h-52zM726 522h140v12h-140z" fill={C.dark} />
        <path d="M632 144q0-10 10-10h300q10 0 10 10v338q0 10-10 10h-300q-10 0-10-10z" fill={C.dark} />
        <path d="M646 148h292v330h-292z" fill={C.paper} />
        <path d="M646 148h292v50h-292z" fill={C.red} />
      </g>
      <text x="664" y="184" className="font-display text-[31px] font-bold" fill="#fff" stroke="#fff" strokeWidth="1">Rocetri</text>
      {children}
    </>
  );
}
const Tick = ({ x, y, k }: { x: number; y: number; k: number }) =>
  k > 0 ? <path d={`M${x} ${y}l9 11 19-23`} fill="none" stroke={C.red} strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" pathLength="1" strokeDasharray="1" strokeDashoffset={1 - k} /> : null;

/** The drawing goes in, and what stands on it is read off. */
function reads(t: number) {
  const goes = ease(0.25, 0.95, t);
  const scan = progress(1.1, 3, t);
  return (
    <AtScreen t={t} mood={{ brow: scan > 0 ? 0.6 : 0, open: scan > 0.3 ? 0.25 : 0 }}>
      {goes >= 1 && (
        <g fill="none" stroke={C.line} strokeWidth="3.4">
          <circle cx="722" cy="300" r="56" /><circle cx="722" cy="300" r="31" />
          <path d="M654 300h136M722 232v136M686 396h72v44h-72zM686 407h72M686 429h72" strokeWidth="2.6" />
        </g>
      )}
      {scan > 0 && scan < 1 && <path d={`M650 ${204 + scan * 268}h284`} stroke={C.red} strokeWidth="6" />}
      {["Ø40", "10 mm", "M30×1.5", "C45 steel"].map((read, i) => {
        const k = ease(1.35 + i * 0.45, 1.65 + i * 0.45, t);
        return k > 0 ? <text key={read} x={mix(740, 800, k)} y={250 + i * 58} opacity={k} className="font-display text-[29px] font-bold" fill={C.line}>{read}</text> : null;
      })}
      {goes < 1 && <Drawing transform={`translate(${mix(560, 792, goes)} ${mix(530, 330, goes) - 90 * Math.sin(goes * Math.PI)}) rotate(${mix(-5, 0, goes)}) scale(${mix(1.25, 1.9, goes)} ${mix(0.8, 1.9, goes)})`} />}
    </AtScreen>
  );
}

/** The questions of frame 2, answered one after the other. */
function solves(t: number) {
  const done = ease(2.9, 3.3, t);
  return (
    <AtScreen t={t} mood={{ smile: mix(0.4, 1, done), open: 0.3 * done, brow: 0.7 * done, look: t > 3.5 ? [0.2, 0] : [0.95, 0] }}>
      {[["Which order?", "10, 20, 30…"], ["Which setup?", "Setup 1 and 2"], ["Which tool?", "Drill, tap…"], ["In stock?", "From your list"]].map(([question, answer], i) => {
        const k = ease(0.5 + i * 0.65, 0.9 + i * 0.65, t);
        return (
          <g key={question} transform={`translate(0 ${238 + i * 65})`}>
            <text x="664" className="font-display text-[23px] font-bold" fill={C.line} opacity={mix(1, 0.75, k)}>{question}</text>
            <text x={mix(700, 664, k)} y="28" opacity={k} className="font-display text-[27px] font-bold" fill={C.red}>{answer}</text>
            <Tick x={896} y={8} k={k} />
          </g>
        );
      })}
    </AtScreen>
  );
}

/** Approved: the machine of frame 4 runs. */
function starts(t: number) {
  const runs = t > 1.3;
  return (
    <g transform={t > 1.3 && t < 1.6 ? `translate(0 ${Math.sin((t - 1.3) * 60) * 6})` : undefined}>
      <Shop t={t} runs={runs} />
      <Balloon x={258} y={134} w={226} h={80} tail={[244, 300]} pop={pop(0.4, t)}>Approved!</Balloon>
      <Sound x={744} y={180} size={76} pop={progress(1.3, 2.3, t)}>VRRR!</Sound>
    </g>
  );
}

export const FRAMES: Frame[] = [
  { title: "A drawing arrives", text: "Before anyone can cut metal, someone has to work out how.", alt: "A drawing lands on an engineer's desk. Plan this? Easy, he says.", draw: arrives },
  { title: "Every step is a decision", text: "Tools, order, setups. Each one is looked up and written down by hand.", alt: "The engineer looks around, puzzled: which tool, which order, which setup, in stock?", draw: decides },
  { title: "Days go into one plan", text: "Sometimes weeks. That is an engineer’s paid time, for a single part.", alt: "The calendar runs on while paper piles up in front of the tired engineer.", draw: days },
  { title: "The machine waits", text: "Setup can’t start without a plan, so the job stands still.", alt: "A machine shows idle. Its operator has fallen asleep beside it.", draw: waits },
  { title: "Then the next one lands", text: "A new drawing, and most of the work starts all over again.", alt: "More drawings drop on the desk of the engineer, who is buried in paper.", draw: again },
  { title: "Drop it into Rocetri", text: "It reads the sizes, threads and material off the drawing, so nobody has to type them out.", answer: true, alt: "The drawing flies into Rocetri on the engineer's screen, which reads off its sizes, its thread and its material.", draw: reads },
  { title: "The questions get answered", text: "Rules work out the order and the setups, and pick tools from your own shop’s list.", answer: true, alt: "On the screen each question from before gets its answer: which order, which setup, which tool, in stock.", draw: solves },
  { title: "Approve it, and start", text: "He checks a finished plan instead of writing one from a blank page.", answer: true, alt: "Approved! The machine runs, and its operator is awake and smiling.", draw: starts },
];

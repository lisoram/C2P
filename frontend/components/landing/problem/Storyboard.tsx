"use client";

/**
 * What the problem is and how Rocetri helps, as a film's storyboard: cards on one long red
 * thread that pass over a pin board, two at a time. The two cards play one after the other, then the next pair
 * arrives, round and round, while the section is on screen. They wait under the pointer and
 * after "pause". With less motion asked for they are stills, and the buttons change the pair.
 */

import { memo, useEffect, useRef, useState, type CSSProperties } from "react";

import { ease, mix } from "../hero/timeline";
import { Defs, HANDS } from "./art";
import Board, { PushPin, StickyNote } from "./Board";
import { FRAMES, SECONDS, VIEW } from "./frames";

const PASS = 1.1; // s for one pair to pass and the next to arrive
const SECOND = 2.7; // when the right card starts, while the left one ends
const PAIR = SECOND + SECONDS + 0.9; // s a pair stays
const PICTURES = 12; // a second: drawn animation, and little work for a phone
const PAIRS = FRAMES.length / 2;
/** The widest a card may be, so that the whole board fits on a laptop's screen under the top bar. */
const CARD = "clamp(300px, calc((var(--full-h) - 350px) * 1.6), 540px)";
const TURNS = [-1, 0.8, 0.7, -0.9, -0.7, 0.9, -0.8, 0.6]; // degrees: hung by hand

/** `t` runs from -PASS to 0 while the pair arrives from where pair `from` was, then to PAIR. */
type Play = { pair: number; from: number; t: number };

const focus = "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light";
const round = `z-10 flex size-[46px] shrink-0 items-center justify-center rounded-full border-2 border-nav-ink bg-white text-nav-ink shadow-[0_3px_4px_#2b1b1f40] transition-colors duration-200 ease-out hover:bg-accent hover:text-white ${focus}`;

/** One pair on, or back. The first and the last also stand at the other end, so it goes round. */
const step = (pair: number, by: 1 | -1): Play => {
  const next = (pair + by + PAIRS) % PAIRS;
  return { pair: next, from: next - by, t: -PASS };
};

export default function Storyboard() {
  const line = useRef<HTMLDivElement>(null);
  const held = useRef(false);
  const [{ pair, from, t }, setPlay] = useState<Play>({ pair: 0, from: 0, t: 0 });
  const [playing, setPlaying] = useState(true);
  const [onScreen, setOnScreen] = useState(false);
  const [thread, setThread] = useState("");

  useEffect(() => {
    const element = line.current!;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setPlaying(false);
      setPlay({ pair: 0, from: 0, t: PAIR });
    }
    const watch = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting), { threshold: 0.3 });
    watch.observe(element.parentElement!);
    // The thread hangs from pin to pin. It starts at the first card and ends at the last: the
    // story is over there, and what follows is the story again.
    const measure = new ResizeObserver(() => {
      const cards = [...element.querySelectorAll("[data-card]")] as HTMLElement[];
      const pins = cards.map((card) => [card.offsetLeft + card.offsetWidth / 2, card.offsetTop + 4]);
      setThread(
        pins.map(([x, y], i) => {
          if (!i || cards[i].dataset.card === "0") return `M${x} ${y}`;
          const [x0, y0] = pins[i - 1];
          return `Q${(x + x0) / 2} ${(y + y0) / 2 + (x === x0 ? 0 : 60)} ${x} ${y}`;
        }).join(""),
      );
    });
    measure.observe(element);
    return () => {
      watch.disconnect();
      measure.disconnect();
    };
  }, []);

  useEffect(() => {
    if (!playing || !onScreen) return;
    let last = performance.now();
    let request = requestAnimationFrame(function tick(time) {
      const passed = Math.min(0.05, (time - last) / 1000);
      last = time;
      setPlay((now) => (now.t < PAIR + (now.pair === PAIRS - 1 ? 1.2 : 0) ? { ...now, t: now.t + passed } : held.current ? now : step(now.pair, 1)));
      request = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(request);
  }, [playing, onScreen]);

  // While paused there is nothing to watch: the pair is there at once, complete.
  const go = (by: 1 | -1) => setPlay((now) => (playing ? step(now.pair, by) : { ...step(now.pair, by), t: PAIR }));

  const at = mix(from, pair, ease(-PASS, 0, t));
  /** The time in the picture of card `i` of the pair that stands at `place`. */
  const timeOf = (place: number, i: number) => {
    if (place === pair) return Math.max(0, Math.min(SECONDS, Math.floor((t - i * SECOND) * PICTURES) / PICTURES));
    return place === from ? SECONDS : 0;
  };

  return (
    <section id="problem" className="scroll-mt-[-4px] bg-gradient-to-b from-canvas via-hero-glow to-canvas pb-20 pt-24 md:pb-28 md:pt-[104px]" style={{ "--card": CARD } as CSSProperties}>
      {/* The arrows stand beside the board; on narrow screens all three buttons are below it. */}
      <div className="relative flex flex-wrap items-center justify-center gap-3 px-3 sm:px-5 lg:flex-nowrap lg:gap-5">
        <button type="button" aria-label="Previous two cards" onClick={() => go(-1)} className={`${round} order-2 lg:order-1`}>
          <Icon d="M10 3 5 8l5 5" />
        </button>
        <div
          role="group"
          aria-label="Storyboard"
          className="pin-board relative order-1 w-full min-w-0 overflow-hidden rounded-[14px] lg:order-2 lg:w-[calc(2*var(--card)+318px)]"
          onPointerEnter={(event) => event.pointerType === "mouse" && (held.current = true)}
          onPointerLeave={() => (held.current = false)}
        >
        <Board />
        {/* On top of the two cards, or between them where there is room. */}
        <div className="relative z-10 flex justify-center pt-9 lg:absolute lg:left-1/2 lg:top-0 lg:-translate-x-1/2">
          <StickyNote>
            <h2 className="font-display text-[28px] font-bold leading-[1.04] tracking-[-0.02em] text-nav-ink md:text-[36px] lg:text-[32px]">
              What’s the <br className="hidden lg:block" />
              <span className="text-accent">problem?</span>
            </h2>
          </StickyNote>
        </div>
        <div ref={line} className="relative flex will-change-transform" style={{ transform: `translateX(${-(at + 1) * 100}%)` }}>
          <svg aria-hidden className="pointer-events-none absolute inset-0 size-full overflow-visible" fill="none">
            <Defs />
            <path d={thread} stroke="#2b1b1f" strokeOpacity="0.25" strokeWidth="3" transform="translate(2 6)" />
            <path d={thread} className="stroke-accent" strokeWidth="3.5" />
          </svg>
          {Array.from({ length: PAIRS + 2 }, (_, n) => {
            const place = n - 1;
            const shown = (place + PAIRS) % PAIRS;
            return (
              <div
                key={place}
                aria-hidden={place !== pair}
                className="flex w-full shrink-0 flex-col items-center justify-center gap-9 px-5 pb-6 pt-14 sm:px-8 md:flex-row md:gap-10 lg:gap-[210px] lg:px-[42px] lg:pb-9 lg:pt-[54px]"
              >
                {[0, 1].map((i) => (
                  <Card key={i} n={shown * 2 + i} t={timeOf(place, i)} />
                ))}
              </div>
            );
          })}
        </div>

        </div>
        <button
          type="button"
          aria-label={playing ? "Pause the storyboard" : "Play the storyboard"}
          onClick={() => setPlaying(!playing)}
          className={`${round} order-3 lg:absolute lg:bottom-8 lg:left-1/2 lg:-translate-x-1/2`}
        >
          <Icon d={playing ? "M5.5 3.5v9M10.5 3.5v9" : "M5.5 3v10l7-5z"} />
        </button>
        <button type="button" aria-label="Next two cards" onClick={() => go(1)} className={`${round} order-4`}>
          <Icon d="m6 3 5 5-5 5" />
        </button>
      </div>
    </section>
  );
}

const Icon = ({ d }: { d: string }) => (
  <svg viewBox="0 0 16 16" aria-hidden className="size-[18px]" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d={d} />
  </svg>
);

/** One card on the thread. Only a card whose picture changes is drawn again. */
const Card = memo(function Card({ n, t }: { n: number; t: number }) {
  const { title, text, answer, alt, draw } = FRAMES[n];
  return (
    <div data-card={n} className={`relative w-full max-w-[460px] rounded-[6px] lg:max-w-[var(--card)] border-2 border-nav-ink shadow-[0_3px_4px_#2b1b1f40,0_12px_22px_#2b1b1f40] p-2.5 pb-4 md:p-3 md:pb-4 ${answer ? "bg-accent text-white" : "bg-white text-nav-ink"}`} style={{ transform: `rotate(${TURNS[n]}deg)` }}>
      <svg aria-hidden width="2" height="2" className="absolute left-1/2 top-[7px] z-10 overflow-visible">
        <PushPin colour={answer ? "white" : "red"} turn={n % 2 ? 9 : -9} />
      </svg>
      <svg viewBox={VIEW} role="img" aria-label={alt} className="block w-full rounded-[3px] border-[2.5px] border-nav-ink">
        <g filter={`url(#hand-${Math.floor(t * 5) % HANDS})`}>{draw(t)}</g>
      </svg>
      <div className="flex gap-3.5 px-1.5 pt-3 md:gap-4">
        <span className={`font-display text-[34px] font-bold leading-[0.9] md:text-[40px] ${answer ? "text-white" : "text-accent"}`}>{n + 1}</span>
        <div>
          <h3 className="font-display text-[19px] font-bold leading-[1.15] md:text-[22px]">{title}</h3>
          <p className={`mt-1 text-[14px] leading-[1.4] md:min-h-[2.8em] md:text-[16px] ${answer ? "text-white" : "text-nav-ink/75"}`}>{text}</p>
        </div>
      </div>
    </div>
  );
});

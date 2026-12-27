"use client";

/**
 * Questions and answers as small cards on the hero's red blueprint sheet, side by side: three on
 * a laptop, two on a tablet, one on a phone. The row glides on without stopping and goes round
 * without a jump (the cards are there twice). The arrows under it move it on or back by one card.
 * It waits while the pointer or the keyboard is on it and while it is off screen; for people who
 * ask for less motion it only moves with the arrows.
 */

import { useEffect, useLayoutEffect, useRef, useState } from "react";

import { QUESTIONS } from "./content";

const SECONDS_PER_CARD = 4; // the gliding speed
const NUDGE_SECONDS = 0.6; // an arrow's move
const SWIPE = 50; // px a finger must travel
const GAP = 20; // px between cards, as gap-5

const focus = "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light";
const round = `flex size-[40px] items-center justify-center rounded-full border-[1.5px] border-white/40 transition-colors duration-200 ease-out hover:bg-white hover:text-ink ${focus}`;

const easeInOut = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - (-2 * x + 2) ** 3 / 2);

export default function Questions() {
  const view = useRef<HTMLDivElement>(null);
  const track = useRef<HTMLDivElement>(null);
  const touch = useRef(0);
  const count = QUESTIONS.length;
  const [perView, setPerView] = useState(3);
  const [step, setStep] = useState(0); // px from one card to the next
  const [held, setHeld] = useState(false);
  const [onScreen, setOnScreen] = useState(false);
  const [still, setStill] = useState(false);
  /** How far the row has travelled, in cards (so a new window size keeps its place), and an arrow's move under way. */
  const offset = useRef(0);
  const nudge = useRef<{ from: number; to: number; start: number } | null>(null);

  useEffect(() => {
    setStill(window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    const watch = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting), { threshold: 0.2 });
    watch.observe(view.current!);
    return () => watch.disconnect();
  }, []);

  // How many cards fit, and how far one step is.
  useLayoutEffect(() => {
    const element = view.current!;
    const measure = () => {
      const width = element.clientWidth;
      const fit = width >= 960 ? 3 : width >= 600 ? 2 : 1;
      setPerView(fit);
      setStep((width - GAP * (fit - 1)) / fit + GAP);
    };
    measure();
    const sizes = new ResizeObserver(measure);
    sizes.observe(element);
    return () => sizes.disconnect();
  }, []);

  // One loop for gliding and for the arrows. The row is drawn straight from here, not by React.
  useEffect(() => {
    if (!step || !onScreen) return;
    const draw = () => {
      const x = ((offset.current % count) + count) % count;
      if (track.current) track.current.style.transform = `translateX(${-x * step}px)`;
    };
    draw();
    let last = performance.now();
    let request = requestAnimationFrame(function tick(time) {
      const seconds = Math.min(0.05, (time - last) / 1000); // a pause of the browser is not caught up
      last = time;
      const move = nudge.current;
      if (move) {
        const k = Math.min(1, (time - move.start) / (NUDGE_SECONDS * 1000));
        offset.current = move.from + (move.to - move.from) * easeInOut(k);
        if (k === 1) nudge.current = null;
      } else if (!held && !still) offset.current += seconds / SECONDS_PER_CARD;
      draw();
      request = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(request);
  }, [step, onScreen, held, still, count]);

  /** One card on (+1) or back (−1), from the nearest card edge. */
  const move = (by: 1 | -1) => {
    const from = nudge.current?.to ?? offset.current;
    const edge = by > 0 ? Math.floor(from + 0.001) : Math.ceil(from - 0.001);
    nudge.current = { from: offset.current, to: edge + by, start: performance.now() };
  };

  const cards = [...QUESTIONS, ...QUESTIONS];

  return (
    <section id="questions" aria-roledescription="carousel" aria-label="Questions and answers" className="scroll-mt-[100px] px-3 pb-4 pt-16 text-white sm:px-5 md:pt-24">
      <div className="mx-auto max-w-[1360px] px-2 sm:px-5">
        <h2 className="m-0 font-display text-[28px] font-bold leading-none md:text-[36px]">Common questions</h2>

        <div
          ref={view}
          className="mt-8 overflow-hidden"
          onPointerEnter={(event) => event.pointerType === "mouse" && setHeld(true)}
          onPointerLeave={() => setHeld(false)}
          onFocus={(event) => event.target.matches(":focus-visible") && setHeld(true)}
          onBlur={() => setHeld(false)}
          onTouchStart={(event) => (touch.current = event.touches[0].clientX)}
          onTouchEnd={(event) => {
            const moved = event.changedTouches[0].clientX - touch.current;
            if (Math.abs(moved) > SWIPE) move(moved < 0 ? 1 : -1);
          }}
        >
          <div ref={track} className="flex gap-5 will-change-transform">
            {cards.map(({ question, answer }, i) => (
              <article
                key={`${i}-${question}`}
                role="group"
                aria-roledescription="slide"
                aria-label={`${(i % count) + 1} of ${count}`}
                aria-hidden={i >= count}
                className="blueprint-sheet shrink-0 rounded-[14px] p-2"
                style={{ width: step ? step - GAP : `calc((100% - ${GAP * (perView - 1)}px) / ${perView})` }}
              >
                <div className="flex h-full flex-col rounded-[8px] border-[1.5px] border-white/50 p-6 md:p-7">
                  <span className="font-display text-[40px] font-bold leading-none tracking-[-0.02em] text-transparent [-webkit-text-stroke:1.5px_#fff]">
                    {String((i % count) + 1).padStart(2, "0")}
                  </span>
                  <h3 className="m-0 mt-5 text-balance font-display text-[20px] font-bold leading-[1.15] md:text-[22px]">{question}</h3>
                  <p className="m-0 mt-3 text-[15px] leading-[1.6] text-white/85">{answer}</p>
                </div>
              </article>
            ))}
          </div>
        </div>

        <div className="mt-8 flex justify-center gap-3">
          <button type="button" aria-label="Previous question" onClick={() => move(-1)} className={round}>
            <Icon d="M10 3 5 8l5 5" />
          </button>
          <button type="button" aria-label="Next question" onClick={() => move(1)} className={round}>
            <Icon d="m6 3 5 5-5 5" />
          </button>
        </div>
      </div>
    </section>
  );
}

const Icon = ({ d }: { d: string }) => (
  <svg viewBox="0 0 16 16" aria-hidden className="size-[18px]" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d={d} />
  </svg>
);

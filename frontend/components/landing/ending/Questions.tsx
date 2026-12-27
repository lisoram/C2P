"use client";

/**
 * Questions and answers on the hero's red blueprint sheet. They slide past one after the other,
 * and go round again. They wait while the pointer or the keyboard is on them, while the section
 * is off screen, after "pause", and for people who ask for less motion.
 */

import { useEffect, useRef, useState, type CSSProperties } from "react";

import { QUESTIONS } from "./content";

const SECONDS = 7;
const SWIPE = 50; // px a finger must travel

const focus = "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white";
const round = `flex size-[42px] items-center justify-center rounded-full border-[1.5px] border-white/60 transition-colors duration-200 ease-out hover:bg-white hover:text-[#a81a1c] ${focus}`;

export default function Questions() {
  const sheet = useRef<HTMLDivElement>(null);
  const touch = useRef(0);
  // `before`: the one sliding out. `side`: 1 when the next comes from the right, -1 from the left.
  const [{ now, before, side }, setSlide] = useState({ now: 0, before: -1, side: 1 });
  const [playing, setPlaying] = useState(true);
  const [held, setHeld] = useState(false);
  const [onScreen, setOnScreen] = useState(false);

  const show = (index: number, from: number) =>
    setSlide((slide) => {
      const next = (index + QUESTIONS.length) % QUESTIONS.length;
      return next === slide.now ? slide : { now: next, before: slide.now, side: from };
    });

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) setPlaying(false);
    const watch = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting), { threshold: 0.4 });
    watch.observe(sheet.current!);
    return () => watch.disconnect();
  }, []);

  useEffect(() => {
    if (!playing || held || !onScreen) return;
    const timer = setTimeout(() => show(now + 1, 1), SECONDS * 1000);
    return () => clearTimeout(timer);
  }, [now, playing, held, onScreen]);

  return (
    <section id="questions" aria-roledescription="carousel" aria-label="Questions and answers" className="scroll-mt-[100px] px-3 py-16 text-white sm:px-5 md:py-24">
      <div
        ref={sheet}
        className="blueprint-sheet relative mx-auto max-w-[1360px] rounded-[14px] p-3 sm:p-5"
        onPointerEnter={(event) => event.pointerType === "mouse" && setHeld(true)}
        onPointerLeave={() => setHeld(false)}
        onFocus={(event) => event.target.matches(":focus-visible") && setHeld(true)}
        onBlur={() => setHeld(false)}
        onTouchStart={(event) => (touch.current = event.touches[0].clientX)}
        onTouchEnd={(event) => {
          const moved = event.changedTouches[0].clientX - touch.current;
          if (Math.abs(moved) > SWIPE) show(now - Math.sign(moved), -Math.sign(moved));
        }}
      >
        <Zones />
        <div className="relative flex flex-col overflow-hidden border-[1.5px] border-white/60">
          <h2 className="m-0 px-5 pt-6 font-display text-[20px] font-bold leading-none sm:px-10 sm:pt-9 md:text-[24px]">Good questions</h2>

          {/* All of them lie in one grid cell, so the sheet is as high as the longest and never jumps. */}
          <div className="grid" aria-live={playing ? "off" : "polite"}>
            {QUESTIONS.map(({ question, answer }, i) => (
              <div
                key={question}
                role="group"
                aria-roledescription="slide"
                aria-label={`${i + 1} of ${QUESTIONS.length}`}
                aria-hidden={i !== now}
                className={`col-start-1 row-start-1 flex flex-col gap-3 px-5 py-8 sm:px-10 md:min-h-[430px] md:flex-row md:items-center md:gap-14 md:py-10 ${
                  i === now ? (before < 0 ? "" : "slide-in") : i === before ? "slide-out" : "invisible"
                }`}
                style={{ "--side": side } as CSSProperties}
              >
                <BigNumber n={i + 1} />
                <div className="min-w-0 flex-1">
                  <h3 className="m-0 max-w-[760px] text-balance font-display text-[30px] font-bold leading-[1.08] tracking-[-0.02em] md:text-[54px]">{question}</h3>
                  <p className="m-0 mt-5 max-w-[660px] text-[16px] leading-[1.6] text-white/90 md:mt-7 md:text-[20px]">{answer}</p>
                </div>
              </div>
            ))}
          </div>

          {/* The sheet's title block */}
          <div className="flex border-t-[1.5px] border-white/60 md:ml-auto md:border-l-[1.5px]">
            <div className="flex flex-1 items-center border-r-[1.5px] border-white/60 px-5 text-[15px] font-medium tabular-nums md:min-w-[190px]">
              Question {now + 1} of {QUESTIONS.length}
            </div>
            <div className="flex items-center gap-2.5 px-4 py-3">
              <button type="button" aria-label="Previous question" onClick={() => show(now - 1, -1)} className={round}>
                <Icon d="M10 3 5 8l5 5" />
              </button>
              <button type="button" aria-label={playing ? "Pause the questions" : "Play the questions"} onClick={() => setPlaying(!playing)} className={round}>
                <Icon d={playing ? "M5.5 3.5v9M10.5 3.5v9" : "M5.5 3v10l7-5z"} />
              </button>
              <button type="button" aria-label="Next question" onClick={() => show(now + 1, 1)} className={round}>
                <Icon d="m6 3 5 5-5 5" />
              </button>
            </div>
          </div>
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

/** The question's number in outline, drawn like a part: centre lines and its height. */
function BigNumber({ n }: { n: number }) {
  return (
    <svg viewBox="0 0 300 330" aria-hidden className="block h-[120px] w-auto self-start md:h-[330px] md:self-center" fill="none" stroke="currentColor" strokeWidth="1.5">
      <path d="M20 165H252M136 8V322" strokeDasharray="26 7 5 7" opacity=".55" />
      <path d="M226 54h62M226 276h62" opacity=".8" />
      <path d="M276 70v190" />
      <path d="M276 54l5 16h-10zM276 276l5-16h-10z" fill="currentColor" stroke="none" />
      <text x="136" y="276" textAnchor="middle" strokeWidth="3" strokeLinejoin="round" className="fill-white/10 font-display text-[317px] font-bold">
        {n}
      </text>
    </svg>
  );
}

/** The letters and numbers round the edge of a drawing sheet, to find a place on it. */
function Zones() {
  const row = "absolute inset-x-5 hidden justify-around text-[11px] leading-[20px] text-white/75 sm:flex";
  const column = "absolute inset-y-5 hidden w-5 flex-col justify-around text-center text-[11px] text-white/75 sm:flex";
  const numbers = [1, 2, 3, 4, 5, 6].map((n) => <span key={n}>{n}</span>);
  const letters = ["A", "B", "C", "D"].map((l) => <span key={l}>{l}</span>);
  return (
    <div aria-hidden>
      <div className={`${row} top-0`}>{numbers}</div>
      <div className={`${row} bottom-0`}>{numbers}</div>
      <div className={`${column} left-0`}>{letters}</div>
      <div className={`${column} right-0`}>{letters}</div>
    </div>
  );
}

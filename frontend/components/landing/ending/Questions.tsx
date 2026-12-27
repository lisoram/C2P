"use client";

/**
 * Questions and answers on a drawing table, seen from above: a pile of the hero's red blueprint
 * sheets between the tools, each with one question and its answer. "Next" slides the top sheet
 * off the table, and the next one lies under it; "back" brings the last one back. After the last
 * question comes the first. With less motion asked for the sheets change at once.
 */

import { useRef, useState } from "react";

import RiseIn from "../RiseIn";
import { QUESTIONS } from "./content";
import Tools from "./Tools";

const COUNT = QUESTIONS.length;
const SWIPE = 45; // px a finger must travel
/** Degrees: no sheet lies quite straight. */
const TURNS = [-0.7, 0.6, -0.3, 0.8, -0.6, 0.4, -0.8, 0.5, -0.4];

const round =
  "z-20 flex size-[42px] shrink-0 items-center justify-center rounded-full border-2 border-nav-ink bg-white text-nav-ink shadow-[0_3px_6px_#0008] transition-colors duration-200 ease-out hover:bg-accent hover:text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light";

export default function Questions() {
  /** `moving`: the sheet that slides off (`by` 1), or the one that `now` comes back over (-1). */
  const [{ now, moving, by }, setPile] = useState<{ now: number; moving: number | null; by: 1 | -1 }>({ now: 0, moving: null, by: 1 });
  const touch = useRef(0);
  const go = (step: 1 | -1) => setPile((pile) => ({ now: (pile.now + step + COUNT) % COUNT, moving: pile.now, by: step }));

  return (
    <section id="questions" aria-label="Common questions" className="scroll-mt-[26px] px-3 pb-6 pt-20 text-white sm:px-5">
      <RiseIn>
        <h2 className="m-0 text-center font-display text-[36px] font-bold leading-none md:text-[46px]">Common questions</h2>
      </RiseIn>

      <div
        className="drawing-table relative mx-auto mt-7 max-w-[1100px] overflow-hidden rounded-[22px]"
        onTouchStart={(event) => (touch.current = event.touches[0].clientX)}
        onTouchEnd={(event) => {
          const moved = event.changedTouches[0].clientX - touch.current;
          if (Math.abs(moved) > SWIPE) go(moved < 0 ? 1 : -1);
        }}
      >
        <Tools />

        <div className="relative flex flex-wrap items-center justify-center gap-x-6 gap-y-6 px-4 pb-6 pt-[70px] sm:px-10 lg:flex-nowrap lg:gap-4 lg:px-0 lg:pb-16 lg:pt-14">
          <button type="button" aria-label="Previous question" onClick={() => go(-1)} className={`${round} order-2 lg:order-1`}>
            <Icon d="M10 3 5 8l5 5" />
          </button>

          {/* All sheets lie in one grid cell, so the pile is as high as the longest and never jumps. */}
          <div aria-live="polite" className="relative order-1 mx-[max(0px,calc(50%-280px))] grid w-full max-w-[560px] lg:order-2 lg:mx-0 lg:w-[500px]">
            <span aria-hidden className="blueprint-sheet absolute inset-0 rotate-[2.2deg] rounded-[4px] brightness-[0.55]" />
            <span aria-hidden className="blueprint-sheet absolute inset-0 rotate-[-1.7deg] rounded-[4px] shadow-[0_2px_10px_#0007] brightness-[0.72]" />
            {QUESTIONS.map(({ question, answer }, i) => {
              const leaves = i === moving && by === 1;
              const returns = i === now && by === -1 && moving !== null;
              const lies = i === now || i === moving;
              return (
                <article
                  key={question}
                  aria-hidden={i !== now}
                  className={`blueprint-sheet col-start-1 row-start-1 min-h-[300px] rounded-[4px] p-2.5 shadow-[0_3px_14px_#0008] sm:min-h-[290px] ${lies ? "" : "invisible"} ${leaves ? "sheet-leaves" : returns ? "sheet-returns" : ""}`}
                  style={{ rotate: `${TURNS[i]}deg`, zIndex: leaves || returns ? 10 : i === now ? 5 : 4 }}
                >
                  <div className="flex h-full flex-col border-[1.5px] border-white/55">
                    <div className="flex-1 p-5 pb-4 sm:p-6 sm:pb-4">
                      <div className="flex items-start gap-4 sm:gap-5">
                        <span aria-hidden className="font-display text-[46px] font-bold leading-[0.85] tracking-[-0.03em] text-transparent [-webkit-text-stroke:1.5px_#fff] sm:text-[60px]">
                          {String(i + 1).padStart(2, "0")}
                        </span>
                        <h3 className="m-0 flex min-h-[40px] flex-1 items-center text-balance font-display text-[22px] font-bold leading-[1.1] tracking-[-0.01em] sm:min-h-[52px] sm:text-[27px]">{question}</h3>
                      </div>
                      <p className="m-0 mt-5 text-[16px] leading-[1.55] text-white/90 sm:text-[17px]">{answer}</p>
                    </div>
                    {/* the sheet's title block */}
                    <div className="flex self-end border-l-[1.5px] border-t-[1.5px] border-white/55 text-[12px] font-medium">
                      <span className="border-r-[1.5px] border-white/55 px-3.5 py-1.5">Rocetri</span>
                      <span className="px-3.5 py-1.5 tabular-nums">
                        Sheet {i + 1} of {COUNT}
                      </span>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>

          <button type="button" aria-label="Next question" onClick={() => go(1)} className={`${round} order-3`}>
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

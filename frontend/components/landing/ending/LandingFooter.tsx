"use client";

/**
 * The end of the page: the name drawn as a part with its size at the top left, then one line
 * of words and the page's links, plain on the dark ground. The name is drawn, rubbed out and drawn again
 * for as long as it is on screen.
 */

import { useEffect, useRef, useState } from "react";

import RiseIn from "../RiseIn";

const focus = "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light";

const PAGE_LINKS = [
  ["#how-it-works", "How it works"],
  ["#problem", "What’s the problem"],
  ["#questions", "Questions"],
];

export default function LandingFooter() {
  const sheet = useRef<HTMLDivElement>(null);
  const [onScreen, setOnScreen] = useState(false);
  useEffect(() => {
    const watch = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting), { threshold: 0.2 });
    watch.observe(sheet.current!);
    return () => watch.disconnect();
  }, []);

  return (
    <footer className="px-3 pb-3 text-ink sm:px-5 sm:pb-5">
      <div ref={sheet}>
        <div className="mx-auto max-w-[1360px]">
          {/* As wide as the line of words; the name fills that width, so both share their edges. */}
          <div className="px-5 pt-2 sm:px-10 sm:pt-3">
            <div className="w-fit max-w-full">
              <Name playing={onScreen} />
              <RiseIn>
                <p className="m-0 mt-5 font-display text-[28px] font-bold leading-[1.08] tracking-[-0.02em] md:text-[40px]">
                  Got a drawing? <span className="whitespace-nowrap">Let’s plan it.</span>
                </p>
              </RiseIn>
            </div>
          </div>

          <div className="flex items-end justify-between gap-6 px-5 pb-6 pt-10 sm:px-10 sm:pb-9">
            <span className="text-[14px] text-muted">© 2026 Rocetri</span>
            <nav aria-label="On this page" className="flex flex-col items-start">
              {PAGE_LINKS.map(([href, text]) => (
                <a key={href} href={href} className={`rounded py-[5px] text-[16px] font-medium transition-colors duration-200 ease-out hover:text-accent-light ${focus}`}>
                  {text}
                </a>
              ))}
            </nav>
          </div>
        </div>
      </div>
    </footer>
  );
}

/**
 * The name in outline, with centre lines and sizes, in its own proportions. The picture is cut
 * at the letters' real edges (117 and 1087), so it lines up with the words under it; the arrows
 * and the centre line keep within those edges. It is drawn at about two thirds of its own size,
 * so the lines and the size's words are drawn a little thicker and larger than they will look.
 */
function Name({ playing }: { playing: boolean }) {
  const style = { animationPlayState: playing ? "running" : "paused" };
  return (
    <svg viewBox="114 14 976 298" aria-hidden className="block w-full" fill="none" stroke="currentColor">
      <g className="name-size text-accent-light" style={style} strokeWidth="2.5">
        <path d="M117 216H1087" strokeDasharray="30 9 6 9" opacity=".55" />
        <path d="M117 78V18M1087 78V18" opacity=".8" />
        <path d="M120 38H462M742 38H1084" />
        <path d="M117 38l26-8v16zM1087 38l-26-8v16z" fill="currentColor" stroke="none" />
        <text x="602" y="49" textAnchor="middle" className="fill-current stroke-none font-display text-[30px] font-bold">drawing → plan</text>
      </g>
      <text
        x="100"
        y="308"
        textLength="1000"
        lengthAdjust="spacingAndGlyphs"
        strokeWidth="3.5"
        strokeLinejoin="round"
        className="name-drawn fill-ink/5 font-display text-[282px] font-bold"
        style={style}
      >
        Rocetri
      </text>
    </svg>
  );
}

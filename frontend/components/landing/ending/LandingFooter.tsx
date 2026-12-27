"use client";

/**
 * The end of the page: the name drawn as a part with its size, then the page's links,
 * plain on the dark ground. The name is drawn, rubbed out and drawn again
 * for as long as it is on screen.
 */

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

const focus = "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light";

const PAGE_LINKS = [
  ["#how-it-works", "How it works"],
  ["#about", "About"],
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
          <div className="flex flex-col items-start justify-between gap-6 px-5 pt-8 sm:px-10 sm:pt-12 md:flex-row md:items-center">
            <p className="m-0 font-display text-[28px] font-bold leading-[1.08] tracking-[-0.02em] md:text-[40px]">Got a drawing? <span className="whitespace-nowrap">Let’s plan it.</span></p>
            <Link
              href="/signup"
              className={`group flex shrink-0 items-center gap-[22px] rounded-lg bg-accent py-3.5 pl-7 pr-[22px] text-[16px] font-semibold text-white transition-colors duration-200 ease-out hover:bg-ink hover:text-nav-ink ${focus}`}
            >
              Get started
              <span className="size-2.5 bg-white transition-colors duration-200 ease-out group-hover:bg-accent" />
            </Link>
          </div>

          <Name playing={onScreen} />

          <div className="flex items-end justify-between gap-6 px-5 pb-6 pt-4 sm:px-10 sm:pb-9">
            <div>
              <span className="block font-display text-[22px] font-bold leading-none">Rocetri</span>
              <span className="mt-2.5 block text-[14px] text-muted">© 2026 Rocetri</span>
            </div>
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

/** The name in outline, with centre lines and sizes. The arrows follow its real edges. */
function Name({ playing }: { playing: boolean }) {
  const style = { animationPlayState: playing ? "running" : "paused" };
  return (
    <svg viewBox="0 0 1200 372" aria-hidden className="mt-2 block w-full px-2 sm:px-6" fill="none" stroke="currentColor">
      <g className="name-size text-accent-light" style={style} strokeWidth="1.5">
        <path d="M30 216H1170" strokeDasharray="26 7 5 7" opacity=".55" />
        <path d="M117 74V22M1087 74V22" opacity=".8" />
        <path d="M120 34H500M704 34H1084" />
        <path d="M117 34l16-5v10zM1087 34l-16-5v10z" fill="currentColor" stroke="none" />
        <text x="602" y="42" textAnchor="middle" className="fill-current stroke-none font-display text-[24px] font-bold">drawing → plan</text>
      </g>
      <text
        x="100"
        y="308"
        textLength="1000"
        lengthAdjust="spacingAndGlyphs"
        strokeWidth="3"
        strokeLinejoin="round"
        className="name-drawn fill-ink/5 font-display text-[282px] font-bold"
        style={style}
      >
        Rocetri
      </text>
    </svg>
  );
}

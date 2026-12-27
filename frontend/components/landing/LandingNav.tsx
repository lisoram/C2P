"use client";

/**
 * The landing page's top bar. It stays on screen and contrasts with what is behind it: dark
 * over the light hero, light over the dark sections (the design's "adaptive surface").
 * On a phone only the logo and "Log in / Sign up" show: the two links just scroll.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

const focus =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light";

/** Half way down the bar, in page px (top-5 + half of h-[67px]): where "behind the bar" is measured. */
const BAR_MIDDLE = 54;

export default function LandingNav() {
  const [overDark, setOverDark] = useState(false);

  useEffect(() => {
    const hero = document.getElementById("top");
    if (!hero) return;
    const next = document.getElementById("dark");
    let observer: IntersectionObserver | undefined;
    const watch = () => {
      observer?.disconnect();
      // The dark part rises over the hero's bottom by its negative top margin: the bar is over
      // dark once that part's top, not the hero's bottom, passes the bar's middle.
      const overlap = next ? Math.max(0, -parseFloat(getComputedStyle(next).marginTop)) : 0;
      // rootMargin is in window pixels, but the page is drawn at --ui-scale (app/globals.css):
      // scale by the page's zoom so the colour still changes there.
      const zoom = document.documentElement.currentCSSZoom || 1;
      observer = new IntersectionObserver(([entry]) => setOverDark(!entry.isIntersecting), {
        rootMargin: `-${(BAR_MIDDLE + overlap) * zoom}px 0px 0px 0px`,
      });
      observer.observe(hero);
    };
    watch();
    // The overlap is larger from md on.
    window.addEventListener("resize", watch);
    return () => {
      window.removeEventListener("resize", watch);
      observer?.disconnect();
    };
  }, []);

  const link = (href: string, label: string) => (
    <a href={href} className={`group hidden flex-col gap-1 rounded pb-0.5 pt-2 text-[14px] font-medium sm:flex ${focus}`}>
      {label}
      <span className="h-0.5 w-full bg-accent opacity-0 transition-opacity duration-200 ease-out group-hover:opacity-100 group-focus-visible:opacity-100" />
    </a>
  );

  return (
    <header className="fixed inset-x-3 top-5 z-10 mx-auto max-w-[1180px]">
      <nav
        aria-label="Main"
        className={`flex h-[67px] items-center gap-2 rounded-[14px] border pl-2.5 pr-2 sm:gap-7 sm:pl-[22px] sm:pr-3 shadow-nav transition-colors duration-200 ease-out ${
          overDark ? "border-nav-ink/15 bg-ink text-nav-ink": "border-bar-line/80 bg-bar text-white"
        }`}
      >
        <a href="#top" className={`flex items-center gap-2 rounded-lg sm:gap-2.5 ${focus}`} aria-label="Rocetri, back to the top">
          <span className="relative block size-9 overflow-hidden rounded-lg sm:size-11">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={overDark ? "/rocetri/rocetri-symbol-light.svg" : "/rocetri/rocetri-symbol.svg"}
              width={40}
              height={40}
              alt=""
              className="absolute left-[2px] top-[2px] size-8 sm:size-10"
            />
          </span>
          <span className="font-display text-[18px] font-bold sm:text-[22px]">Rocetri</span>
        </a>
        <span className="flex-1" />
        {link("#how-it-works", "How it works")}
        {link("#problem", "What’s the problem")}
        <Link
          href="/login"
          className={`group flex items-center gap-2 whitespace-nowrap rounded-lg px-3 py-3 text-[13px] font-semibold sm:gap-3.5 sm:py-[15px] sm:pl-5 sm:pr-4 sm:text-[14px] transition-[color,background-color,box-shadow] duration-200 ease-out hover:bg-accent hover:text-white hover:shadow-glow-button ${
            overDark ? "bg-button-black text-ink" : "bg-white text-nav-ink"
          } ${focus}`}
        >
          Log in / Sign up
          <span className="size-2 bg-accent transition-colors duration-200 ease-out group-hover:bg-ink" />
        </Link>
      </nav>
    </header>
  );
}

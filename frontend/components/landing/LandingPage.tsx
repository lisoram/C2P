/**
 * The public landing page (Figma "Home · dark", 2:37). Its text is the design's.
 * Desktop as designed at 1440 px; narrower, the blocks stack (the design is desktop only).
 * The hero opens with the animation; the headline and then the button rise in under it, unless
 * less motion is asked for.
 */

import Link from "next/link";

import HeroAnimation from "./hero/HeroAnimation";
import LandingNav from "./LandingNav";
import RedirectIfLoggedIn from "./RedirectIfLoggedIn";
import HowItWorks from "./steps/HowItWorks";

const focus =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light";

/** The page's column: 1180 px with 24 px sides, as the design. */
const column = "mx-auto w-full max-w-[1180px] px-6";
const heading = "font-display text-[32px] font-bold md:text-[40px]";

export default function LandingPage() {
  return (
    <div id="landing" className="bg-canvas font-sans leading-[normal] text-ink">
      <RedirectIfLoggedIn />
      <LandingNav />

      <main>
        <section
          id="top"
          className="flex flex-col items-center bg-gradient-to-b from-hero-top via-hero-middle via-[26%] to-hero-bottom px-6 pb-14 pt-[136px] text-nav-ink"
        >
          {/* The first screen: the animation, then the headline, then the button. */}
          <div className="flex w-full flex-col items-center">
            <HeroAnimation />
            <h1 className="mt-14 text-center font-display text-[clamp(2rem,calc(4.4vw/var(--ui-scale)),3.5rem)] font-bold leading-[1.02] tracking-[-0.03em] motion-safe:animate-enter-headline">
              From drawing to <span className="block text-accent md:inline">process plan</span>
            </h1>
            <Link
              href="/signup"
              className={`group mt-9 flex items-center gap-[22px] rounded-lg bg-button-black py-3.5 pl-7 pr-[22px] text-[16px] font-semibold text-ink transition-[background-color,box-shadow] duration-200 ease-out hover:bg-accent hover:shadow-glow-button motion-safe:animate-enter-button ${focus}`}
            >
              Get started
              <span className="size-2.5 bg-accent transition-colors duration-200 ease-out group-hover:bg-ink" />
            </Link>
          </div>
        </section>

        <HowItWorks />

        <section id="about" className={`${column} flex flex-col gap-8 border-b border-line pb-24 pt-24 md:flex-row md:pb-36 md:pt-40`}>
          <h2 className={`${heading} md:w-[400px] md:shrink-0`}>
            About <span className="text-accent-light">Rocetri</span>
          </h2>
          <p className="min-w-0 flex-1 text-[17px] leading-[1.7] md:text-[19px]">
            Rocetri helps turn engineering drawings into machining plans. It works with the tools and machines a shop
            actually owns, and a person checks the data and approves the plan.
          </p>
        </section>
      </main>

      <footer className={`${column} py-7`}>
        <div className="flex items-center gap-2">
          <span className="relative block size-9 overflow-hidden rounded-[7px] bg-ink">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/rocetri/rocetri-symbol-light.svg" width={33} height={33} alt="" className="absolute left-[1.6px] top-[1.6px]" />
          </span>
          <span className="font-display text-[18px] font-bold text-muted">Rocetri</span>
        </div>
      </footer>
    </div>
  );
}

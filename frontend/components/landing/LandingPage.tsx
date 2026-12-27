/**
 * The public landing page (Figma "Home · dark", 2:37). Its text is the design's.
 * Desktop as designed at 1440 px; narrower, the blocks stack (the design is desktop only).
 * The hero opens with the animation; the headline and then the button rise in under it, unless
 * less motion is asked for.
 */

import Link from "next/link";

import LandingFooter from "./ending/LandingFooter";
import Questions from "./ending/Questions";
import HeroAnimation from "./hero/HeroAnimation";
import LandingNav from "./LandingNav";
import Storyboard from "./problem/Storyboard";
import RedirectIfLoggedIn from "./RedirectIfLoggedIn";
import HowItWorks from "./steps/HowItWorks";

const focus =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light";

export default function LandingPage() {
  return (
    <div id="landing" className="bg-canvas font-sans leading-[normal] text-ink">
      <RedirectIfLoggedIn />
      <LandingNav />

      <main>
        <section
          id="top"
          className="flex flex-col items-center bg-gradient-to-b from-hero-top via-hero-middle via-[26%] to-hero-bottom px-6 pb-24 pt-[136px] md:pb-28 text-nav-ink"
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

        {/* The dark part lies over the hero's end with round corners; its red glow comes back behind the storyboard. */}
        <div id="dark" className="relative isolate -mt-10 rounded-t-[32px] bg-gradient-to-b from-hero-glow via-canvas via-[800px] to-canvas md:-mt-14 md:rounded-t-[56px]">
          <HowItWorks />
          <Storyboard />
        </div>

        <Questions />
      </main>

      <LandingFooter />
    </div>
  );
}

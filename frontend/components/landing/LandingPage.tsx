/**
 * The public landing page (Figma "Home · dark", 2:37). All its text is the design's; the
 * values in the preview card are the example gear of the animation, not a real reading.
 * Desktop as designed at 1440 px; narrower, the blocks stack (the design is desktop only).
 * The hero fades in and rises once when the page opens, unless less motion is asked for; it
 * can be clicked from the start.
 */

import Link from "next/link";

import HeroAnimation from "./hero/HeroAnimation";
import LandingNav from "./LandingNav";
import RedirectIfLoggedIn from "./RedirectIfLoggedIn";

const focus =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light";

const PREVIEW = [
  ["Outer diameter", "52 mm, 0 / −0.12"],
  ["Face width", "14 mm, ±0.1"],
  ["Bore", "16 H7, +0.018 / 0"],
  ["Teeth", "24, module 2"],
];

const STEPS = [
  ["1. Upload the drawing", "Dimensions, threads, material and notes are read from it."],
  ["2. Check and correct", "Fix values by hand or ask the assistant, then confirm."],
  ["3. Plan the machining", "Pick your available tools, review the steps and download the report."],
];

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
          className="flex flex-col items-center gap-11 bg-gradient-to-b from-hero-top via-hero-middle via-[26%] to-hero-bottom px-6 pb-[72px] pt-[129px] text-nav-ink"
        >
          <div className="flex flex-col items-center gap-[22px] text-center motion-safe:animate-enter-headline">
            <p className="flex items-center gap-2.5 text-[14px] font-semibold">
              <span className="size-2 shrink-0 bg-accent" />
              Computer-Aided Process Planning
            </p>
            <h1 className="font-display text-[clamp(2rem,calc(10.5vw/var(--ui-scale)),4.75rem)] font-bold leading-[1.02] tracking-[-0.03em]">
              From drawing to <span className="block text-accent">process plan</span>
            </h1>
            <p className="max-w-[640px] text-[17px] leading-[1.55] md:text-[19px]">
              Upload an engineering drawing, check what was read, and get machining steps planned around your own tools
              and machines.
            </p>
            <Link
              href="/signup"
              className={`group flex items-center gap-[22px] rounded-lg bg-button-black py-[17px] pl-7 pr-[22px] text-[16px] font-semibold text-ink transition-[background-color,box-shadow] duration-200 ease-out hover:bg-accent hover:shadow-glow-button ${focus}`}
            >
              Get started
              <span className="size-2.5 bg-accent transition-colors duration-200 ease-out group-hover:bg-ink" />
            </Link>
          </div>

          <HeroAnimation />

          <div className="flex w-full max-w-[940px] flex-col gap-3.5 rounded-[18px] border border-line bg-canvas p-3 text-[14px] text-ink shadow-preview motion-safe:animate-enter-preview md:flex-row md:p-[18px]">
            <div className="min-w-0 flex-1 rounded-xl border border-line bg-surface px-5 py-2">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-line text-muted">
                    <th className="py-3.5 text-left font-normal">Dimension</th>
                    <th className="py-3.5 text-right font-normal">Value read</th>
                  </tr>
                </thead>
                <tbody>
                  {PREVIEW.map(([name, value]) => (
                    <tr key={name} className="border-b border-line last:border-b-0">
                      <td className="py-3.5">{name}</td>
                      <td className="py-3.5 text-right">{value}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="flex flex-col gap-3.5 rounded-xl border border-line bg-surface p-[22px] md:w-[300px] md:shrink-0">
              <p className="font-semibold text-accent-light">You stay in control</p>
              <p className="leading-[1.55]">Nothing is used for planning until you have checked and confirmed it.</p>
            </div>
          </div>
        </section>

        <section
          id="how-it-works"
          className="bg-gradient-to-b from-hero-glow via-canvas via-[47%] to-canvas pb-10 pt-[104px]"
        >
          <div className={`${column} flex flex-col gap-8`}>
            <h2 className={heading}>How it works</h2>
            <ol className="flex flex-col gap-[18px] md:flex-row">
              {STEPS.map(([title, body]) => (
                <li
                  key={title}
                  className="flex min-w-0 flex-1 flex-col gap-3.5 rounded-[14px] border border-line bg-surface p-[26px] transition-[border-color,box-shadow] duration-200 ease-out hover:border-accent hover:shadow-glow-card"
                >
                  <span className="size-3 bg-accent" />
                  <h3 className="text-[19px] font-semibold">{title}</h3>
                  <p className="text-[15px] leading-[1.6] text-muted">{body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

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

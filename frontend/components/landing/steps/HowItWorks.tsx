"use client";

/**
 * "How it works": five cards, one for each page of the app, that play by themselves and start
 * again after the last. A card rises from below, plays its page's story and leaves upwards as the
 * next one rises; its words slide in from their own side and back out that way, and the sides
 * swap each time. It plays
 * only while it is on screen; clicking it (or Enter / Space) pauses and plays it, as in the hero.
 * With reduced motion the cards simply stand under each other, finished.
 */

import { useEffect, useRef, useState, type ComponentType, type CSSProperties } from "react";

import { clamp, ease } from "../hero/timeline";
import RiseIn from "../RiseIn";
import { STEPS } from "./content";
import NutView from "./NutView";
import PartModelPage from "./pages/PartModelPage";
import PlanPage from "./pages/PlanPage";
import ShopPage from "./pages/ShopPage";
import UploadPage from "./pages/UploadPage";
import VerifyPage from "./pages/VerifyPage";
import { AppFrame, WINDOW, type PageProps } from "./parts";

const PAGES: ComponentType<PageProps>[] = [UploadPage, VerifyPage, PartModelPage, ShopPage, PlanPage];
const PART_MODEL = 2;
/** Words on the left keep this far from the edge (side by side only). */
const INSET = 48;
/** The window is never drawn larger than this share of its design size. */
const MAX_SCALE = 0.9;
/** How far the words travel as they slide in from their side, and out again. */
const SLIDE = 200;

/** How long each card takes, in seconds. This is the speed of the whole section. */
const SECONDS = [6, 8.5, 7, 7, 8.5];
/** Near its end a card rests, finished, for this long (included in the time above). */
const REST = 1;
const REST_FROM = 0.915;
const REST_TO = 0.925;

/** Moves `t` on by some seconds. `t` counts cards: 1.5 is half way through Verify. */
function advance(t: number, seconds: number): number {
  const card = Math.floor(t);
  const p = t - card;
  const resting = p >= REST_FROM && p < REST_TO;
  const speed = resting ? (REST_TO - REST_FROM) / REST : (1 - (REST_TO - REST_FROM)) / (SECONDS[card] - REST);
  return (t + speed * seconds) % PAGES.length;
}

/** The moment shown with reduced motion: near the end, before anything leaves. */
const FINISHED = [0.8, 0.96, 0.96, 0.96, 0.96];

export default function HowItWorks() {
  const place = useRef<HTMLDivElement>(null);
  /** Which card, and how far through it. */
  const [t, setT] = useState(0);
  /** The very first card has none before it to see off. */
  const [first, setFirst] = useState(true);
  const [playing, setPlaying] = useState(true);
  const [onScreen, setOnScreen] = useState(false);
  const [still, setStill] = useState(false);
  const [fit, setFit] = useState({ narrow: false, stacked: false, scale: 0.8 });

  useEffect(() => {
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setStill(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  // The window is as large as the place beside (or, stacked, under) the words allows.
  useEffect(() => {
    const element = place.current;
    if (!element) return;
    const measure = () => {
      const stacked = element.clientWidth < 860;
      const narrow = element.clientWidth < 600;
      const size = narrow ? WINDOW.narrow : WINDOW.wide;
      const across = stacked ? element.clientWidth : element.clientWidth - 360 - INSET;
      const down = still ? Infinity : element.clientHeight - (stacked ? 168 : 0);
      setFit({ narrow, stacked, scale: Math.max(0.3, Math.min(across / size.width, down / size.height, MAX_SCALE)) });
    };
    const sizes = new ResizeObserver(measure);
    sizes.observe(element);
    return () => sizes.disconnect();
  }, [still]);

  // It waits until a good part of it can be seen, so nobody misses the beginning.
  useEffect(() => {
    if (!place.current) return;
    const seen = new IntersectionObserver(([entry]) => setOnScreen(entry.intersectionRatio > 0.45), { threshold: [0, 0.45, 0.5] });
    seen.observe(place.current);
    return () => seen.disconnect();
  }, [still]);

  useEffect(() => {
    if (still || !playing || !onScreen) return;
    let last = performance.now();
    let request = requestAnimationFrame(function tick(time) {
      const seconds = clamp((time - last) / 1000, 0, 0.05); // a pause of the browser is not caught up
      last = time;
      setT((now) => advance(now, seconds));
      request = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(request);
  }, [still, playing, onScreen]);
  useEffect(() => {
    if (t > 0.5) setFirst(false);
  }, [t]);

  const cards = PAGES.map((Page, i) => {
    // Counted round the loop: while the last card leaves, the first is already on its way (p < 0).
    let p = t - i;
    if (p > PAGES.length - 0.5) p -= PAGES.length;
    if (p < -0.5) p += PAGES.length;
    if (still) p = FINISHED[i];
    const enter = still ? 1 : first && i === 0 ? ease(0, 0.14, p) : ease(-0.07, 0.11, p);
    const leave = still ? 0 : first && i === PAGES.length - 1 && t < 0.5 ? 1 : ease(0.93, 1.03, p);
    return <Slide key={STEPS[i].page} index={i} p={p} enter={enter} leave={leave} still={still} Page={Page} {...fit} />;
  });

  return (
    // The heading and a whole card fit one screen together, so the menu's link lands on the heading.
    <section id="how-it-works" className="relative pt-24">
      <RiseIn>
        <h2 className="px-6 text-center font-display text-[36px] font-bold leading-none md:text-[52px]">How it works</h2>
      </RiseIn>
      <RiseIn delay={120}>
        <p className="mx-auto mt-4 max-w-[680px] px-6 text-center text-[16px] leading-[1.55] text-muted md:text-[18px]">One drawing, five steps. You check each one before the next.</p>
      </RiseIn>

      {still ? (
        <div ref={place} className="mx-auto flex max-w-[1240px] flex-col gap-20 px-6 py-20">{cards}</div>
      ) : (
        // What the screen has left under the heading (about 224 px with its spacing); the cards
        // come from below its edge.
        <div className="relative mt-8 h-[max(420px,calc(var(--full-h)-232px))] overflow-hidden px-4 pb-10 pt-8 sm:px-6">
          <div ref={place} className="relative mx-auto h-full max-w-[1360px]">{cards}</div>
          <button
            type="button"
            onClick={() => setPlaying(!playing)}
            aria-label={playing ? "Pause the story" : "Play the story"}
            className="absolute inset-2 z-20 cursor-default rounded-xl focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light"
          />
        </div>
      )}
    </section>
  );
}

type SlideProps = {
  index: number;
  p: number;
  enter: number;
  leave: number;
  still: boolean;
  narrow: boolean;
  stacked: boolean;
  scale: number;
  Page: ComponentType<PageProps>;
};

function Slide({ index, p, enter, leave, still, narrow, stacked, scale, Page }: SlideProps) {
  const { title, lines } = STEPS[index];
  const wordsLeft = index % 2 === 0;
  const side = wordsLeft ? -1 : 1;
  const away = 1 - enter;
  const visible = enter > 0 && leave < 1;
  const size = narrow ? WINDOW.narrow : WINDOW.wide;

  /**
   * The words slide in from their own side, line after line, and slide back out that way.
   * They leave only once the card's rest is over, so they never stop half way out.
   */
  const line = (n: number): CSSProperties => {
    const k = still ? 1 : ease(n * 0.04, 0.16 + n * 0.04, p);
    const from = REST_TO + 0.003 + n * 0.01;
    const out = still ? 0 : ease(from, from + 0.05, p);
    return { opacity: k * (1 - out), transform: `translateX(${side * ((1 - k) + out) * SLIDE}px)` };
  };

  return (
    <div
      className={`flex w-full gap-10 ${still ? "" : "absolute inset-0"} ${stacked ? "flex-col gap-4" : wordsLeft ? "flex-row items-center" : "flex-row-reverse items-center"}`}
      style={{ visibility: visible ? "visible" : "hidden", zIndex: enter < 1 ? PAGES.length : index }}
    >
      {/* Side by side the words are never taller than the place: what does not fit is taken from the ring under them. */}
      <div className={`relative ${stacked ? "h-[152px]" : "flex max-h-full w-[320px] shrink-0 flex-col"}`} style={wordsLeft && !stacked ? { marginLeft: INSET } : undefined}>
        <h3 className="font-display text-[26px] font-bold leading-[1.05] lg:text-[42px]" style={line(0)}>
          {title}
        </h3>
        {lines.map((text, n) => (
          <p key={text} className="mt-2 text-[14px] leading-[1.45] text-muted lg:mt-4 lg:text-[17px] lg:leading-[1.55]" style={line(n + 1)}>
            {text}
          </p>
        ))}
        {index === PART_MODEL && !stacked && <NutView p={p} className="-ml-10 -mt-6 block h-[300px] min-h-[120px] w-[400px] shrink" />}
      </div>
      <div className="flex min-w-0 flex-1 items-start justify-center lg:items-center" style={{ perspective: 1500 }}>
        <div
          className="shrink-0"
          style={{
            width: size.width * scale,
            height: size.height * scale,
            opacity: ease(0, 0.35, enter) * (1 - leave),
            transform: `translateY(${away * 85 - leave * 22}%) rotateX(${away * 38 - leave * 14}deg) rotateZ(${side * away * -5}deg) scale(${1 - away * 0.2 - leave * 0.1})`,
          }}
        >
          <div style={{ ...size, transform: `scale(${scale})`, transformOrigin: "0 0" }}>
            {visible && (
              <AppFrame step={index} narrow={narrow}>
                <Page p={p} narrow={narrow} />
              </AppFrame>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

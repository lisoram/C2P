"use client";

/**
 * The hero's animation: a gear goes from sketch to blueprint, is cut on a machine and ends up
 * running in an engine. The buttons under it jump to a step; Pause stops it. With reduced motion
 * it stands still on the engine until someone presses Play. Without WebGL 2 it shows the
 * finished blueprint and no buttons.
 */

import { useEffect, useRef, useState } from "react";

import { createPlayer, type Player } from "./player";
import { progress, STEPS } from "./timeline";

const focus =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent-light";
const layer = "pointer-events-none absolute inset-0 size-full";
const button = `min-h-11 rounded-lg bg-surface text-[13px] font-medium transition-colors duration-200 ease-out hover:text-ink md:min-h-9 ${focus}`;

export default function HeroAnimation() {
  const stage = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLCanvasElement>(null);
  const scene = useRef<HTMLCanvasElement>(null);
  const lines = useRef<HTMLCanvasElement>(null);
  const bars = useRef<(HTMLSpanElement | null)[]>([]);
  const player = useRef<Player | null>(null);
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [canPlay, setCanPlay] = useState(true);

  useEffect(() => {
    if (!stage.current || !sheet.current || !scene.current || !lines.current) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const created = createPlayer(
      { stage: stage.current, sheet: sheet.current, scene: scene.current, lines: lines.current },
      {
        still,
        // Every frame: the bars are set directly, so React only renders when the step changes.
        onFrame: (now, current) => {
          setStep(current);
          STEPS.forEach(({ start, end }, i) => {
            const bar = bars.current[i];
            if (bar) bar.style.transform = `scaleX(${progress(start, end, now)})`;
          });
        },
      },
    );
    player.current = created;
    setPlaying(created.canPlay && !still);
    setCanPlay(created.canPlay);
    return () => {
      created.dispose();
      player.current = null;
    };
  }, []);

  const toggle = () => {
    player.current?.play(!playing);
    setPlaying(!playing);
  };

  return (
    <div className="flex w-full flex-col items-center gap-2">
      <div
        ref={stage}
        role="img"
        aria-label="A gear is sketched, becomes a blueprint with tolerances, is cut on a machine, then turns inside a running engine."
        className="relative h-[clamp(280px,calc(var(--full-h)-420px),calc(100vw/var(--ui-scale)))] w-full max-w-[1280px] md:h-[clamp(270px,calc(var(--full-h)-347px),520px)]"
      >
        <canvas ref={sheet} className={layer} />
        <canvas ref={scene} className={layer} />
        <canvas ref={lines} className={layer} />
      </div>

      {canPlay && (
        <div role="group" aria-label="Animation" className="flex w-full max-w-[620px] gap-1 rounded-xl border border-line bg-canvas p-1">
          {STEPS.map(({ name }, i) => (
            <button
              key={name}
              type="button"
              aria-current={i === step ? "step" : undefined}
              onClick={() => player.current?.goTo(i)}
              className={`${button} relative flex-auto overflow-hidden px-1 ${i === step ? "text-ink" : "text-muted"}`}
            >
              {name}
              <span
                ref={(element) => {
                  bars.current[i] = element;
                }}
                className="absolute inset-x-0 bottom-0 h-[3px] origin-left scale-x-0 bg-accent"
              />
            </button>
          ))}
          <button type="button" onClick={toggle} className={`${button} w-14 shrink-0 text-ink`}>
            {playing ? "Pause" : "Play"}
          </button>
        </div>
      )}
    </div>
  );
}

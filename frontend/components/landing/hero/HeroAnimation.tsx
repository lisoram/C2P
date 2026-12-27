"use client";

/**
 * The hero's animation: a gear goes from sketch to blueprint, is cut on a machine and ends up
 * running in an engine, the engine in a car that drives off. Then it starts again. Clicking it (or Enter / Space) pauses and plays it;
 * nothing on screen says so. With reduced motion it stands still on the car until it is
 * clicked. Without WebGL 2 it shows the finished blueprint.
 */

import { useEffect, useRef, useState } from "react";

import { createPlayer, type Player } from "./player";

const layer = "pointer-events-none absolute inset-0 size-full";

export default function HeroAnimation() {
  const stage = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLCanvasElement>(null);
  const scene = useRef<HTMLCanvasElement>(null);
  const lines = useRef<HTMLCanvasElement>(null);
  const player = useRef<Player | null>(null);
  const [playing, setPlaying] = useState(true);
  const [canPlay, setCanPlay] = useState(true);

  useEffect(() => {
    if (!stage.current || !sheet.current || !scene.current || !lines.current) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const created = createPlayer(
      { stage: stage.current, sheet: sheet.current, scene: scene.current, lines: lines.current },
      still,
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
    // On a phone the height is what the first screen has left after the bar, the headline and the
    // button. Wider, the animation takes most of the first screen and the button may fall below it.
    <div
      ref={stage}
      className="relative h-[clamp(280px,calc(var(--full-h)-438px),calc(100vw/var(--ui-scale)))] w-full max-w-[1280px] md:h-[clamp(320px,calc(var(--full-h)-290px),760px)]"
    >
      <div
        role="img"
        aria-label="A gear is sketched, becomes a blueprint with tolerances, is cut on a machine, turns inside a running engine, and the engine drives a car."
      >
        <canvas ref={sheet} className={layer} />
        <canvas ref={scene} className={layer} />
        <canvas ref={lines} className={layer} />
      </div>
      {canPlay && (
        <button
          type="button"
          onClick={toggle}
          aria-label={playing ? "Pause the animation" : "Play the animation"}
          className="absolute inset-0 size-full cursor-default rounded-xl focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        />
      )}
    </div>
  );
}

/**
 * When everything in the hero animation happens. Two clocks are used:
 * - real time (`now`): seconds since the loop started. The sketch and the blueprint use it.
 * - scene time (`sceneTime(now)`): the same clock, but it stands still while the blueprint is
 *   read. The camera and the 3D scenes use it, so the pause can change without moving them.
 */

/** How long the finished blueprint is held for reading, in seconds. */
const HOLD = 4;
const HOLD_FROM = 5.5;

export type Step = { name: string; start: number; end: number; still: number };

/** The steps under the animation, in real time. `still` is the frame shown when it is paused. */
export const STEPS: Step[] = [
  { name: "Sketch", start: 0, end: 4.4, still: 4.3 },
  { name: "CAD", start: 4.4, end: 11.3, still: 9.3 },
  { name: "Machining", start: 11.3, end: 16.4, still: 14.6 },
  { name: "Gear", start: 16.4, end: 18.3, still: 17.7 },
  { name: "Engine", start: 18.3, end: 24, still: 21.4 },
];

export const LOOP = STEPS[STEPS.length - 1].end;

/** The complete blueprint: shown alone where the browser has no WebGL. */
export const BLUEPRINT_STILL = 9.3;

export function sceneTime(now: number): number {
  if (now < HOLD_FROM) return now;
  return now < HOLD_FROM + HOLD ? HOLD_FROM : now - HOLD;
}

export const clamp = (x: number, low = 0, high = 1) => Math.min(high, Math.max(low, x));
/** 0 before `from`, 1 after `to`, even in between. */
export const progress = (from: number, to: number, t: number) => clamp((t - from) / (to - from));
/** The same, starting and stopping softly. */
export const ease = (from: number, to: number, t: number) => {
  const x = progress(from, to, t);
  return x * x * (3 - 2 * x);
};
export const mix = (a: number, b: number, k: number) => a + (b - a) * k;

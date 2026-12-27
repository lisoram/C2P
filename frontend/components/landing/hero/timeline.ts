/**
 * When everything in the hero animation happens. Two clocks are used:
 * - real time (`now`): seconds since the loop started. The sketch and the blueprint use it.
 * - scene time (`sceneTime(now)`): the same clock, but it stands still while the blueprint is
 *   read. The camera and the 3D scenes use it, so the pause can change without moving them.
 */

/** How long the finished blueprint is held for reading, in seconds. */
const HOLD = 4;
const HOLD_FROM = 5.5;

/**
 * The scenes, in real time:
 *   0 to 4.4 sketch, to 11.3 blueprint, to 16.4 machining, to 18.3 finished gear, to 22.6 engine,
 *   to 29.6 car.
 */
export const LOOP = 29.6;

/** The car on the road: shown alone when less motion is asked for. */
export const FINAL_STILL = 27;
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

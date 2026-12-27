/** Repeatable "random" numbers, so the drawing looks hand-made but is the same every time. */
let state = 11;
const next = () => (state = (state * 16807) % 2147483647) / 2147483647;

const TABLE = Float32Array.from({ length: 4096 }, next);
/** The i-th random number, 0 to 1. */
export const random = (i: number) => TABLE[i & 4095];

/** A smooth wobble along a line: takes 0 to 1, gives roughly -1 to 1. */
export function wobble(): (u: number) => number {
  const waves = Array.from({ length: 5 }, (_, i) => ({
    size: (next() - 0.5) / (1 + i * 0.4),
    phase: next() * Math.PI * 2,
    turns: 0.6 + i * 1.1 + next(),
  }));
  return (u) => waves.reduce((sum, w) => sum + w.size * Math.sin(w.turns * u * Math.PI * 2 + w.phase), 0);
}

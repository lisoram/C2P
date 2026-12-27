/**
 * The hand sketch: centre lines, light circles, the teeth, then the section view. Every line is
 * drawn as many small marks that skip the low spots of the paper, like a pencil. When the
 * blueprint comes, the lines pull straight and turn white where the sheet has passed.
 */

import type { Camera } from "./camera";
import {
  BORE_RADIUS, FACE_WIDTH, gearOutline, HALF_KEYWAY, HALF_WEB, HUB_RADIUS, KEYWAY_ANGLE, KEYWAY_TOP, PITCH_RADIUS,
  RIM_RADIUS, ROOT_RADIUS, TEETH, TIP_RADIUS,
} from "./gear";
import { TAU } from "./math";
import { COLOUR } from "./palette";
import { random, wobble } from "./random";
import { clamp, ease, mix, progress } from "./timeline";

type Point = [number, number];
type Line = (u: number) => Point;
type Stroke = {
  line: Line;
  start: number;
  end: number;
  width: number;
  alpha: number;
  /** How far the hand strays, in mm. */
  stray: number;
  /** Points along the line. */
  detail: number;
  /** Construction line: fades once the drawing is clean. */
  construction?: boolean;
  /** Part of the section view, which needs a wide stage. */
  section?: boolean;
  wx: (u: number) => number;
  wy: (u: number) => number;
};

/** Centre of the section view, right of the front view (mm). */
export const SECTION_X = 48;

const segment = (x0: number, y0: number, x1: number, y1: number): Line => (u) => [mix(x0, x1, u), mix(y0, y1, u)];
/** An arc; by default a little more than a full turn, as a hand-drawn circle overlaps itself. */
const arc = (r: number, from: number, sweep = TAU + 0.25): Line => (u) => [r * Math.cos(from + u * sweep), r * Math.sin(from + u * sweep)];

function path(points: Point[]): Line {
  const reached = [0];
  for (let i = 1; i < points.length; i++)
    reached.push(reached[i - 1] + Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]));
  return (u) => {
    const at = u * reached[reached.length - 1];
    let i = 1;
    while (i < reached.length - 1 && reached[i] < at) i++;
    const k = clamp((at - reached[i - 1]) / (reached[i] - reached[i - 1] || 1));
    return [mix(points[i - 1][0], points[i][0], k), mix(points[i - 1][1], points[i][1], k)];
  };
}

const strokes: Stroke[] = [];
const add = (line: Line, start: number, end: number, width: number, alpha: number, more: Partial<Stroke> = {}) =>
  strokes.push({ line, start, end, width, alpha, stray: 0.5, detail: 70, wx: wobble(), wy: wobble(), ...more });

// Front view: centre lines and light circles, then the teeth twice (a firm line and a faint one).
const light = { construction: true, stray: 0.35 };
add(segment(-33, 0, 33, 0), 0.3, 0.5, 0.8, 0.5, { construction: true });
add(segment(0, 31, 0, -31), 0.55, 0.75, 0.8, 0.5, { construction: true });
add(arc(TIP_RADIUS, 2), 0.85, 1.15, 0.8, 0.42, light);
add(arc(PITCH_RADIUS, 0.6), 1.18, 1.42, 0.7, 0.3, light);
add(arc(ROOT_RADIUS, 4), 1.45, 1.68, 0.8, 0.38, light);
add(arc(TIP_RADIUS + 0.3, 3, -3.4), 1.7, 1.8, 0.7, 0.3, { construction: true });
const outline = gearOutline(TEETH).map(([x, y]): Point => [-y, x]); // a quarter turn: starts at the top
const teeth = path([...outline, outline[0]]);
add(teeth, 1.85, 3.2, 1.35, 0.95, { detail: 760, stray: 0.32 });
add((u) => teeth(u * 0.98), 1.95, 3.3, 0.8, 0.35, { detail: 760, stray: 0.6 });
add(arc(RIM_RADIUS, 1), 3.22, 3.34, 1, 0.7);
add(arc(HUB_RADIUS, 5), 3.36, 3.45, 1, 0.7);
add(arc(BORE_RADIUS, TAU / 4 + KEYWAY_ANGLE, TAU - 2 * KEYWAY_ANGLE), 3.46, 3.55, 1.3, 0.95);
const K = HALF_KEYWAY;
add(path([[-K, 7.6], [-K, KEYWAY_TOP], [K, KEYWAY_TOP], [K, 7.6]]), 3.56, 3.62, 1.3, 0.95);

// Section view: outline and steps, then hatching wherever metal is cut.
const F = FACE_WIDTH / 2;
const T = TIP_RADIUS;
const edges: [number, number, number, number][] = [
  [-F, -T - 0.5, -F, T + 0.5], [F, T + 0.5, F, -T - 0.5], [-F - 0.6, T, F + 0.6, T], [F + 0.6, -T, -F - 0.6, -T],
  [-F, ROOT_RADIUS, F, ROOT_RADIUS], [F, -ROOT_RADIUS, -F, -ROOT_RADIUS], [-F, BORE_RADIUS, F, BORE_RADIUS], [F, -BORE_RADIUS, -F, -BORE_RADIUS],
];
for (const s of [1, -1])
  for (const x of [-1, 1])
    edges.push(
      [x * F, s * RIM_RADIUS, x * HALF_WEB, s * RIM_RADIUS],
      [x * HALF_WEB, s * RIM_RADIUS, x * HALF_WEB, s * HUB_RADIUS],
      [x * HALF_WEB, s * HUB_RADIUS, x * F, s * HUB_RADIUS],
    );
edges.forEach(([x0, y0, x1, y1], i) =>
  add(segment(x0 + SECTION_X, y0, x1 + SECTION_X, y1), 3.65 + i * 0.02, 3.67 + i * 0.02, 1.1, 0.9, { section: true, stray: 0.3 }),
);

const cutAreas: [halfWidth: number, bottom: number, top: number][] = [
  [F, RIM_RADIUS, ROOT_RADIUS], [HALF_WEB, HUB_RADIUS, RIM_RADIUS], [F, BORE_RADIUS, HUB_RADIUS],
];
const hatching: [number, number, number, number][] = [];
for (const s of [1, -1])
  for (const [half, bottom, top] of cutAreas)
    for (let k = -half - (top - bottom); k < half; k += 2) {
      const from = Math.max(0, -half - k);
      const to = Math.min(top - bottom, half - k);
      const base = s > 0 ? bottom : -top;
      if (to - from > 0.5) hatching.push([k + from, base + from, k + to, base + to]);
    }
hatching.forEach(([x0, y0, x1, y1], i) => {
  const at = 4.06 + (i * 0.29) / hatching.length;
  add(segment(x0 + SECTION_X, y0, x1 + SECTION_X, y1), at, at + 0.01, 0.75, 0.6, { section: true, stray: 0.2 });
});

/** Draws a line up to `reach` (0 to 1). Marks left of `sheetX` are on the blueprint, so white. */
function pencil(c: CanvasRenderingContext2D, line: Line, camera: Camera, reach: number, stroke: Stroke, alpha: number, sheetX: number, seed: number) {
  const steps = Math.max(2, Math.ceil(stroke.detail * reach));
  const width = stroke.width * 1.5;
  let last: [number, number] | null = null;
  let mark = 0;
  let onSheet: boolean | null = null;
  for (let i = 0; i <= steps; i++) {
    const at = camera.project([...line((i / steps) * reach), 0]);
    if (last) {
      const marks = Math.ceil(Math.hypot(at[0] - last[0], at[1] - last[1]) / 0.75);
      for (let m = 0; m < marks; m++, mark++) {
        const x = mix(last[0], at[0], m / marks);
        const y = mix(last[1], at[1], m / marks);
        const paper = random(Math.floor(x * 1.3) * 57 + Math.floor(y * 1.3) * 131);
        if (paper < 0.16) continue;
        if (x < sheetX !== onSheet) {
          onSheet = x < sheetX;
          c.fillStyle = onSheet ? COLOUR.chalk : COLOUR.graphite;
        }
        const r = random(mark * 3 + seed * 97);
        const r2 = random(mark * 5 + seed * 31 + 1);
        const size = width * (0.75 + 0.7 * r);
        c.globalAlpha = alpha * (0.72 + 0.28 * Math.sin(mark * 0.013 + seed)) * (0.35 + 0.55 * paper);
        c.fillRect(x + (r - 0.5) * width * 0.9 - size / 2, y + (r2 - 0.5) * width * 0.9 - size / 2, size, size);
      }
    }
    last = at;
  }
  c.globalAlpha = 1;
}

/** When the lines have pulled straight and the sheet lies fully under them: nothing moves after. */
export const SKETCH_SETTLED = 5.2;

export function drawSketch(c: CanvasRenderingContext2D, now: number, camera: Camera, wide: boolean, sheetX: number) {
  const straight = ease(4.45, 5.05, now);
  strokes.forEach((stroke, i) => {
    const reach = progress(stroke.start, stroke.end, now);
    if (!reach || (stroke.section && !wide)) return;
    const stray = stroke.stray * (1 - straight);
    const line: Line = (u) => {
      const [x, y] = stroke.line(u);
      return [x + stroke.wx(u) * stray, y + stroke.wy(u) * stray];
    };
    const alpha = stroke.alpha * (stroke.construction ? 1 - 0.35 * straight : 1);
    pencil(c, line, camera, reach, stroke, alpha, sheetX, i);
  });
}

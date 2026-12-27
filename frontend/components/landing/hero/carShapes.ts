/**
 * The car's body, as surfaces. Sizes fit around the engine model, which is about 2.4 times
 * smaller than a real one: the car is 1750 long. It points along +z and stands on GROUND.
 */

import { normalize, cross, TAU, type Vec3 } from "./math";
import { mix } from "./timeline";

export const GROUND = -240;
export const WHEEL_RADIUS = 135;
export const FRONT_AXLE = -20;
export const REAR_AXLE = -1120;

type Curve = [z: number, value: number][];

// Seen from the side, from nose to tail
const TOP: Curve = [[250, 40], [225, 84], [150, 112], [0, 134], [-200, 144], [-380, 150], [-1150, 150], [-1350, 140], [-1460, 118], [-1500, 80]];
const BOTTOM: Curve = [[250, -125], [150, -158], [-100, -168], [-1100, -168], [-1350, -140], [-1500, -100]];
const HALF_WIDTH: Curve = [[250, 268], [170, 318], [0, 342], [-300, 348], [-1100, 348], [-1350, 330], [-1500, 285]];
const ROOF: Curve = [[-370, 146], [-400, 160], [-590, 296], [-680, 316], [-880, 314], [-1010, 288], [-1250, 150], [-1270, 146]];
const NOSE = 250;
const TAIL = -1500;

function read(curve: Curve, z: number): number {
  if (z >= curve[0][0]) return curve[0][1];
  for (let i = 1; i < curve.length; i++) {
    const [z0, v0] = curve[i - 1];
    const [z1, v1] = curve[i];
    if (z >= z1) return mix(v0, v1, (z - z0) / (z1 - z0));
  }
  return curve[curve.length - 1][1];
}
/** The curve with its corners rounded off. */
const smooth = (curve: Curve, z: number, over = 28) =>
  [-1, -0.5, 0, 0.5, 1].reduce((sum, k) => sum + read(curve, z + k * over), 0) / 5;

/** Bends a circle towards a box with round corners. */
const boxy = (v: number, power: number) => Math.sign(v) * Math.abs(v) ** power;

/** A point on the lower body: `a` goes round the section, 0 at the near side, a quarter turn at the top. */
function lower(z: number, a: number, grow = 0, size = 1): Vec3 {
  const top = smooth(TOP, z);
  const bottom = smooth(BOTTOM, z);
  const up = boxy(Math.sin(a), 0.5);
  const side = (smooth(HALF_WIDTH, z) + grow) * boxy(Math.cos(a), 0.34);
  const tuck = 1 - 0.07 * Math.max(0, -up) - 0.035 * Math.max(0, up);
  return [side * tuck * size, (top + bottom) / 2 + ((top - bottom) / 2 + grow) * up * size, z];
}

/** A point on the cabin: `a` from the near side (0) over the roof to the far side (half a turn). */
function cabin(z: number, a: number, grow = 0): Vec3 {
  const base = 140;
  const height = Math.max(1, smooth(ROOF, z, 18) - base);
  const up = boxy(Math.sin(a), 0.62);
  const lean = 1 - 0.24 * up * (height / 176);
  return [(306 + grow) * boxy(Math.cos(a), 0.42) * lean, base + (height + grow) * up, z];
}

/** Triangles for a surface given by two numbers from 0 to 1, with soft normals. */
function surface(point: (u: number, v: number) => Vec3, rows: number, columns: number): number[] {
  const points: Vec3[] = [];
  for (let i = 0; i <= rows; i++) for (let j = 0; j <= columns; j++) points.push(point(i / rows, j / columns));
  const normals: Vec3[] = points.map(() => [0, 0, 0]);
  const triangles: [number, number, number][] = [];
  for (let i = 0; i < rows; i++)
    for (let j = 0; j < columns; j++) {
      const a = i * (columns + 1) + j;
      const b = a + columns + 1;
      triangles.push([a, b, a + 1], [b, b + 1, a + 1]);
    }
  for (const [a, b, c] of triangles) {
    const [p, q, r] = [points[a], points[b], points[c]];
    const n = cross([q[0] - p[0], q[1] - p[1], q[2] - p[2]], [r[0] - p[0], r[1] - p[1], r[2] - p[2]]);
    for (const i of [a, b, c]) for (const k of [0, 1, 2]) normals[i][k] += n[k];
  }
  return triangles.flat().flatMap((i) => [...points[i], ...normalize(normals[i])]);
}

/** Part of the body or cabin, lifted off it a little, so it gets its own outline. */
const panel = (on: typeof cabin, from: number, to: number, a0: number, a1: number, lift: number) =>
  surface((u, v) => on(mix(from, to, u), mix(a0, a1, v), lift), 24, 24);

const END = 0.05; // share of the rows that closes the nose, and the tail

export const CAR_SHAPES = {
  carBody: () =>
    surface((u, v) => {
      const a = v * TAU;
      if (u < END) return lower(NOSE, a, 0, u / END);
      if (u > 1 - END) return lower(TAIL, a, 0, (1 - u) / END);
      return lower(mix(NOSE, TAIL, (u - END) / (1 - 2 * END)), a);
    }, 100, 72),
  carCabin: () => surface((u, v) => cabin(mix(-372, -1268, u), (v * TAU) / 2), 70, 40),
  carBonnet: () => panel(lower, 205, -345, 0.95, TAU / 2 - 0.95, 2.5),
  carDoor: () => panel(lower, -425, -815, -0.75, 0.42, 2.5),
  carWindscreen: () => panel(cabin, -412, -575, 0.62, TAU / 2 - 0.62, 2),
  carFrontWindow: () => panel(cabin, -480, -770, 0.1, 0.72, 2.5),
  carRearWindow: () => panel(cabin, -800, -1060, 0.1, 0.72, 2.5),
  sphere: () => surface((u, v) => {
    const [a, b] = [u * TAU, (v * TAU) / 2];
    return [Math.cos(a) * Math.sin(b), Math.cos(b), Math.sin(a) * Math.sin(b)];
  }, 28, 16),
};

/**
 * The car's body, as surfaces: a low, wide sports coupé with raised front wings, wide rear
 * haunches and a fastback roof. Sizes fit around the engine model, which is about 2.4 times
 * smaller than a real one: the car is 1750 long. It points along +z and stands on GROUND.
 */

import { normalize, cross, TAU, type Vec3 } from "./math";
import { mix } from "./timeline";

export const GROUND = -240;
export const WHEEL_RADIUS = 135;
export const FRONT_AXLE = -20;
export const REAR_AXLE = -1120;

type Curve = [z: number, value: number][];

// Seen from the side, from nose to tail. TOP is the middle of the bonnet and the deck; the bonnet
// stays above the engine's cam gear (122 high at z 0).
const TOP: Curve = [[250, -10], [238, 40], [205, 80], [130, 106], [0, 132], [-200, 142], [-380, 148], [-1000, 152], [-1300, 150], [-1440, 140], [-1480, 128], [-1500, 96]];
const BOTTOM: Curve = [[250, -150], [200, -170], [100, -178], [-1150, -178], [-1380, -158], [-1500, -118]];
// Narrow at the waist, widest over the rear wheels
const HALF_WIDTH: Curve = [[250, 255], [215, 322], [120, 352], [-20, 358], [-260, 352], [-560, 340], [-860, 352], [-1080, 372], [-1200, 374], [-1360, 360], [-1460, 330], [-1500, 300]];
/** How far the wings rise above the bonnet and the deck, in half heights of the body. */
const WINGS: Curve = [[250, 0.12], [200, 0.22], [60, 0.26], [-140, 0.22], [-380, 0.05], [-560, 0], [-860, 0.02], [-1100, 0.12], [-1300, 0.1], [-1500, 0.02]];
// A low roof that runs down into the tail
const ROOF: Curve = [[-370, 146], [-400, 158], [-640, 262], [-740, 280], [-900, 278], [-1040, 252], [-1240, 190], [-1380, 158], [-1400, 150]];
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
const smooth = (curve: Curve, z: number, over = 12) =>
  [-1, -0.5, 0, 0.5, 1].reduce((sum, k) => sum + read(curve, z + k * over), 0) / 5;

/**
 * A point round a box section with round corners, in units of its half width and half height.
 * `a` goes round as an angle: 0 at the near side, a quarter turn at the top. Each quarter is
 * side, corner, top. The side and the corner always take the same share of `a`, so a corner
 * stays on the same mesh column all along the car and is drawn as one clean crease.
 */
function section(a: number, side: number, corner: number, round: [x: number, y: number]): [x: number, y: number] {
  const [cos, sin] = [Math.cos(a), Math.sin(a)];
  const b = Math.atan2(Math.abs(sin), Math.abs(cos)); // the angle within its quarter, from the side
  const [rx, ry] = round;
  let x = 1;
  let y = 1;
  if (b <= side) y = (b / side) * (1 - ry);
  else if (b <= side + corner) {
    const t = ((b - side) / corner) * (Math.PI / 2);
    [x, y] = [1 - rx + rx * Math.cos(t), 1 - ry + ry * Math.sin(t)];
  } else x = (1 - rx) * (1 - (b - side - corner) / (Math.PI / 2 - side - corner));
  return [Math.sign(cos) * x, Math.sign(sin) * y];
}

// How the body's section is shared out, in steps of its 144 mesh columns: side, then corner.
const BODY_STEP = TAU / 144;
const BODY_SIDE = 20 * BODY_STEP;
const BODY_CORNER = 4 * BODY_STEP;
const SHOULDER = 6; // radius of the crease where the side meets the top
const SILL = 30; // radius of the softer corner underneath

/** How much the top rises at `x` (−1 to 1 across): a little crown, and the wings near the edges. */
const rise = (z: number, x: number) => 0.03 * (1 - x * x) + smooth(WINGS, z, 30) * Math.exp(-(((Math.abs(x) - 0.8) / 0.24) ** 2));

/** The body is this wide here, at the middle of its sides. */
export const halfWidthAt = (z: number) => smooth(HALF_WIDTH, z);

/** A point on the lower body: `a` goes round the section, 0 at the near side, a quarter turn at the top. */
function lower(z: number, a: number, grow = 0, size = 1, bulge = 0): Vec3 {
  const top = smooth(TOP, z);
  const bottom = smooth(BOTTOM, z);
  const halfWidth = smooth(HALF_WIDTH, z) + grow;
  const halfHeight = (top - bottom) / 2 + grow;
  const r = Math.sin(a) >= 0 ? SHOULDER : SILL;
  const [x, up] = section(a, BODY_SIDE, BODY_CORNER, [Math.min(0.5, r / halfWidth), Math.min(0.5, r / halfHeight)]);
  // The top rises by the crown and the wings, the sides with it, so the shoulder crease stays sharp.
  // The sides stay inside the wheel arches (see car.ts), so the arches still show.
  const lift = up > 0 ? up * rise(z, x) : 0;
  const tuck = 1 - 0.07 * Math.max(0, -up) - 0.035 * Math.max(0, up);
  return [x * halfWidth * tuck * size, (top + bottom) / 2 + (up + lift) * halfHeight * size, z + bulge];
}

/** The point on top of the body at `x` (−1 to 1 across), for parts that sit on it. */
export const onTop = (z: number, x: number): Vec3 => {
  const [top, bottom] = [smooth(TOP, z), smooth(BOTTOM, z)];
  return [x * smooth(HALF_WIDTH, z) * 0.965, top + rise(z, x) * ((top - bottom) / 2), z];
};

// The cabin's section, in steps of its 80 mesh columns over half a turn.
const CABIN_STEP = TAU / 2 / 80;
const CABIN_SIDE = 22 * CABIN_STEP;
const CABIN_CORNER = 4 * CABIN_STEP;
const ROOF_EDGE = 8;

/** A point on the cabin: `a` from the near side (0) over the roof to the far side (half a turn). */
function cabin(z: number, a: number, grow = 0): Vec3 {
  const base = 140;
  const height = Math.max(1, smooth(ROOF, z, 8) - base);
  const halfWidth = 300 + grow;
  const tall = height + grow;
  const [x, up] = section(a, CABIN_SIDE, CABIN_CORNER, [ROOF_EDGE / halfWidth, Math.min(0.5, ROOF_EDGE / tall)]);
  const crown = 0.04 * up * (1 - x * x);
  const lean = 1 - 0.3 * up * (height / 140);
  return [halfWidth * x * lean, base + tall * (up + crown), z];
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
      // The nose and the tail bulge out a little in the middle, so neither is a flat wall.
      if (u < END) return lower(NOSE, a, 0, u / END, 22 * (1 - (u / END) ** 2));
      if (u > 1 - END) return lower(TAIL, a, 0, (1 - u) / END, -14 * (1 - ((1 - u) / END) ** 2));
      return lower(mix(NOSE, TAIL, (u - END) / (1 - 2 * END)), a);
    }, 140, 144),
  carCabin: () => surface((u, v) => cabin(mix(-372, -1398, u), (v * TAU) / 2), 120, 80),
  // Ranges of `a`: the bonnet lies between the wings, the door and the intake on the side
  // below the shoulder, the windows on the cabin's sides and the screens on its top.
  carBonnet: () => panel(lower, 205, -345, 1.3, TAU / 2 - 1.3, 2.5),
  carDoor: () => panel(lower, -425, -815, -0.84, 0.59, 2.5),
  carSideIntake: () => panel(lower, -870, -975, -0.2, 0.42, 3),
  carWindscreen: () => panel(cabin, -410, -615, 1.053, TAU / 2 - 1.053, 2),
  carFrontWindow: () => panel(cabin, -480, -770, 0.22, 0.7, 2.5),
  carRearWindow: () => panel(cabin, -800, -1060, 0.22, 0.7, 2.5),
  carBackWindow: () => panel(cabin, -1070, -1290, 1.08, TAU / 2 - 1.08, 2),
  sphere: () => surface((u, v) => {
    const [a, b] = [u * TAU, (v * TAU) / 2];
    return [Math.cos(a) * Math.sin(b), Math.cos(b), Math.sin(a) * Math.sin(b)];
  }, 28, 16),
};

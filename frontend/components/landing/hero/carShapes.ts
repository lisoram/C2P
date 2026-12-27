/**
 * The car's body, as surfaces: a low, wide sports coupé of our own design. Sizes fit around the
 * engine model, which is about 2.4 times smaller than a real one: the car is 1760 long. It points
 * along +z and stands on GROUND.
 *
 * The body and the cabin are each a row of cross sections with a smooth skin over them. Lamps,
 * doors, windows and openings are outlines drawn flat, from the side, the front or above, and
 * laid on that skin.
 */

import { cross, dot, normalize, TAU, type Vec3 } from "./math";
import { clamp, mix } from "./timeline";

export const GROUND = -240;
export const WHEEL_RADIUS = 140;
export const FRONT_AXLE = -20;
export const REAR_AXLE = -1120;
const AXLE_HEIGHT = GROUND + WHEEL_RADIUS;
/** The openings for the wheels. */
const ARCH = 157;
const NOSE = 285;
const TAIL = -1510;

type Point = [number, number];

/** A smooth curve through these [position, value] points. */
function curve(points: Point[]): (at: number) => number {
  const n = points.length;
  const slope = points.map((_, i) => {
    const [a, b] = [points[Math.max(0, i - 1)], points[Math.min(n - 1, i + 1)]];
    return (b[1] - a[1]) / (b[0] - a[0]);
  });
  return (at) => {
    if (at <= points[0][0]) return points[0][1];
    if (at >= points[n - 1][0]) return points[n - 1][1];
    const i = points.findIndex(([x]) => x > at) - 1;
    const [[x0, y0], [x1, y1]] = [points[i], points[i + 1]];
    const w = x1 - x0;
    const t = (at - x0) / w;
    const s = t * t * (3 - 2 * t);
    return mix(y0, y1, s) + w * t * (1 - t) * ((1 - t) * slope[i] - t * slope[i + 1]);
  };
}
/** The same, given from the nose to the tail. */
const along = (...points: Point[]) => curve([...points].reverse());

/** Points on a smooth line through the corners, `each` per stretch. */
function spline(corners: Point[], each: number): Point[] {
  const out: Point[] = [];
  const at = (i: number) => corners[clamp(i, 0, corners.length - 1)];
  for (let i = 0; i < corners.length - 1; i++)
    for (let k = 0; k < each; k++) {
      const t = k / each;
      const [a, b, c, d] = [at(i - 1), at(i), at(i + 1), at(i + 2)];
      out.push([0, 1].map((j) => 0.5 * (2 * b[j] + (c[j] - a[j]) * t + (2 * a[j] - 5 * b[j] + 4 * c[j] - d[j]) * t * t + (3 * b[j] - a[j] - 3 * c[j] + d[j]) * t ** 3)) as Point);
    }
  out.push(at(corners.length - 1));
  return out;
}

// ---- The body, from nose to tail ----
const MIDDLE = along([285, -34], [226, -12], [132, 18], [0, 48], [-180, 70], [-330, 82], [-900, 90], [-1250, 106], [-1440, 118], [-1510, 118]);
/** The crest of the wings: it rises over the wheels, well above the bonnet between them. */
const CREST = along([285, -32], [214, 2], [122, 46], [20, 78], [-50, 84], [-180, 80], [-340, 80], [-600, 82], [-800, 90], [-960, 108], [-1110, 122], [-1280, 126], [-1440, 124], [-1510, 120]);
const CREST_X = along([285, 262], [120, 288], [-20, 304], [-300, 290], [-600, 280], [-880, 292], [-1120, 322], [-1400, 300], [-1510, 284]);
/** Half the width: narrow at the doors, wide over the wheels. */
const WIDTH = along([285, 336], [176, 362], [60, 380], [-20, 386], [-150, 374], [-320, 348], [-560, 336], [-780, 348], [-960, 386], [-1120, 404], [-1290, 394], [-1420, 368], [-1510, 340]);
const BOTTOM = along([285, -172], [100, -182], [-1150, -182], [-1380, -160], [-1510, -112]);

/**
 * Half a cross section, from the middle of the top round to the middle of the floor. It is made
 * of smooth pieces that meet in hard creases: the wing's crest, the shoulder and the sill.
 */
function bodySection(s: number): Point[] {
  const [middle, crest, crestX, wide, bottom] = [MIDDLE(s), CREST(s), CREST_X(s), WIDTH(s), BOTTOM(s)];
  const waist = clamp((s + 200) / -110) * clamp((s + 920) / 110); // the hollow in the doors
  const top: Point[] = [[0, middle], [crestX * 0.4, middle], [crestX * 0.7, mix(middle, crest, 0.2)], [crestX * 0.88, mix(middle, crest, 0.72)], [crestX, crest]];
  const wing: Point[] = [[crestX, crest], [mix(crestX, wide, 0.6), crest - 12], [wide, crest - 40]];
  const side: Point[] = [[wide, crest - 40], [wide - 3 - 13 * waist, crest - 74], [wide - 7 - 24 * waist, -62], [wide - 8 - 20 * waist, -112]];
  const sill: Point[] = [[wide - 8 - 20 * waist, -112], [wide - 1, -146], [wide - 8, bottom]];
  const half = [...spline(top, 6).slice(0, -1), ...spline(wing, 6).slice(0, -1), ...spline(side, 6).slice(0, -1), ...spline(sill, 5), [wide * 0.5, bottom] as Point, [0, bottom] as Point];
  // The front and the back edge are rounded: the last sections are a little smaller.
  const radius = 20;
  const into = Math.max(0, s - (NOSE - radius), TAIL + radius - s);
  const inset = radius - Math.sqrt(Math.max(0, radius * radius - into * into));
  if (!inset) return half;
  const centre = (middle + bottom) / 2;
  const kx = 1 - inset / wide;
  const ky = 1 - inset / ((middle - bottom) / 2);
  return half.map(([x, y]) => [x * kx, centre + (y - centre) * ky]);
}
/** The nose is a wedge, bowed seen from above; the tail less so. */
function bodyBow(s: number, x: number, y: number): number {
  const front = clamp((s - 84) / (NOSE - 84)) ** 1.3;
  const back = clamp((-1300 - s) / 210) ** 1.6;
  const across = Math.abs(x) / 336;
  return -front * (74 * across ** 2.8 + 58 * clamp((y + 84) / 62) ** 1.5 + 22 * clamp((-124 - y) / 50)) + back * (40 * across ** 2.4 + 44 * clamp((70 - y) / 180));
}

// ---- The cabin ----
const ROOF = along([-320, 66], [-370, 88], [-500, 148], [-640, 198], [-770, 224], [-880, 228], [-1000, 217], [-1160, 184], [-1320, 142], [-1430, 112], [-1460, 100]);
const CABIN_BASE = along([-320, 282], [-500, 296], [-800, 296], [-1100, 282], [-1460, 226]);
const CABIN_FROM = -320;
const CABIN_TO = -1460;
const BELT = 56; // inside the body

function cabinSection(s: number): Point[] {
  const [top, base] = [ROOF(s), CABIN_BASE(s)];
  const height = top - BELT;
  const rail = base - height * 0.5; // the sides lean in
  const roof: Point[] = [[0, top], [rail * 0.45, top - 1.5], [rail * 0.85, top - height * 0.045], [rail, top - height * 0.1]];
  const side: Point[] = [[rail, top - height * 0.1], [mix(rail, base, 0.45), top - height * 0.42], [mix(rail, base, 0.82), top - height * 0.78], [base, BELT]];
  return [...spline(roof, 8).slice(0, -1), ...spline(side, 8)];
}
const cabinBow = (s: number, x: number) => -76 * clamp((s + 800) / 420) * (Math.abs(x) / 290) ** 2;

type Skin = { from: number; to: number; section: (s: number) => Point[]; bow: (s: number, x: number, y: number) => number; memory: Map<number, Point[]> };
const BODY: Skin = { from: NOSE, to: TAIL, section: bodySection, bow: bodyBow, memory: new Map() };
const CABIN: Skin = { from: CABIN_FROM, to: CABIN_TO, section: cabinSection, bow: cabinBow, memory: new Map() };

function sectionOf(skin: Skin, s: number): Point[] {
  const key = Math.round(clamp(s, skin.to, skin.from));
  let found = skin.memory.get(key);
  if (!found) skin.memory.set(key, (found = skin.section(key)));
  return found;
}

/** Where the section crosses a height (`axis` 1: how far out) or a distance from the middle (`axis` 0: how high). */
function cross2(section: Point[], axis: 0 | 1, value: number): number {
  let best = -Infinity;
  for (let i = 1; i < section.length; i++) {
    const [a, b] = [section[i - 1], section[i]];
    const [lo, hi] = [a[axis], b[axis]];
    if ((lo - value) * (hi - value) > 0 || lo === hi) continue;
    best = Math.max(best, mix(a[1 - axis], b[1 - axis], (value - lo) / (hi - lo)));
  }
  return best;
}

/** Turns a point drawn flat into one on the skin, `lift` above it. */
type Lay = (a: number, b: number, lift: number) => Vec3;
/** Drawn from the near side: a runs along the car (z), b is the height. */
const fromSide = (skin: Skin): Lay => (z, y, lift) => {
  let s = z;
  let x = 0;
  for (let i = 0; i < 5; i++) {
    x = cross2(sectionOf(skin, s), 1, y);
    if (!Number.isFinite(x)) x = 0;
    s = z - skin.bow(s, x, y);
  }
  return [x + lift, y, z];
};
/** Drawn from above: a runs across (x), b along the car (z). */
const fromAbove = (skin: Skin): Lay => (x, z, lift) => {
  let s = z;
  let y = 0;
  for (let i = 0; i < 5; i++) {
    y = cross2(sectionOf(skin, s), 0, Math.abs(x));
    s = z - skin.bow(s, x, y);
  }
  return [x, y + lift, z];
};
/** Drawn from the front: a runs across (x), b is the height. */
const fromFront: Lay = (x, y, lift) => {
  const inside = (s: number) => {
    const section = sectionOf(BODY, s);
    return cross2(section, 0, Math.abs(x)) >= y && cross2(section, 1, y) >= Math.abs(x);
  };
  let [low, high] = [-120, NOSE];
  if (inside(high)) low = high;
  else for (let i = 0; i < 12; i++) inside((low + high) / 2) ? (low = (low + high) / 2) : (high = (low + high) / 2);
  return [x, y + lift * 0.4, low + BODY.bow(low, x, y) + lift];
};

/** Faces that meet more sharply than this (the cosine of 24°) keep a hard edge between them. */
const CREASE = 0.913;

/** Triangles for a surface given by two numbers from 0 to 1. */
export function surface(point: (u: number, v: number) => Vec3, rows: number, columns: number, keep: (p: Vec3) => boolean = () => true): number[] {
  const points: Vec3[] = [];
  for (let i = 0; i <= rows; i++) for (let j = 0; j <= columns; j++) points.push(point(i / rows, j / columns));
  const triangles: [number, number, number][] = [];
  for (let i = 0; i < rows; i++)
    for (let j = 0; j < columns; j++) {
      const a = i * (columns + 1) + j;
      const b = a + columns + 1;
      triangles.push([a, b, a + 1], [b, b + 1, a + 1]);
    }
  const meeting: number[][] = points.map(() => []);
  const areas = triangles.map(([a, b, c], t) => {
    for (const i of [a, b, c]) meeting[i].push(t);
    const [p, q, r] = [points[a], points[b], points[c]];
    return cross([q[0] - p[0], q[1] - p[1], q[2] - p[2]], [r[0] - p[0], r[1] - p[1], r[2] - p[2]]);
  });
  const facing = areas.map(normalize);
  const out: number[] = [];
  triangles.forEach((corners, t) => {
    if (!corners.every((i) => keep(points[i]))) return;
    for (const i of corners) {
      const n: Vec3 = [0, 0, 0];
      for (const other of meeting[i]) if (dot(facing[t], facing[other]) > CREASE) for (const k of [0, 1, 2]) n[k] += areas[other][k];
      out.push(...points[i], ...(Math.hypot(...n) ? normalize(n) : facing[t]));
    }
  });
  return out;
}

/** The skin itself: both halves, with the nose and the tail closed. */
function skin(shape: Skin, rows: number, keep?: (p: Vec3) => boolean): number[] {
  const count = sectionOf(shape, shape.from).length - 1;
  const cap = 0.06;
  return surface(
    (u, v) => {
      const s = mix(shape.from, shape.to, clamp((u - cap) / (1 - 2 * cap)));
      const size = Math.min(1, u / cap, (1 - u) / cap);
      const section = sectionOf(shape, s);
      const j = Math.round(v * 2 * count);
      const [x, y] = section[j <= count ? j : 2 * count - j];
      const centre = (section[0][1] + section[count][1]) / 2;
      const [px, py] = [(j <= count ? x : -x) * size, centre + (y - centre) * size];
      return [px, py, s + shape.bow(s, px, py)];
    },
    rows,
    2 * count,
    keep,
  );
}

const inArch = ([x, y, z]: Vec3) => Math.abs(x) > 230 && [FRONT_AXLE, REAR_AXLE].some((axle) => Math.hypot(z - axle, y - AXLE_HEIGHT) < ARCH - 2);

/** The surface between two outlines, laid on the skin. Both run the same way. */
const between = (lay: Lay, one: Point[], other: Point[], lift = 2.5, round = true) => {
  const line = (points: Point[]) => {
    const all = round && points.length > 2 ? spline(points, 12) : points;
    return (t: number): Point => {
      const at = t * (all.length - 1);
      const i = Math.min(all.length - 2, Math.floor(at));
      return [mix(all[i][0], all[i + 1][0], at - i), mix(all[i][1], all[i + 1][1], at - i)];
    };
  };
  const [a, b] = [line(one), line(other)];
  return surface((u, v) => {
    const [p, q] = [a(u), b(u)];
    return lay(mix(p[0], q[0], v), mix(p[1], q[1], v), lift);
  }, 26, 8);
};
/** The same on both sides of the car. */
const both = (make: (side: 1 | -1) => number[]) => [...make(1), ...make(-1)];
const flip = (points: Point[], side: number): Point[] => points.map(([x, y]) => [x * side, y]);

/** The raised edge round a wheel opening. */
const archEdge = (axle: number) => {
  const lay = fromSide(BODY);
  const low = Math.asin((-166 - AXLE_HEIGHT) / ARCH);
  return surface((u, v) => {
    const a = mix(low, Math.PI - low, u);
    const r = ARCH - 7 + 19 * v;
    const [x, y, z] = lay(axle + r * Math.cos(a), Math.max(-180, AXLE_HEIGHT + r * Math.sin(a)), 0);
    return [x + mix(6, 1.5, v), y, z];
  }, 72, 5);
};

/** A thin plate under the nose that follows its bow. */
const splitter = () =>
  surface((u, v) => {
    const x = mix(-354, 354, u);
    const front = 298 - 78 * (Math.abs(x) / 336) ** 2.8;
    const [y, z] = ([[-174, 60], [-172, front], [-184, front], [-184, 60], [-172, 60]] as Point[])[Math.round(v * 4)];
    return [x, y, z];
  }, 48, 4);

export const CAR_SHAPES = {
  carBody: () => skin(BODY, 220, (p) => !inArch(p)),
  carCabin: () => skin(CABIN, 90),
  carArches: () => [...archEdge(FRONT_AXLE), ...archEdge(REAR_AXLE)],
  carSplitter: splitter,
  // from above: x, z
  carBonnet: () => between(fromAbove(BODY), [[-178, 172], [-206, 0], [-236, -300]], [[178, 172], [206, 0], [236, -300]], 1.5),
  carBonnetBulge: () => between(fromAbove(BODY), [[-84, 158], [-112, -60], [-150, -316]], [[84, 158], [112, -60], [150, -316]], 5, false),
  carBonnetVents: () => both((side) => between(fromAbove(BODY), flip([[44, -92], [112, -128]], side), flip([[58, -140], [120, -168]], side), 8, false)),
  // from the front: x, y
  carGrille: () => between(fromFront, [[-132, -90], [0, -86], [132, -90]], [[-164, -150], [0, -154], [164, -150]], 3, false),
  carGrilleBars: () => [-106, -121, -136].flatMap((y) => between(fromFront, [[-138, y], [0, y + 2], [138, y]], [[-139, y - 3], [0, y - 1], [139, y - 3]], 6, false)),
  carIntakes: () => both((side) => between(fromFront, flip([[194, -94], [254, -82], [312, -64]], side), flip([[184, -148], [240, -150], [296, -146]], side), 3, false)),
  carLamps: () => both((side) => between(fromFront, flip([[144, -50], [222, -27], [300, 4]], side), flip([[170, -68], [240, -57], [312, -32]], side), 3, false)),
  carLampLight: () => both((side) => between(fromFront, flip([[166, -51], [230, -33], [298, -6]], side), flip([[172, -56], [233, -40], [300, -14]], side), 6, false)),
  carLampEyes: () => both((side) => [[206, -54], [238, -46], [270, -36]].flatMap(([x, y]) => between(fromFront, flip([[x - 9, y + 3], [x + 11, y + 9]], side), flip([[x - 5, y - 7], [x + 15, y - 2]], side), 6, false))),
  // from the side: z, height
  carDoor: () => between(fromSide(BODY), [[-352, 34], [-560, 36], [-790, 42]], [[-330, -106], [-560, -108], [-748, -108]], 1.2, false),
  carHandle: () => between(fromSide(BODY), [[-706, 20], [-766, 23]], [[-709, 11], [-764, 14]], 5, false),
  carSideVent: () => between(fromSide(BODY), [[-190, 34], [-304, 28]], [[-196, -22], [-236, -30]], 3, false),
  carRearVent: () => between(fromSide(BODY), [[-838, 46], [-934, 62]], [[-800, -26], [-868, -8]], 3, false),
  carWindscreen: () => between(fromAbove(CABIN), [[-244, -446], [0, -366], [244, -446]], [[-168, -716], [0, -676], [168, -716]], 2),
  carWindows: () => between(fromSide(CABIN), [[-520, 116], [-600, 156], [-700, 188], [-820, 200], [-940, 194], [-1050, 170], [-1150, 134]], [[-500, 104], [-600, 104], [-700, 104], [-820, 105], [-940, 108], [-1050, 114], [-1146, 126]], 2),
  carPillar: () => between(fromSide(CABIN), [[-842, 201], [-858, 200]], [[-872, 104], [-890, 105]], 4, false),
  /** A mirror housing: flat glass behind, a wedge in front. */
  carMirror: () => surface((u, v) => {
    const a = v * TAU;
    const k = u < 0.25 ? u / 0.25 : u < 0.75 ? 1 : 1 - 0.55 * ((u - 0.75) / 0.25) ** 2;
    const square = 1 / Math.max(Math.abs(Math.cos(a)), Math.abs(Math.sin(a))) ** 0.7;
    return [32 * Math.cos(a) * square * k, 13 * Math.sin(a) * square * k, u < 0.25 ? -16 : mix(-16, 20, (u - 0.25) / 0.75)];
  }, 12, 32),
  sphere: () => surface((u, v) => {
    const [a, b] = [u * TAU, (v * TAU) / 2];
    return [Math.cos(a) * Math.sin(b), Math.cos(b), Math.sin(a) * Math.sin(b)];
  }, 28, 16),
};

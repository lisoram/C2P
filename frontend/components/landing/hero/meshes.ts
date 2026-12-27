/**
 * The shapes the 3D scenes are built from, as triangles: x, y, z and the normal of each corner.
 * Most are made at unit size and stretched where they are used.
 */

import { CAR_SHAPES } from "./carShapes";
import {
  BORE_RADIUS, gearOutline, HALF_KEYWAY, HALF_WEB, HALF_WIDTH, HUB_RADIUS, KEYWAY_ANGLE, KEYWAY_TOP, RIM_RADIUS, TEETH,
  TIP_RADIUS,
} from "./gear";
import { cross, normalize, TAU, type Vec3 } from "./math";
import { clamp, mix } from "./timeline";

type Triangles = number[];

function quad(out: Triangles, a: Vec3, b: Vec3, c: Vec3, d: Vec3, n1: Vec3, n2 = n1, n3 = n2, n4 = n1) {
  out.push(...a, ...n1, ...b, ...n2, ...c, ...n3, ...a, ...n1, ...c, ...n3, ...d, ...n4);
}

type Turned = { sides?: number; from?: number; to?: number; flat?: boolean };

/** Turns a profile of [radius, z] points about z. Corners of the profile stay sharp. */
function turned(profile: [number, number][], { sides = 56, from = 0, to = TAU, flat = false }: Turned = {}): Triangles {
  const out: Triangles = [];
  for (let k = 0; k < profile.length - 1; k++) {
    const [r0, z0] = profile[k];
    const [r1, z1] = profile[k + 1];
    const length = Math.hypot(r1 - r0, z1 - z0) || 1;
    const nr = (z1 - z0) / length;
    const nz = -(r1 - r0) / length;
    const point = (r: number, a: number, z: number): Vec3 => [r * Math.cos(a), r * Math.sin(a), z];
    const normal = (a: number): Vec3 => [nr * Math.cos(a), nr * Math.sin(a), nz];
    for (let j = 0; j < sides; j++) {
      const a = mix(from, to, j / sides);
      const b = mix(from, to, (j + 1) / sides);
      const middle = (a + b) / 2;
      const na = normal(flat ? middle : a);
      const nb = normal(flat ? middle : b);
      quad(out, point(r0, a, z0), point(r0, b, z0), point(r1, b, z1), point(r1, a, z1), na, nb, nb, na);
    }
  }
  return out;
}

/** A band 1 thick between an outline and a circle. `side` is 1 with the outline outside, -1 inside. */
function band(outline: [number, number][], circle: number, side: 1 | -1 = 1): Triangles {
  const out: Triangles = [];
  outline.forEach((a, i) => {
    const b = outline[(i + 1) % outline.length];
    const wall = normalize([(b[1] - a[1]) * side, (a[0] - b[0]) * side, 0]);
    quad(out, [...a, 0], [...b, 0], [...b, 1], [...a, 1], wall);
    const [qa, qb] = [a, b].map((p): [number, number] => {
      const k = circle / Math.hypot(...p);
      return [p[0] * k, p[1] * k];
    });
    quad(out, [...a, 1], [...b, 1], [...qb, 1], [...qa, 1], [0, 0, 1]);
    quad(out, [...a, 0], [...b, 0], [...qb, 0], [...qa, 0], [0, 0, -1]);
    const inward = (p: [number, number]): Vec3 => [(-side * p[0]) / circle, (-side * p[1]) / circle, 0];
    quad(out, [...qa, 0], [...qb, 0], [...qb, 1], [...qa, 1], inward(qa), inward(qb));
  });
  return out;
}

function cube(): Triangles {
  const out: Triangles = [];
  for (let axis = 0; axis < 3; axis++)
    for (const s of [-1, 1]) {
      const normal: Vec3 = [0, 0, 0];
      normal[axis] = s;
      const corner = (a: number, b: number): Vec3 => {
        const p: Vec3 = [0, 0, 0];
        p[axis] = s / 2;
        p[(axis + 1) % 3] = a / 2;
        p[(axis + 2) % 3] = b / 2;
        return p;
      };
      quad(out, corner(-1, -1), corner(1, -1), corner(1, 1), corner(-1, 1), normal);
    }
  return out;
}

/** The gear cutter (hob): a worm thread cut across by nine grooves, which leaves rows of teeth. */
function hob(): Triangles {
  const out: Triangles = [];
  const around = 112;
  const along = 130;
  const length = 46;
  const radius = (a: number, z: number) => {
    const thread = z / TAU - a / TAU;
    const off = Math.abs(thread - Math.round(thread)) * 2;
    const groove = ((a / TAU) * 9) % 1;
    return 13.6 + 4.4 * clamp((0.72 - off) / 0.36) * clamp(Math.min(groove / 0.04, (0.62 - groove) / 0.05));
  };
  const point = (i: number, j: number): Vec3 => {
    const a = (j / around) * TAU;
    const z = (i / along - 0.5) * length;
    const r = radius(a % TAU, z);
    return [r * Math.cos(a), r * Math.sin(a), z];
  };
  const minus = (p: Vec3, q: Vec3): Vec3 => [p[0] - q[0], p[1] - q[1], p[2] - q[2]];
  for (let i = 0; i < along; i++)
    for (let j = 0; j < around; j++) {
      const [a, b, c, d] = [point(i, j), point(i, j + 1), point(i + 1, j + 1), point(i + 1, j)];
      quad(out, a, b, c, d, normalize(cross(minus(b, a), minus(d, a))));
    }
  return out;
}

const boreWithKeyway: [number, number][] = [
  ...Array.from({ length: 49 }, (_, i): [number, number] => {
    const a = TAU / 4 + KEYWAY_ANGLE + ((TAU - 2 * KEYWAY_ANGLE) * i) / 48;
    return [BORE_RADIUS * Math.cos(a), BORE_RADIUS * Math.sin(a)];
  }),
  [HALF_KEYWAY, KEYWAY_TOP],
  [-HALF_KEYWAY, KEYWAY_TOP],
];

const W = HALF_WIDTH;
const PISTON_RING_GROOVES = [3, 6, 9].flatMap((z): [number, number][] => [[17.2, z], [16.2, z], [16.2, z + 1.3], [17.2, z + 1.3]]);

export const SHAPES = {
  cube,
  cylinder: () => turned([[0, 0], [1, 0], [1, 1], [0, 1]]),
  hexagon: () => turned([[0, 0], [1, 0], [1, 1], [0, 1]], { sides: 6, flat: true }),
  cone: () => turned([[0, 0], [1, 0], [0.18, 1], [0, 1]]),
  collar: () => turned([[0.66, 0], [1, 0], [1, 1], [0.66, 1], [0.66, 0]]),
  // our gear
  teeth: () => band(gearOutline(TEETH), RIM_RADIUS),
  blank: () => turned([[RIM_RADIUS, 0], [TIP_RADIUS, 0], [TIP_RADIUS, 1], [RIM_RADIUS, 1]], { sides: 72 }),
  web: () =>
    turned([[HUB_RADIUS, -W], [HUB_RADIUS, -HALF_WEB], [RIM_RADIUS, -HALF_WEB], [RIM_RADIUS, HALF_WEB], [HUB_RADIUS, HALF_WEB], [HUB_RADIUS, W]], { sides: 72 }),
  hub: () => band(boreWithKeyway, HUB_RADIUS, -1),
  // the machine
  hob,
  // the engine
  camTeeth: () => band(gearOutline(2 * TEETH), 40),
  camWeb: () => turned([[8, -W], [15, -W], [15, -3], [40.2, -3], [40.2, 3], [15, 3], [15, W], [8, W]], { sides: 72 }),
  liner: () => turned([[17.6, 0], [20.5, 0], [20.5, 1], [17.6, 1], [17.6, 0]], { sides: 36, from: Math.PI * 0.56, to: Math.PI * 1.5 }),
  flywheel: () => turned([[0, 0], [46, 0], [46, 10], [38, 10], [36, 6], [16, 6], [14, 12], [0, 12]], { sides: 72 }),
  piston: () => turned([[0, -12], [14.5, -12], [17.2, -10], ...PISTON_RING_GROOVES, [17.2, 12], [0, 12]]),
  spring: () => turned(Array.from({ length: 16 }, (_, i): [number, number] => [i % 2 ? 5.4 : 4, i / 15]), { sides: 20 }),
  // the car
  // a low tyre round a big rim
  tyre: () => turned([[106, 8], [121, 1], [132, 8], [135, 22], [135, 70], [132, 84], [121, 91], [106, 84]], { sides: 64 }),
  rim: () => turned([[0.9, 0], [0.9, 0.7], [0.93, 1], [1, 1], [1, 0]], { sides: 72 }),
  ...CAR_SHAPES,
  // the locknut of "How it works": Ø40 × 10, M30×1.5 through, chamfer (drawn 1.6 mm, to be seen)
  nutOutside: () => turned([[20, -5], [20, 3.4]], { sides: 96 }),
  nutChamfer: () => turned([[20, 3.4], [18.4, 5]], { sides: 96 }),
  nutFaces: () => [...turned([[18.4, 5], [15, 5]], { sides: 96 }), ...turned([[15, -5], [20, -5]], { sides: 96 })],
  nutThread: () => turned(Array.from({ length: 15 }, (_, i): [number, number] => [i % 2 ? 14.1 : 15, 5 - (i * 10) / 14]).reverse(), { sides: 96 }),
} satisfies Record<string, () => Triangles>;

export type Shape = keyof typeof SHAPES;

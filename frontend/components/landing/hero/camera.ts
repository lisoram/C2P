/**
 * One camera for the whole animation. It starts straight in front of the gear, so the 3D gear
 * lies exactly on the sketch, and moves around it from there. The gear stays at 0, 0, 0.
 */

import { cross, dot, mixVec, normalize, type Mat4, type Vec3 } from "./math";
import { ease, mix } from "./timeline";

export type Camera = {
  view: Mat4;
  projection: Mat4;
  distance: number;
  /** Where a point in mm lands on the stage, in page px. */
  project: (p: Vec3) => [number, number];
};

/** Seen from this direction, with this way up, looking at this point from this far (mm). */
type Shot = { from: Vec3; up: Vec3; at: Vec3; distance: number };

/** Wide enough for the section view beside the front view. */
export const isWide = (width: number, height: number) => width / height > 1.55;

function shots(width: number, height: number): Shot[] {
  const wide = isWide(width, height);
  const narrow = wide ? 1 : Math.max(1, (1.15 * height) / width);
  return [
    { from: [0, 0, 1], up: [0, 1, 0], at: wide ? [17, 0, 0] : [-3, 0, 0], distance: wide ? 190 : 195 * narrow }, // sketch, blueprint
    { from: [0.62, 0.42, 0.8], up: [0, 1, 0], at: [0, 0, 0], distance: 158 * narrow }, // solid gear
    // The machine and the engine are shown a little closer, aimed higher so they grow downwards.
    { from: [-0.3, -0.88, 0.42], up: [0, 0, 1], at: wide ? [4, 8, 12] : [-10, 0, 14], distance: wide ? 292 : 307 * narrow }, // machine
    { from: [0.5, 0.3, 0.85], up: [0, 1, 0], at: [0, 0, 0], distance: 138 * narrow }, // finished gear
    { from: [0.78, 0.22, 0.7], up: [0, 1, 0], at: [0, 30, -74], distance: wide ? 505 : 565 * narrow }, // engine
    { from: [0.8, 0.25, 0.55], up: [0, 1, 0], at: [0, -45, -560], distance: Math.max(2350, ((wide ? 4300 : 5000) * height) / width) }, // car
  ];
}

/** When the camera travels to each next shot, in scene time. */
const MOVES: [number, number][] = [[5.9, 7.1], [7.4, 8.5], [12.5, 13.4], [14.8, 16.6], [18.6, 20.6]];

const FOCAL = 1 / Math.tan((13 * Math.PI) / 180);
const NEAR = 10;
const FAR = 9000;

export function cameraAt(t: number, width: number, height: number): Camera {
  const [first, ...rest] = shots(width, height);
  let shot = first;
  rest.forEach((next, i) => {
    const k = ease(...MOVES[i], t);
    shot = {
      from: mixVec(normalize(shot.from), normalize(next.from), k),
      up: mixVec(shot.up, next.up, k),
      at: mixVec(shot.at, next.at, k),
      distance: mix(shot.distance, next.distance, k),
    };
  });
  const sway = 0.05 * Math.sin(t * 0.5) * ease(...MOVES[0], t);

  const z = normalize([shot.from[0] + sway, shot.from[1], shot.from[2]]);
  const x = normalize(cross(shot.up, z));
  const y = cross(z, x);
  const eye: Vec3 = [
    shot.at[0] + z[0] * shot.distance,
    shot.at[1] + z[1] * shot.distance,
    shot.at[2] + z[2] * shot.distance,
  ];
  const view = [x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, eye), -dot(y, eye), -dot(z, eye), 1];
  const across = (FOCAL * height) / width;
  const projection = [
    across, 0, 0, 0,
    0, FOCAL, 0, 0,
    0, 0, (FAR + NEAR) / (NEAR - FAR), -1,
    0, 0, (2 * FAR * NEAR) / (NEAR - FAR), 0,
  ];
  const project = (p: Vec3): [number, number] => {
    const [vx, vy, vz] = [0, 1, 2].map((i) => view[i] * p[0] + view[4 + i] * p[1] + view[8 + i] * p[2] + view[12 + i]);
    return [(((across * vx) / -vz + 1) / 2) * width, ((1 - (FOCAL * vy) / -vz) / 2) * height];
  };
  return { view, projection, distance: shot.distance, project };
}

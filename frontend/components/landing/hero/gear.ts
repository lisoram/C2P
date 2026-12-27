/**
 * The example gear, in mm. The sketch, the blueprint and the 3D gear are all drawn from these
 * numbers. The sizes written on the blueprint are in blueprint.ts.
 */

import { mix } from "./timeline";
import { TAU } from "./math";

export const TEETH = 24;
export const MODULE = 2;
const PRESSURE_ANGLE = Math.PI / 9; // 20°

export const TIP_RADIUS = (MODULE * (TEETH + 2)) / 2; // 26: outer diameter 52
export const PITCH_RADIUS = (MODULE * TEETH) / 2; // 24
export const ROOT_RADIUS = PITCH_RADIUS - 1.25 * MODULE; // 21.5
export const FACE_WIDTH = 14;
export const HALF_WIDTH = FACE_WIDTH / 2;
export const BORE_RADIUS = 8;
export const HUB_RADIUS = 12.2;
/** Inside of the toothed rim; the thin web runs from the hub to here. */
export const RIM_RADIUS = 18.6;
export const HALF_WEB = 3;
/** Keyway of a 5 mm key in a 16 mm bore: 5 wide, 2.3 deep. */
export const HALF_KEYWAY = 2.5;
export const KEYWAY_TOP = 10.3;
export const KEYWAY_ANGLE = Math.asin(HALF_KEYWAY / BORE_RADIUS);

const involute = (angle: number) => Math.tan(angle) - angle;

/** The outline of a gear of this module with true involute teeth; tooth 0 is centred on +x. */
export function gearOutline(teeth: number): [number, number][] {
  const pitch = (MODULE * teeth) / 2;
  const base = pitch * Math.cos(PRESSURE_ANGLE);
  const tip = pitch + MODULE;
  const root = pitch - 1.25 * MODULE;
  const halfTooth = (r: number) =>
    Math.PI / (2 * teeth) + involute(PRESSURE_ANGLE) - (r > base ? involute(Math.acos(base / r)) : 0);
  const radii = [root, ...[0, 0.25, 0.5, 0.75, 1].map((k) => mix(Math.max(base, root + 0.5), tip, k))];
  const fillet = (r: number) => (r === root ? 0.02 : 0);

  const points: [number, number][] = [];
  for (let i = 0; i < teeth; i++) {
    const centre = (i * TAU) / teeth;
    for (const r of radii) points.push([r, centre - halfTooth(r) - fillet(r)]);
    points.push([tip, centre]);
    for (const r of [...radii].reverse()) points.push([r, centre + halfTooth(r) + fillet(r)]);
  }
  return points.map(([r, a]) => [r * Math.cos(a), r * Math.sin(a)]);
}

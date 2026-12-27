/**
 * A gear hobbing machine around the blank, whose axis stands upright (z). The cutter turns on a
 * level spindle and feeds down; the blank turns with it on the table. Sizes in mm.
 */

import { boxBetween, chain, move, rodBetween, scale, TAU, turnZ, Z_TO_X, type Mat4, type Vec3 } from "../math";
import { ease, mix } from "../timeline";
import { cutterHeight, machineTurn } from "./ourGear";
import type { Place } from "./types";

/** The cutter's side of the machine: x points from the blank to the cutter, y along its spindle. */
const CUTTER_SIDE = turnZ(Math.atan2(0.6, -0.8));
const Z_ALONG_SPINDLE: Mat4 = [1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1];

export function machine(t: number, place: Place) {
  const z = cutterHeight(t);
  // The cutter comes in before cutting and backs away after.
  const cutterX = 39.5 + 26 * (1 - ease(8.4, 8.9, t)) + 30 * ease(12.05, 12.6, t);
  const blank = turnZ(machineTurn(t));
  const box = (...limits: Parameters<typeof boxBetween>) => place("cube", chain(CUTTER_SIDE, boxBetween(...limits)));
  const disc = (radius: number, bottom: number, height: number) =>
    place("cylinder", chain(move(0, 0, bottom), scale(radius, radius, height)));

  // Arbor, clamp nut, spacer, fixture and table under the blank
  place("cylinder", chain(blank, move(0, 0, -40), scale(7.9, 7.9, 76)));
  place("hexagon", chain(blank, move(0, 0, 7.6), scale(13, 13, 7)));
  disc(9.5, 14.6, 3);
  disc(16.5, -20, 12.5);
  place("cone", chain(move(0, 0, -37), scale(34, 34, 21)));
  disc(54, -46, 9);
  for (let i = 0; i < 6; i++) place("cube", chain(blank, turnZ((i * TAU) / 6), boxBetween(38, 53.6, -2, 2, -38, -36.6)));
  disc(50, -50, 4);
  disc(63, -64, 14);
  box(-80, 190, -90, 90, -96, -64);
  box(-84, 194, -94, 94, -104, -96);

  // Cutter on its spindle, bearings, head and motor
  const spindle = chain(CUTTER_SIDE, move(cutterX, 0, z), Z_ALONG_SPINDLE);
  const onSpindle = (shape: "cylinder" | "collar", radius: number, from: number, length: number, x = 0, y = 0) =>
    place(shape, chain(spindle, move(x, y, from), scale(radius, radius, length)));
  const head = (x0: number, x1: number, y0: number, y1: number, z0: number, z1: number) =>
    box(cutterX + x0, cutterX + x1, y0, y1, z + z0, z + z1);
  place("hob", chain(spindle, turnZ(t * TAU * 2.7)));
  onSpindle("cylinder", 8, -62, 124);
  onSpindle("collar", 12, -29, 5);
  onSpindle("collar", 12, 24, 5);
  head(-15, 40, -46, -32, -19, 19);
  head(-15, 40, 32, 46, -19, 19);
  head(26, 64, -52, 52, -30, 30);
  head(30, 58, -44, 44, 30, 36);
  for (const y of [-39, 39])
    for (const u of [-13, 13])
      place("hexagon", chain(CUTTER_SIDE, move(cutterX - 17.5, y, z + u), Z_TO_X, scale(2.4, 2.4, 3)));
  onSpindle("cylinder", 23, -112, 60, 42, 2);
  for (let i = 0; i < 5; i++) onSpindle("cylinder", 25, -108 + i * 9, 4, 42, 2);
  onSpindle("cylinder", 17, -118, 6, 42, 2);

  // Column with its slideways, and the arm that steadies the arbor from above
  box(118, 196, -66, 66, -64, 170);
  box(106, 118, -46, -32, -64, 166);
  box(106, 118, 32, 46, -64, 166);
  place("cylinder", chain(CUTTER_SIDE, move(111, 0, -64), scale(5, 5, 230)));
  box(cutterX + 62, 112, -50, 50, z - 26, z + 26);
  box(-12, 120, -14, 14, 64, 82);
  box(-15, 15, -16, 16, 58, 85);
  disc(11, 40, 18);
  disc(13.5, 44, 4);
  place("cone", chain(move(0, 0, 42), scale(10, 10, -9)));

  // Coolant pipe
  const pipe = ([[30, -34, 36], [22, -28, 50], [2, -14, 44], [-8, -7, 27]] as Vec3[]).map(([x, y, up]): Vec3 => {
    const [px, py] = [cutterX + x, y];
    return [CUTTER_SIDE[0] * px + CUTTER_SIDE[4] * py, CUTTER_SIDE[1] * px + CUTTER_SIDE[5] * py, z + up];
  });
  for (let i = 0; i < 3; i++) place("cylinder", rodBetween(pipe[i], pipe[i + 1], i === 2 ? 2 : 2.8));

  // Operator panel
  place("cylinder", chain(move(118, -6, -96), scale(4, 4, 96)));
  const panel = chain(move(118, -6, 28), turnZ(-0.35));
  place("cube", chain(panel, boxBetween(-30, 30, -7, 7, -28, 30)));
  place("cube", chain(panel, boxBetween(-23, 12, -8, -6.8, -4, 23)));
  for (let i = 0; i < 6; i++) {
    const x = -22 + (i % 3) * 12;
    const low = -13 - (i > 2 ? 9 : 0);
    place("cube", chain(panel, boxBetween(x, x + 7, -8.4, -6.8, low, low + 6)));
  }

  chips(t, place);
}

/** Chips flying off the cut. Each repeats every 0.62 s from wherever the cutter then is. */
function chips(t: number, place: Place) {
  const life = 0.62;
  for (let i = 0; i < 26; i++) {
    const offset = (i * 0.618) % 1;
    const age = (t + offset * life) % life;
    const born = t - age;
    if (born < 9.2 || born > 12) continue;
    const k = (i * 7.13 + Math.floor(born / life) * 3.7) % 1;
    const x = -19 + ((k - 0.5) * 60 - 18) * age;
    const y = 14 - (46 + offset * 46) * age;
    const z = cutterHeight(born) + (26 + k * 40) * age - 190 * age * age;
    const tumble: Mat4 = [1, 0, 0, 0, 0, 0.6, 0.8, 0, 0, -0.8, 0.6, 0, 0, 0, 0, 1];
    place("cube", chain(move(x, y, z), turnZ(i + age * 15), tumble, scale(mix(3, 3.8, k), 0.6, 1.5)));
  }
}

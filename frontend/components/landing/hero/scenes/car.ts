/**
 * The car is sketched around the running engine, from the tail forward, until the bonnet closes
 * over it. Then the gear's red spreads to the whole car and it drives off. The car stays where it
 * is and the road moves past, until it pulls out of the picture at the end.
 */

import { FRONT_AXLE, GROUND, halfWidthAt, onTop, REAR_AXLE, WHEEL_RADIUS } from "../carShapes";
import { boxBetween, chain, move, scale, TAU, turnZ, Z_TO_X, Z_TO_Y, type Mat4 } from "../math";
import { ease } from "../timeline";
import type { Place } from "./types";

/** Turns about the x axis: a positive angle tips +y towards +z. */
const turnX = (angle: number): Mat4 => {
  const c = Math.cos(angle);
  const s = Math.sin(angle);
  return [1, 0, 0, 0, 0, c, s, 0, 0, -s, c, 0, 0, 0, 0, 1];
};

const STARTS = 21.1;
const FULL_SPEED = 22.5;
const SPEED = 1500;

/** The bonnet is shut: engine and gear are out of sight and need no drawing. */
export const BONNET_SHUT = 21;

/** How far the car has driven. */
function driven(t: number): number {
  if (t < STARTS) return 0;
  const ramp = FULL_SPEED - STARTS;
  if (t < FULL_SPEED) return (SPEED * (t - STARTS) ** 2) / (2 * ramp);
  return SPEED * (ramp / 2 + t - FULL_SPEED);
}

export function car(t: number, place: Place) {
  const distance = driven(t);
  const red = ease(20.7, 21.9, t);
  const leaving = 2600 * Math.max(0, t - 24.4) ** 2;
  const moving = ease(STARTS, FULL_SPEED, t);
  // The body leans back as it pulls away and shakes a little on the road.
  const shake = moving * (1.6 * Math.sin(t * 23) + 1.1 * Math.sin(t * 37));
  const body = move(0, shake, leaving);
  const paint = { red };
  const box = (dark: number, ...limits: Parameters<typeof boxBetween>) => place("cube", chain(body, boxBetween(...limits)), { dark });

  place("carBody", body, paint);
  place("carCabin", body, paint);
  place("carBonnet", body, paint);
  place("carDoor", body, paint);
  place("carSideIntake", body, { dark: 0.75 });
  for (const glass of ["carWindscreen", "carFrontWindow", "carRearWindow", "carBackWindow"] as const) place(glass, body, { dark: 0.42 });

  // Face: a splitter under the nose, three dark intakes, round lamps in the fronts of the wings
  // (the nose bulges forward up to 22 in the middle: the intakes stand just proud of it)
  box(0.75, -300, 300, -172, -165, 205, 270);
  box(0.85, -120, 120, -122, -52, 250, 274);
  for (const x of [-1, 1]) {
    box(0.85, x * 150, x * 228, -124, -68, 246, 264);
    const [lx, ly, lz] = onTop(206, x * 0.74);
    const lamp = chain(body, move(lx, ly - 7, lz), turnX(-0.7));
    place("cylinder", chain(lamp, scale(46, 46, 10)), { dark: 0.55 });
    place("sphere", chain(lamp, move(0, 0, 10), scale(38, 38, 12)), {});
  }
  // Side: black skirt between the wheels, handle, mirror
  box(0.7, 300, 352, -186, -162, -962, -178);
  box(0, 348, 360, 70, 80, -790, -735);
  place("sphere", chain(body, move(350, 188, -470), scale(32, 20, 16)), paint);
  // Rear wing on two posts
  for (const x of [-195, 195]) box(0.7, x - 10, x + 10, 140, 224, -1418, -1390);
  box(0.7, -336, 336, 218, 230, -1482, -1372);
  for (const x of [-1, 1]) box(0.7, x * 326, x * 338, 198, 240, -1488, -1366);

  const roll = turnZ((distance + leaving) / WHEEL_RADIUS);
  for (const axle of [FRONT_AXLE, REAR_AXLE]) {
    // The arch is a dark disc just outside the body's side; the tyre's face is flush with it.
    const arch = halfWidthAt(axle) + 3;
    for (const side of [1, -1]) {
      const at = (x: number) => move(x, GROUND + WHEEL_RADIUS, axle + leaving);
      if (side > 0) place("cylinder", chain(at(200), Z_TO_X, scale(156, 156, arch - 200)), { dark: 0.85 });
      const wheel = chain(at(side > 0 ? arch - 90 : -arch), Z_TO_X, roll);
      place("tyre", wheel, { dark: 0.6 });
      if (side < 0) continue;
      // Brake disc and caliper behind the spokes: the caliper does not turn with the wheel
      place("cylinder", chain(wheel, move(0, 0, 40), scale(90, 90, 8)), { dark: 0.35 });
      place("cube", chain(at(arch - 90), Z_TO_X, boxBetween(-34, 34, 58, 92, 50, 70)), paint);
      // Dark rim, light spokes
      place("cylinder", chain(wheel, move(0, 0, 78), scale(106, 106, 5)), { dark: 0.85 });
      for (let i = 0; i < 8; i++) place("cube", chain(wheel, turnZ((i * TAU) / 8), boxBetween(20, 103, -9, 9, 82, 90)));
      place("cylinder", chain(wheel, move(0, 0, 80), scale(24, 24, 14)));
    }
  }

  road(distance, leaving, moving, place);
}

/** What stands still while the car drives, so it moves backwards in the picture. */
function road(distance: number, leaving: number, moving: number, place: Place) {
  /** The i-th of a row of things `gap` apart, wrapped round so the row never ends. */
  const along = (i: number, count: number, gap: number, offset = 0) => {
    const length = count * gap;
    return ((((i * gap + offset - distance) % length) + length) % length) - length * 0.62;
  };
  place("cylinder", chain(move(0, GROUND, -625 + leaving), Z_TO_Y, scale(370, 900, 1)), { dark: 0.55 }); // shadow
  place("cube", boxBetween(-640, -628, GROUND, GROUND + 5, -5200, 3000));
  for (let i = 0; i < 14; i++) {
    const z = along(i, 14, 420);
    place("cube", boxBetween(560, 580, GROUND, GROUND + 2, z, z + 190));
  }
  // Air rushing past, behind the car
  if (moving > 0.3)
    for (let i = 0; i < 7; i++) {
      const z = along(i, 7, 610, i * 230) * 1.5;
      const y = 60 + ((i * 97) % 330);
      place("cube", boxBetween(-440, -437, y, y + 2.5, z, z + 330 * moving));
    }
}

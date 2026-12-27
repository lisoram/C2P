/**
 * The car is sketched around the running engine, from the tail forward, until the bonnet closes
 * over it. Then the gear's red spreads to the whole car and it drives off. The car stays where it
 * is and the road moves past, until it pulls out of the picture at the end.
 */

import { FRONT_AXLE, GROUND, REAR_AXLE, WHEEL_RADIUS } from "../carShapes";
import { boxBetween, chain, move, rodBetween, scale, TAU, turnZ, Z_TO_X, Z_TO_Y } from "../math";
import { ease } from "../timeline";
import type { Place } from "./types";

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
  for (const glass of ["carWindscreen", "carFrontWindow", "carRearWindow"] as const) place(glass, body, { dark: 0.42 });

  // Face: grille, lamps, bumper
  box(0.75, -150, 150, -48, 40, 246, 256);
  for (let i = 0; i < 4; i++) box(0, -150, 150, -34 + i * 21, -28 + i * 21, 254, 261);
  for (const x of [-205, 205]) {
    place("cylinder", chain(body, move(x, 2, 236), scale(47, 47, 26)), {});
    place("sphere", chain(body, move(x, 2, 258), scale(37, 37, 13)), {});
  }
  place("cylinder", chain(body, rodBetween([-300, -92, 254], [300, -92, 254], 17)), {});
  place("cylinder", chain(body, rodBetween([300, -92, 254], [338, -92, 170], 17)), {});
  // Side: sill, handle, mirror
  box(0.55, 300, 352, -172, -150, -960, -180);
  box(0, 346, 358, 62, 72, -790, -735);
  place("sphere", chain(body, move(348, 178, -455), scale(30, 21, 17)), paint);

  const roll = turnZ((distance + leaving) / WHEEL_RADIUS);
  for (const axle of [FRONT_AXLE, REAR_AXLE])
    for (const side of [1, -1]) {
      const at = (x: number) => move(x, GROUND + WHEEL_RADIUS, axle + leaving);
      if (side > 0) place("cylinder", chain(at(200), Z_TO_X, scale(156, 156, 147)), { dark: 0.85 }); // wheel arch
      const wheel = chain(at(side > 0 ? 274 : -358), Z_TO_X, roll);
      place("tyre", wheel, { dark: 0.6 });
      if (side < 0) continue;
      place("cylinder", chain(wheel, move(0, 0, 60), scale(94, 94, 6)), { dark: 0.62 });
      for (let i = 0; i < 6; i++) place("cube", chain(wheel, turnZ((i * TAU) / 6), boxBetween(14, 92, -10, 10, 66, 86)));
      place("cylinder", chain(wheel, move(0, 0, 66), scale(24, 24, 27)));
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
  for (let i = 0; i < 8; i++) {
    const z = along(i, 8, 980, (i % 3) * 170);
    const x = -1150 - (i % 2) * 420;
    const tall = 1 + ((i * 7) % 5) * 0.09;
    place("cylinder", rodBetween([x, GROUND, z], [x, GROUND + 200 * tall, z], 20));
    // a pine: three skirts of branches
    [[120, 205, 300], [290, 160, 260], [440, 112, 250]].forEach(([up, wide, high]) =>
      place("cone", chain(move(x, GROUND + up * tall, z), Z_TO_Y, scale(wide, wide, high * tall))),
    );
  }
  // Air rushing past, behind the car
  if (moving > 0.3)
    for (let i = 0; i < 7; i++) {
      const z = along(i, 7, 610, i * 230) * 1.5;
      const y = 60 + ((i * 97) % 330);
      place("cube", boxBetween(-440, -437, y, y + 2.5, z, z + 330 * moving));
    }
}

/**
 * The car is sketched around the running engine, from the tail forward, until the bonnet closes
 * over it. Then the gear's red spreads to the whole car and it drives off. The car stays where it
 * is and the road moves past, until it pulls out of the picture at the end.
 */

import { FRONT_AXLE, GROUND, REAR_AXLE, WHEEL_RADIUS } from "../carShapes";
import { boxBetween, chain, move, rodBetween, scale, TAU, turnZ, Z_TO_X, Z_TO_Y } from "../math";
import { ease } from "../timeline";
import type { Place } from "./types";

/**
 * The car is made in sizes of its own; here it is set over the engine, a little larger, so that
 * its low bonnet just covers the engine's cam gear.
 */
const FRAME = chain(move(0, 72, 0), scale(1.15, 1.15, 1.15));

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
  const body = chain(FRAME, move(0, shake, leaving));
  const paint = { red, gloss: red };
  const glass = { dark: 0.55, gloss: 0.8 * red };
  const black = { dark: 0.86 };
  const box = (dark: number, ...limits: Parameters<typeof boxBetween>) => place("cube", chain(body, boxBetween(...limits)), { dark });

  for (const shape of ["carBody", "carCabin", "carArches", "carBonnet", "carBonnetBulge", "carDoor"] as const) place(shape, body, paint);
  for (const shape of ["carWindscreen", "carWindows"] as const) place(shape, body, glass);
  for (const shape of ["carGrille", "carIntakes", "carBonnetVents", "carSideVent", "carRearVent", "carSplitter", "carPillar", "carLamps", "carHandle"] as const) place(shape, body, black);
  place("carGrilleBars", body, { dark: 0.45 });
  place("carLampLight", body, { dark: -0.6 });
  place("carLampEyes", body, { dark: -0.4 });

  // Skirt between the wheels, mirrors, rear wing on two posts
  box(0.8, -340, 350, -198, -176, -960, -172);
  for (const side of [1, -1]) {
    place("cylinder", chain(body, rodBetween([side * 286, 84, -500], [side * 322, 112, -494], 6)), black);
    place("carMirror", chain(body, move(side * 338, 122, -494)), paint);
    box(0.8, side * 196 - 4, side * 196 + 4, 110, 176, -1452, -1422);
    box(0.8, side * 330 - 3, side * 330 + 3, 160, 194, -1500, -1396);
  }
  box(0.8, -330, 330, 176, 184, -1494, -1402);

  const roll = turnZ((distance + leaving) / WHEEL_RADIUS);
  for (const [axle, face] of [[FRONT_AXLE, 380], [REAR_AXLE, 398]]) {
    const at = (x: number) => chain(body, move(x, GROUND + WHEEL_RADIUS - shake, axle), Z_TO_X);
    place("cylinder", chain(at(-240), scale(154, 154, 500)), { dark: 0.92 }); // the dark behind the wheel
    const size = WHEEL_RADIUS / 135; // the tyre's own radius
    const wheel = chain(at(face - 92), roll);
    place("tyre", chain(wheel, scale(size, size, 1)), { dark: 0.68 });
    place("tyre", chain(at(-face), roll, scale(size, size, 1)), { dark: 0.68 });
    // Rim with its lip, brake disc and caliper, ten thin spokes in pairs, hub
    place("cylinder", chain(wheel, move(0, 0, 40), scale(108, 108, 4)), { dark: 0.9 });
    place("cylinder", chain(wheel, move(0, 0, 46), scale(80, 80, 5)), { dark: 0.3 });
    place("cube", chain(at(face - 92), boxBetween(-32, 32, 50, 84, 50, 62)), paint);
    place("rim", chain(wheel, move(0, 0, 70), scale(112, 112, 18)), { dark: -0.35 });
    for (let i = 0; i < 10; i++) {
      const [a, b] = [((i >> 1) * TAU) / 5 + (i % 2 ? 0.12 : -0.12), ((i >> 1) * TAU) / 5 + (i % 2 ? 0.27 : -0.27)];
      place("cylinder", chain(wheel, rodBetween([22 * Math.cos(a), 22 * Math.sin(a), 68], [106 * Math.cos(b), 106 * Math.sin(b), 80], 5)), { dark: -0.35 });
    }
    place("cylinder", chain(wheel, move(0, 0, 60), scale(24, 24, 16)), { dark: -0.35 });
    place("cylinder", chain(wheel, move(0, 0, 76), scale(11, 11, 3)), { dark: 0.6 });
  }

  road(distance, leaving, moving, place);
}

/** What stands still while the car drives, so it moves backwards in the picture. */
function road(distance: number, leaving: number, moving: number, place: Place) {
  const inFrame = (...limits: Parameters<typeof boxBetween>) => chain(FRAME, boxBetween(...limits));
  /** The i-th of a row of things `gap` apart, wrapped round so the row never ends. */
  const along = (i: number, count: number, gap: number, offset = 0) => {
    const length = count * gap;
    return ((((i * gap + offset - distance) % length) + length) % length) - length * 0.62;
  };
  place("cylinder", chain(FRAME, move(0, GROUND, -600 + leaving), Z_TO_Y, scale(372, 960, 1)), { dark: 0.55 }); // shadow
  place("cube", inFrame(-640, -628, GROUND, GROUND + 4, -5200, 3000));
  for (let i = 0; i < 14; i++) {
    const z = along(i, 14, 420);
    place("cube", inFrame(560, 580, GROUND, GROUND + 2, z, z + 190));
  }
  // Air rushing past, behind the car
  if (moving > 0.3)
    for (let i = 0; i < 7; i++) {
      const z = along(i, 7, 610, i * 230) * 1.5;
      const y = 60 + ((i * 97) % 330);
      place("cube", inFrame(-440, -437, y, y + 2.5, z, z + 330 * moving));
    }
}

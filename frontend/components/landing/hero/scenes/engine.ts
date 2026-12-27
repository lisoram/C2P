/**
 * A four-cylinder engine cut open on the near side. Our gear (at 0, 0, 0) carries the drive from
 * the crankshaft below to the camshaft above. Everything follows from the crank's angle: rods and
 * pistons by their geometry, the cam at half speed (48 teeth against 24). Sizes in mm.
 */

import { HALF_WIDTH as W, MODULE, TEETH } from "../gear";
import { boxBetween, chain, move, scale, TAU, turnZ, Z_TO_Y } from "../math";
import { crankTurn } from "./ourGear";
import type { Place } from "./types";

const CRANK_Y = -MODULE * TEETH; // one gear pitch diameter below
const CAM_Y = (MODULE * (TEETH + 2 * TEETH)) / 2;
const THROW = 16;
const ROD = 62;
const CYLINDERS = 4;
const cylinderZ = (i: number) => -38 - 44 * i;
const REAR = cylinderZ(CYLINDERS - 1) - 26;
/** Inner pistons run opposite the outer ones. */
const CRANK_PHASE = [0, Math.PI, Math.PI, 0];
/** Each cylinder's place in the firing order, as the cam sees it. */
const CAM_PHASE = [0, 1.5, 0.5, 1].map((k) => k * Math.PI);

export function engine(t: number, place: Place) {
  const angle = crankTurn(t);
  const crank = chain(move(0, CRANK_Y, 0), turnZ(angle));
  const cam = chain(move(0, CAM_Y, 0), turnZ(angle / 2));
  const box = (...limits: Parameters<typeof boxBetween>) => place("cube", boxBetween(...limits));

  // Timing gears on both sides of ours, each turned half a tooth so they mesh
  place("teeth", chain(crank, turnZ(TAU / (4 * 12)), move(0, 0, -W), scale(1, 1, 2 * W)));
  place("web", crank);
  place("hub", chain(crank, move(0, 0, -W), scale(1, 1, 2 * W)));
  place("cylinder", chain(crank, move(0, 0, -12), scale(8, 8, 24)));
  place("hexagon", chain(crank, move(0, 0, 8), scale(11, 11, 6)));
  place("camTeeth", chain(cam, turnZ(TAU / (4 * 24)), move(0, 0, -W), scale(1, 1, 2 * W)));
  place("camWeb", cam);
  place("cylinder", chain(cam, move(0, 0, -12), scale(8, 8, 22)));
  place("hexagon", chain(cam, move(0, 0, 8), scale(11, 11, 5)));
  for (let i = 0; i < 5; i++) place("cylinder", chain(cam, turnZ((i * TAU) / 5), move(27, 0, 2.4), scale(6.5, 6.5, 0.9)));
  place("cylinder", chain(move(0, 0, -13), scale(7.8, 7.8, 22)));
  place("hexagon", chain(move(0, 0, 8), scale(10.5, 10.5, 5)));

  // Block: far wall, front and rear plates, sump, head
  box(-34, -27, -84, 48, REAR, -12);
  box(-34, 20, -84, -2, -16, -12);
  box(-34, 24, -2, 56, -16, -12);
  box(-34, 24, -90, -84, REAR - 4, -12);
  box(-34, 30, -84, -78, REAR, -12);
  box(-34, 24, -84, 50, REAR - 4, REAR);
  box(-34, 3, 46, 53, REAR, -12);
  box(-34, -27, 53, 96, REAR, -12);
  for (let i = 0; i <= CYLINDERS; i++) box(-27, 0, CRANK_Y - 14, CRANK_Y - 3, -20 - 44 * i, -16 - 44 * i);

  place("cylinder", chain(crank, move(0, 0, REAR - 10), scale(8.5, 8.5, -REAR)));
  place("flywheel", chain(crank, move(0, 0, REAR - 22)));
  place("cylinder", chain(cam, move(0, 0, REAR), scale(5.8, 5.8, -REAR)));
  for (let i = 0; i < CYLINDERS; i++) {
    crankAndPiston(angle, i, place);
    valves(angle, i, place);
  }
}

function crankAndPiston(angle: number, i: number, place: Place) {
  const z = cylinderZ(i);
  const total = angle + CRANK_PHASE[i];
  const arm = chain(move(0, CRANK_Y, 0), turnZ(total));
  for (const side of [-11, 11]) {
    place("cube", chain(arm, boxBetween(-8.5, 8.5, -10, THROW + 7.5, z + side - 2.8, z + side + 2.8)));
    place("cylinder", chain(arm, move(0, -9, z + side - 2.8), scale(17, 13, 5.6)));
  }
  place("cylinder", chain(arm, move(0, THROW, z - 9), scale(7, 7, 18)));

  const pinX = -THROW * Math.sin(total);
  const pinY = CRANK_Y + THROW * Math.cos(total);
  const pistonY = pinY + Math.sqrt(ROD * ROD - pinX * pinX);
  const rod = chain(move(pinX, pinY, z), turnZ(Math.atan2(pistonY - pinY, -pinX) - Math.PI / 2));
  place("collar", chain(move(pinX, pinY, z - 4.5), scale(11.5, 11.5, 9)));
  place("cube", chain(rod, boxBetween(-4.6, 4.6, 10, ROD - 5, -2.6, 2.6)));
  place("cube", chain(rod, boxBetween(-2.4, 2.4, 14, ROD - 10, -3.6, 3.6)));
  place("collar", chain(move(0, pistonY, z - 4), scale(6.6, 6.6, 8)));
  place("piston", chain(move(0, pistonY, z), Z_TO_Y));
  place("liner", chain(move(0, -14, z), Z_TO_Y, scale(1, 1, 60)));
}

/** Two valves per cylinder. The round lobe sits off centre and pushes its valve down. */
function valves(angle: number, i: number, place: Place) {
  for (const side of [-10, 10]) {
    const z = cylinderZ(i) + side;
    const phase = CAM_PHASE[i] + (side > 0 ? 0 : 1.9);
    const tappet = CAM_Y + 4.2 * Math.sin(angle / 2 + phase) - 10.6;
    place("cylinder", chain(move(0, CAM_Y, 0), turnZ(angle / 2 + phase), move(4.2, 0, z - 3.5), scale(9.4, 9.4, 7)));
    place("cylinder", chain(move(0, tappet - 4.5, z), Z_TO_Y, scale(7, 7, 5)));
    place("spring", chain(move(0, 52, z), Z_TO_Y, scale(1, 1, tappet - 56)));
    place("cylinder", chain(move(0, tappet - 20, z), Z_TO_Y, scale(1.6, 1.6, 18)));
    place("cone", chain(move(0, tappet - 21, z), Z_TO_Y, scale(7.4, 7.4, 4)));
  }
}

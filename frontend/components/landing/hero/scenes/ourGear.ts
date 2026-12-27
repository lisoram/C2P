/**
 * Our gear, always red and always at 0, 0, 0. For the machine it winds back to a plain blank;
 * then teeth exist only above the height the cutter has reached.
 */

import { HALF_WIDTH as W } from "../gear";
import { chain, move, scale, TAU, turnZ } from "../math";
import { clamp, ease, mix, progress } from "../timeline";
import type { Part } from "./types";

const CUT_FROM = 8.5;
const CUT_TO = 12.1;
const STOPPED = 12.9;

/** Height of the cutter: it feeds down past both faces of the gear. */
export const cutterHeight = (t: number) => mix(13, -10, progress(8.9, 12, t));

/** How far the machine has turned the gear. It stops after 3.25 turns: a whole 78 teeth, so it meshes with the engine. */
export function machineTurn(t: number): number {
  const slowing = 0.37 * (1 - (1 - progress(CUT_TO, STOPPED, t)) ** 2);
  return TAU * (0.8 * (clamp(t, CUT_FROM, CUT_TO) - CUT_FROM) + slowing);
}

/** Angle of the engine's crankshaft: from rest up to speed. */
export function crankTurn(t: number): number {
  const from = 14.9;
  const upToSpeed = 16.4;
  const speed = TAU * 0.62;
  if (t < from) return 0;
  if (t < upToSpeed) return (speed * (t - from) ** 2) / (2 * (upToSpeed - from));
  return speed * ((upToSpeed - from) / 2 + (t - upToSpeed));
}

export function ourGear(t: number, parts: Part[]) {
  const windingBack = t < 8.4;
  const cut = windingBack ? mix(-W, W, ease(7.35, 8.15, t)) : t > 12 ? -W : clamp(cutterHeight(t), -W, W);
  const red = windingBack ? 1 - ease(7.5, 8.4, t) : ease(12.1, 13, t);
  // In the engine it sits between crank and cam, so it turns against the crank.
  const turn = turnZ(machineTurn(t) - crankTurn(t));

  if (cut < W) parts.push({ shape: "teeth", matrix: chain(turn, move(0, 0, cut), scale(1, 1, W - cut)), id: 1, red: 1 });
  if (cut > -W) parts.push({ shape: "blank", matrix: chain(turn, move(0, 0, -W), scale(1, 1, cut + W)), id: 2, red: 0 });
  parts.push({ shape: "web", matrix: turn, id: 3, red });
  parts.push({ shape: "hub", matrix: chain(turn, move(0, 0, -W), scale(1, 1, 2 * W)), id: 3, red });
}

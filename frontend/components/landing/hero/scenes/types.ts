import type { Mat4 } from "../math";
import type { Shape } from "../meshes";

/** One part of a scene. `red` is 0 (graphite) to 1 (red pencil). Parts with the same id get no line between them. */
export type Part = { shape: Shape; matrix: Mat4; id: number; red: number };

/** Ids up to here belong to our gear, which has its own reveal; everything else comes after. */
export const LAST_GEAR_ID = 39;
/** Ids travel through the shader as one byte. */
const LAST_ID = 250;

export type Place = (shape: Shape, matrix: Mat4) => void;

/** Collects a scene's parts, giving each its own id. */
export function collector(parts: Part[]): Place {
  let id = LAST_GEAR_ID + 1;
  return (shape, matrix) => {
    id = id >= LAST_ID ? LAST_GEAR_ID + 2 : id + 1;
    parts.push({ shape, matrix, id, red: 0 });
  };
}

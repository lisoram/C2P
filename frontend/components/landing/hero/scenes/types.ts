import type { Mat4 } from "../math";
import type { Shape } from "../meshes";

/** `red`: 0 (graphite) to 1 (red pencil). `dark`: 0 to 1, for tyres, glass and shadow. `gloss`: 0 to 1, how much it mirrors. */
export type Tone = { red?: number; dark?: number; gloss?: number };

/** One part of a scene. Parts with the same id get no line between them. */
export type Part = { shape: Shape; matrix: Mat4; id: number } & Tone;

/**
 * Which group a part is in, by its id. Each group is drawn in on its own: our gear, what is
 * around it, and the car. Ids travel through the shader as one byte; shaders.ts has the same limits.
 */
export const IDS = { gear: [1, 39], around: [40, 169], car: [170, 250] } as const;

export type Place = (shape: Shape, matrix: Mat4, tone?: Tone) => void;

/** Collects a scene's parts, giving each its own id within the group. */
export function collector(parts: Part[], [first, last]: readonly [number, number]): Place {
  let id = first - 1;
  return (shape, matrix, tone) => {
    id = id >= last ? first : id + 1;
    parts.push({ shape, matrix, id, ...tone });
  };
}

/** The little vector and matrix maths the 3D scenes need (4×4 matrices, column by column). */

export type Vec3 = [number, number, number];
export type Mat4 = number[];

export const TAU = Math.PI * 2;

export const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const cross = (a: Vec3, b: Vec3): Vec3 => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
export const normalize = (v: Vec3): Vec3 => {
  const length = Math.hypot(...v) || 1;
  return [v[0] / length, v[1] / length, v[2] / length];
};
export const mixVec = (a: Vec3, b: Vec3, k: number): Vec3 => [
  a[0] + (b[0] - a[0]) * k,
  a[1] + (b[1] - a[1]) * k,
  a[2] + (b[2] - a[2]) * k,
];

function multiply(a: Mat4, b: Mat4): Mat4 {
  const out = new Array<number>(16);
  for (let c = 0; c < 4; c++)
    for (let r = 0; r < 4; r++)
      out[c * 4 + r] =
        a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
  return out;
}

/** Applies the matrices from right to left, as written. */
export const chain = (...matrices: Mat4[]): Mat4 => matrices.reduce(multiply);
export const move = (x: number, y: number, z: number): Mat4 => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1];
export const scale = (x: number, y: number, z: number): Mat4 => [x, 0, 0, 0, 0, y, 0, 0, 0, 0, z, 0, 0, 0, 0, 1];
export const turnZ = (angle: number): Mat4 => {
  const c = Math.cos(angle);
  const s = Math.sin(angle);
  return [c, s, 0, 0, -s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
};
/** Turns a part that was made along z so that it points along another axis. */
export const Z_TO_X: Mat4 = [0, 0, -1, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1];
export const Z_TO_Y: Mat4 = [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1];

/** The unit cube stretched to fill these limits. */
export const boxBetween = (x0: number, x1: number, y0: number, y1: number, z0: number, z1: number): Mat4 => [
  x1 - x0, 0, 0, 0,
  0, y1 - y0, 0, 0,
  0, 0, z1 - z0, 0,
  (x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2, 1,
];

/** The unit cylinder stretched from one point to another. */
export function rodBetween(from: Vec3, to: Vec3, radius: number): Mat4 {
  const d: Vec3 = [to[0] - from[0], to[1] - from[1], to[2] - from[2]];
  const length = Math.hypot(...d);
  const z = normalize(d);
  const x = normalize(cross(Math.abs(z[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0], z));
  const y = cross(z, x);
  return [
    ...x.map((v) => v * radius), 0,
    ...y.map((v) => v * radius), 0,
    ...z.map((v) => v * length), 0,
    ...from, 1,
  ];
}

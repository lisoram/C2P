/**
 * The blueprint: a sheet in the brand red slides over the sketch, then the sizes and their
 * tolerances appear one at a time, then the tables. The gear is an example; the tolerances are
 * common ones for its size (ISO 286 h10 outside, H7 bore, JS9 keyway; ISO 2768-mK for the rest).
 */

import type { Camera } from "./camera";
import { HALF_WIDTH, KEYWAY_TOP, TIP_RADIUS } from "./gear";
import { COLOUR } from "./palette";
import { random } from "./random";
import { SECTION_X } from "./sketch";
import { clamp, ease, mix, progress } from "./timeline";

/** How much of the sheet has come in, 0 to 1. */
export const sheetReach = (now: number) => ease(4.4, 5.15, now);
/** How visible the sheet still is; it fades as the gear tips into 3D (scene time). */
export const sheetAlpha = (t: number) => 1 - ease(5.95, 6.75, t);
/** The sizes and tables go before the gear moves (scene time). */
export const sizesAlpha = (t: number) => 1 - ease(5.75, 6.15, t);

/** The sheet's place on the stage: paper-shaped and centred, not the whole width. */
export function sheetBox(stageWidth: number, stageHeight: number, wide: boolean) {
  const width = wide ? Math.min(stageWidth, stageHeight * 1.5) : stageWidth;
  return { left: (stageWidth - width) / 2, width };
}

export function drawSheet(c: CanvasRenderingContext2D, reach: number, stageWidth: number, height: number, wide: boolean) {
  const { left, width } = sheetBox(stageWidth, height, wide);
  c.clearRect(0, 0, stageWidth, height);
  c.save();
  c.translate(left, 0);
  c.beginPath();
  c.rect(0, 0, width * reach, height);
  c.clip();
  const red = c.createRadialGradient(width / 2, height / 2, 20, width / 2, height / 2, width * 0.62);
  red.addColorStop(0, COLOUR.sheet);
  red.addColorStop(1, COLOUR.sheetEdge);
  c.fillStyle = red;
  c.fillRect(0, 4, width, height - 10);
  c.beginPath();
  c.rect(0, 4, width, height - 10);
  c.clip();

  const square = (height / 80) * 2.5;
  for (const [every, alpha] of [[1, 0.07], [4, 0.13]]) {
    c.strokeStyle = `rgba(255,232,228,${alpha})`;
    c.lineWidth = 1;
    c.beginPath();
    for (let x = (width / 2) % (square * every); x < width; x += square * every) {
      c.moveTo(x, 0);
      c.lineTo(x, height);
    }
    for (let y = (height / 2) % (square * every); y < height; y += square * every) {
      c.moveTo(0, y);
      c.lineTo(width, y);
    }
    c.stroke();
  }
  for (let i = 0; i < 900; i++) {
    c.fillStyle = random(i) > 0.5 ? "#ffffff12" : "#3a050522"; // paper specks
    c.fillRect(random(i + 1000) * width, random(i + 2000) * height, 1 + random(i + 3000) * 1.6, 1);
  }
  c.strokeStyle = COLOUR.chalkSoft;
  c.lineWidth = 1.4;
  c.strokeRect(12, 16, width - 24, height - 34);
  c.restore();
}

type Point = [number, number];

/** Drawing helpers for one frame. Points are in mm on the drawing, offsets in px. */
function draughtsman(c: CanvasRenderingContext2D, camera: Camera, alpha: number, size: number) {
  const at = (p: Point) => camera.project([...p, 0]);
  const font = (px: number) => `600 ${Math.max(11, Math.round(px * size))}px Inter, sans-serif`;

  return {
    at,
    line(k: number, points: Point[]) {
      if (k <= 0) return;
      const px = points.map(at);
      const lengths = px.slice(1).map((p, i) => Math.hypot(p[0] - px[i][0], p[1] - px[i][1]));
      let left = lengths.reduce((a, b) => a + b, 0) * k;
      c.globalAlpha = alpha;
      c.strokeStyle = COLOUR.chalk;
      c.lineWidth = 1.2;
      c.beginPath();
      c.moveTo(...px[0]);
      lengths.forEach((length, i) => {
        if (left <= 0) return;
        const u = Math.min(1, left / length);
        c.lineTo(mix(px[i][0], px[i + 1][0], u), mix(px[i][1], px[i + 1][1], u));
        left -= length;
      });
      c.stroke();
    },
    /** An arrow head with its tip at the point, pointing along dx, dy on screen. */
    arrow(k: number, tip: Point, dx: number, dy: number) {
      if (k <= 0) return;
      const [x, y] = at(tip);
      c.globalAlpha = k * alpha;
      c.fillStyle = COLOUR.chalk;
      c.beginPath();
      c.moveTo(x, y);
      c.lineTo(x - dx * 10 - dy * 3, y - dy * 10 - dx * 3);
      c.lineTo(x - dx * 10 + dy * 3, y - dy * 10 + dx * 3);
      c.fill();
    },
    /** A size and its tolerance: one text, or the upper limit over the lower one. */
    size(k: number, p: Point, [dx, dy]: Point, text: string, tolerance?: string | [string, string], upright = true, align: "left" | "center" | "right" = "center") {
      if (k <= 0) return;
      const [x, y] = at(p);
      c.save();
      c.globalAlpha = k * alpha;
      c.translate(x + dx, y + dy);
      if (!upright) c.rotate(-Math.PI / 2);
      c.textBaseline = "middle";
      c.textAlign = "left";
      const limits = tolerance === undefined ? [] : Array.isArray(tolerance) ? tolerance : [tolerance];
      const small = limits.length === 2 ? 12 : 16;
      c.font = font(16);
      const textWidth = c.measureText(text).width;
      c.font = font(small);
      const limitsWidth = limits.length ? Math.max(...limits.map((s) => c.measureText(s).width)) + 5 : 0;
      const total = textWidth + limitsWidth;
      const left = align === "center" ? -total / 2 : align === "right" ? -total : 0;
      c.fillStyle = COLOUR.tolerance;
      limits.forEach((s, i) => c.fillText(s, left + textWidth + 5, limits.length === 2 ? (i - 0.5) * Math.max(11, 12 * size) * 1.1 : 0));
      c.font = font(16);
      c.fillStyle = COLOUR.chalk;
      c.fillText(text, left, 0);
      c.restore();
    },
    /** A feature control frame: symbol, tolerance, datum A. */
    controlFrame(k: number, p: Point, [dx, dy]: Point, symbol: "runout" | "square", value: string) {
      if (k <= 0) return;
      const [px, py] = at(p);
      const h = 22 * size;
      const [a, b, d] = [24 * size, 42 * size, 22 * size];
      const x = px + dx;
      const y = py + dy - h / 2;
      c.globalAlpha = k * alpha;
      c.fillStyle = COLOUR.sheetFrame;
      c.fillRect(x, y, a + b + d, h);
      c.strokeStyle = COLOUR.chalk;
      c.lineWidth = 1.2;
      c.strokeRect(x, y, a, h);
      c.strokeRect(x + a, y, b, h);
      c.strokeRect(x + a + b, y, d, h);
      const [cx, cy, r] = [x + a / 2, y + h / 2, 6 * size];
      c.beginPath();
      c.moveTo(cx - r, cy + r);
      if (symbol === "square") {
        c.lineTo(cx + r, cy + r);
        c.moveTo(cx, cy + r);
        c.lineTo(cx, cy - r);
      } else {
        c.lineTo(cx + r, cy - r);
        c.moveTo(cx, cy - r + 1);
        c.lineTo(cx + r, cy - r);
        c.lineTo(cx + r - 1, cy);
      }
      c.stroke();
      c.font = font(13);
      c.textAlign = "center";
      c.textBaseline = "middle";
      c.fillStyle = COLOUR.tolerance;
      c.fillText(value, x + a + b / 2, cy + 1);
      c.fillStyle = COLOUR.chalk;
      c.fillText("A", x + a + b + d / 2, cy + 1);
    },
    /** The box that names the bore as datum A. */
    datum(k: number, from: Point, to: Point) {
      if (k <= 0) return;
      const [fx, fy] = at(from);
      const [x, y] = at(to);
      const box = 20 * size;
      c.globalAlpha = k * alpha;
      c.strokeStyle = c.fillStyle = COLOUR.chalk;
      c.strokeRect(x - box / 2, y, box, box);
      c.font = font(13);
      c.textAlign = "center";
      c.textBaseline = "middle";
      c.fillText("A", x, y + box / 2 + 1);
      c.beginPath();
      c.moveTo(fx - 5, fy);
      c.lineTo(fx + 5, fy);
      c.lineTo(fx, fy + 8);
      c.fill();
    },
  };
}

/** The strip along the bottom of the sheet: name and value, and how much of the width each takes. */
const TITLE_BLOCK: [name: string, value: string, share: number][] = [
  ["Spur gear", "24 teeth, module 2", 0.34], ["Material", "C45 steel", 0.22], ["Tolerances", "ISO 2768-mK", 0.26], ["Units", "mm", 0.18],
];

/** The sizes in the order they are written. Each starts at a time and takes 0.28 s. */
export function drawSizes(c: CanvasRenderingContext2D, now: number, camera: Camera, alpha: number, wide: boolean, width: number, height: number) {
  if (now < 5.2 || alpha <= 0) return;
  const size = clamp(height / 470, 0.72, 1);
  /** Room for full labels and the title strip. */
  const roomy = wide && height >= 430;
  const d = draughtsman(c, camera, alpha, size);
  const from = (start: number, length = 0.28) => progress(start, start + length, now);
  const R = TIP_RADIUS;
  const S = SECTION_X;
  const W = HALF_WIDTH;

  let k = from(5.25); // outer diameter
  d.line(k, [[0, R], [-35, R]]);
  d.line(k, [[0, -R], [-35, -R]]);
  k = from(5.5);
  d.line(k, [[-33, R], [-33, -R]]);
  d.arrow(k, [-33, R], 0, -1);
  d.arrow(k, [-33, -R], 0, 1);
  d.size(from(5.75), [-33, 0], [-15 * size, 0], "Ø52", ["0", "−0.12"], false);

  if (wide) {
    k = from(6); // face width
    d.line(k, [[S - W, -27], [S - W, -33]]);
    d.line(k, [[S + W, -27], [S + W, -33]]);
    d.line(k, [[S - W, -31.5], [S + W, -31.5]]);
    d.arrow(k, [S - W, -31.5], -1, 0);
    d.arrow(k, [S + W, -31.5], 1, 0);
    d.size(from(6.2), [S, -31.5], [0, 14 * size], "14", "±0.1");

    k = from(6.45); // bore, datum A
    d.line(k, [[S + W, 8], [S + 16, 8]]);
    d.line(k, [[S + W, -8], [S + 16, -8]]);
    d.line(k, [[S + 14, 8], [S + 14, -8]]);
    d.arrow(k, [S + 14, 8], 0, -1);
    d.arrow(k, [S + 14, -8], 0, 1);
    d.size(from(6.65), [S + 14, 0], [25 * size, 0], "Ø16 H7", ["+0.018", "0"], false);
    k = from(6.9);
    d.line(k, [[S + 10, -8], [S + 10, -12]]);
    d.datum(progress(0.5, 1, k), [S + 10, -8], [S + 10, -12]);
  } else {
    d.line(from(6.2), [[5.66, -5.66], [21, -30], [24, -30]]);
    d.size(from(6.4), [24, -30], [-4, 15 * size], "Ø16 H7", ["+0.018", "0"]);
  }

  k = from(7.1); // keyway
  d.line(k, [[-2.5, KEYWAY_TOP - 0.9], [-17, 31], [-19, 31]]);
  d.arrow(k, [-2.5, KEYWAY_TOP - 0.9], 0.56, 0.83);
  d.size(from(7.3), [-19, 31], [-6, 0], roomy ? "Keyway 5" : "5", "±0.015", true, "right");
  d.line(from(7.4), [[16.2, 19.2], [22, 31], [24, 31]]);
  d.size(from(7.55), [24, 31], [5, 0], roomy ? "24 teeth" : "24T", undefined, true, "left");

  if (wide) {
    k = from(7.7); // runout of the outside, squareness of the face, both to the bore
    d.line(k, [[S, 31], [S, R]]);
    d.arrow(k, [S, R], 0, 1);
    d.controlFrame(from(7.85), [S, 31], [-44 * size, -11 * size], "runout", "0.03");
    k = from(8);
    d.line(k, [[S + 11, -23], [S + W, -23]]);
    d.arrow(k, [S + W, -23], -1, 0);
    d.controlFrame(from(8.15), [S + 11, -23], [0, 0], "square", "0.02");
  }

  k = from(8.3, 0.4);
  if (k > 0) {
    const sheet = sheetBox(width, height, wide);
    c.globalAlpha = k * alpha;
    c.textAlign = "left";
    c.textBaseline = "middle";
    if (roomy) {
      const h = 32 * size;
      const y = height - 18 - h;
      const px = Math.max(9, Math.round(12 * size));
      let x = sheet.left + 12;
      for (const [name, value, share] of TITLE_BLOCK) {
        const w = (sheet.width - 24) * share;
        c.strokeStyle = COLOUR.chalkSoft;
        c.lineWidth = 1.1;
        c.strokeRect(x, y, w, h);
        c.fillStyle = COLOUR.chalkLabel;
        c.font = `500 ${px - 1}px Inter, sans-serif`;
        c.fillText(name, x + 7, y + h * 0.3);
        c.fillStyle = name === "Tolerances" ? COLOUR.tolerance : COLOUR.chalk;
        c.font = `600 ${px}px Inter, sans-serif`;
        c.fillText(value, x + 7, y + h * 0.7);
        x += w;
      }
    } else {
      c.fillStyle = COLOUR.tolerance;
      c.font = "600 12px Inter, sans-serif";
      c.fillText("ISO 2768-mK, mm", sheet.left + 20, height - 30);
    }
  }
  c.globalAlpha = 1;
}

/**
 * Runs the hero animation on three canvases, back to front: the red sheet, the 3D pencil drawing,
 * the hand-drawn lines and sizes. It plays only while on screen, at 24 frames a second (which
 * suits a drawing and halves the work), and lowers its resolution on slow devices.
 */

import { drawSheet, drawSizes, sheetAlpha, sheetBox, sheetReach, sizesAlpha } from "./blueprint";
import { cameraAt, isWide } from "./camera";
import { createRenderer, type Renderer } from "./renderer";
import { BONNET_SHUT, car } from "./scenes/car";
import { engine } from "./scenes/engine";
import { machine } from "./scenes/machine";
import { ourGear } from "./scenes/ourGear";
import { collector, IDS, type Part, type Place } from "./scenes/types";
import { drawSketch, SKETCH_SETTLED } from "./sketch";
import { BLUEPRINT_STILL, ease, FINAL_STILL, LOOP, sceneTime } from "./timeline";

type Canvases = { stage: HTMLElement; sheet: HTMLCanvasElement; scene: HTMLCanvasElement; lines: HTMLCanvasElement };

export type Player = {
  /** False where the browser cannot draw the 3D scenes: the blueprint is shown instead. */
  canPlay: boolean;
  play: (on: boolean) => void;
  dispose: () => void;
};

/** What surrounds the gear, and when it is drawn in and rubbed out (scene time). */
type Surroundings = {
  from: number;
  to: number;
  build: (t: number, place: Place) => void;
  reveal: (t: number) => number;
  shade: (t: number) => number;
};

const SURROUNDINGS: Surroundings[] = [
  {
    from: 7.3,
    to: 13.5,
    build: machine,
    reveal: (t) => ease(7.7, 8.8, t) * (1 - ease(12.45, 13.15, t)),
    shade: (t) => ease(8, 9.3, t) * (1 - ease(12.35, 13, t)),
  },
  { from: 14.2, to: BONNET_SHUT, build: engine, reveal: (t) => ease(14.4, 15.9, t), shade: (t) => ease(14.8, 16.3, t) },
];

/** The car is sketched in from here (scene time). */
const CAR_FROM = 18.5;

const FRAME = 1 / 24;

/** `still`: start as a still picture, because less motion is asked for. */
export function createPlayer({ stage, sheet, scene, lines }: Canvases, still: boolean): Player {
  const sheetContext = sheet.getContext("2d")!;
  const linesContext = lines.getContext("2d")!;
  /** The finished sketch, kept so it is not redrawn while the blueprint is read. */
  const settled = document.createElement("canvas");
  let settledReady = false;
  let sheetDrawnTo = -1;

  const gl = scene.getContext("webgl2", { alpha: true, antialias: false });
  let renderer: Renderer | null = null;
  try {
    renderer = gl && !gl.isContextLost() ? createRenderer(gl) : null;
  } catch (error) {
    console.error(error);
  }

  let now = renderer ? (still ? FINAL_STILL : 0) : BLUEPRINT_STILL;
  let playing = Boolean(renderer) && !still;
  let onScreen = true;
  let width = 1;
  let height = 1;
  let ratio = 1;
  let maxRatio = 1.8;

  function drawFrame() {
    const t = sceneTime(now);
    const wide = isWide(width, height);
    const camera = cameraAt(t, width, height);
    // The end of the loop fades out, unless this is a still picture.
    const fade = playing || now < LOOP - 0.7 ? 1 - ease(LOOP - 0.7, LOOP - 0.15, now) : 1;

    const reach = sheetReach(now);
    const sheetShown = reach > 0 ? sheetAlpha(t) : 0;
    sheet.style.opacity = String(sheetShown);
    if (sheetShown > 0 && sheetDrawnTo !== reach) {
      sheetContext.setTransform(ratio, 0, 0, ratio, 0, 0);
      drawSheet(sheetContext, reach, width, height, wide);
      sheetDrawnTo = reach;
    }

    linesContext.setTransform(ratio, 0, 0, ratio, 0, 0);
    linesContext.clearRect(0, 0, width, height);
    const linesShown = sizesAlpha(t);
    if (linesShown > 0) {
      const box = sheetBox(width, height, wide);
      const sheetX = reach > 0 ? box.left + box.width * reach : -1;
      if (now < SKETCH_SETTLED) drawSketch(linesContext, now, camera, wide, sheetX);
      else {
        if (!settledReady) {
          settled.width = lines.width;
          settled.height = lines.height;
          const c = settled.getContext("2d")!;
          c.setTransform(ratio, 0, 0, ratio, 0, 0);
          drawSketch(c, SKETCH_SETTLED, cameraAt(0, width, height), wide, width);
          settledReady = true;
        }
        linesContext.globalAlpha = linesShown;
        linesContext.drawImage(settled, 0, 0, width, height);
        drawSizes(linesContext, now, camera, linesShown, wide, width, height);
      }
    }

    if (renderer) {
      if (t <= 5.5) {
        renderer.clear();
        if (now > t) renderer.prepare(); // while the blueprint is read, nothing else moves
      } else {
        const parts: Part[] = [];
        if (t < BONNET_SHUT) ourGear(t, parts);
        const around = SURROUNDINGS.find((s) => t > s.from && t < s.to);
        around?.build(t, collector(parts, IDS.around));
        if (t > CAR_FROM) car(t, collector(parts, IDS.car));
        const look = {
          reveal: around?.reveal(t) ?? 0,
          shade: around?.shade(t) ?? 0,
          carReveal: ease(18.5, 20.7, t),
          carShade: ease(18.9, 21.2, t),
          gearReveal: ease(5.55, 6, t),
          gearShade: ease(6, 6.9, t),
          chalk: 1 - ease(6, 6.8, t),
          fade,
          neat: ease(20, 21, t),
          seed: still ? 0 : (Math.floor(now * 7) % 5) * 13.7,
        };
        renderer.draw(parts, camera, look, ratio);
      }
    }
  }

  function resize() {
    width = Math.max(1, stage.clientWidth);
    height = Math.max(1, stage.clientHeight);
    // The site is drawn at --ui-scale, so a page px is that much smaller on screen.
    ratio = Math.min(maxRatio, Math.max(1.5, (window.devicePixelRatio || 1) * (stage.currentCSSZoom || 1))); // drawn finer than the screen, for clean lines
    const [w, h] = [Math.round(width * ratio), Math.round(height * ratio)];
    for (const canvas of [sheet, lines]) {
      canvas.width = w;
      canvas.height = h;
    }
    renderer?.resize(w, h);
    settledReady = false;
    sheetDrawnTo = -1;
    drawFrame();
  }

  let request = 0;
  let last = 0;
  let waited = 0;
  let slowFrames = 0;
  function tick(time: number) {
    const passed = time - last;
    last = time;
    if (playing && onScreen && !document.hidden) {
      waited += Math.min(0.1, passed / 1000);
      if (waited >= FRAME - 0.002) {
        now = (now + waited) % LOOP;
        waited = 0;
        drawFrame();
      }
      slowFrames = passed > 60 && passed < 1000 ? slowFrames + 1 : Math.max(0, slowFrames - 0.5);
      if (slowFrames > 12 && maxRatio > 0.75) {
        maxRatio = maxRatio > 1 ? 1 : 0.75;
        slowFrames = 0;
        resize();
      }
    }
    request = requestAnimationFrame(tick);
  }

  resize(); // before anything can ask for a frame
  const sizes = new ResizeObserver(resize);
  sizes.observe(stage);
  const visible = new IntersectionObserver(([entry]) => (onScreen = entry.isIntersecting));
  visible.observe(stage);
  // The site's own font may arrive after the first sizes are written.
  let live = true;
  document.fonts.load("600 16px Inter").then(() => live && drawFrame(), () => undefined);

  const onLost = (event: Event) => {
    event.preventDefault();
    renderer = null;
    playing = false;
    now = BLUEPRINT_STILL;
    drawFrame();
  };
  scene.addEventListener("webglcontextlost", onLost);
  if (playing) request = requestAnimationFrame(tick);

  return {
    canPlay: Boolean(renderer),
    play(on) {
      if (!renderer) return;
      playing = on;
      cancelAnimationFrame(request);
      if (!on) return;
      last = performance.now();
      request = requestAnimationFrame(tick);
    },
    dispose() {
      live = false;
      cancelAnimationFrame(request);
      sizes.disconnect();
      visible.disconnect();
      scene.removeEventListener("webglcontextlost", onLost);
      renderer?.dispose();
    },
  };
}

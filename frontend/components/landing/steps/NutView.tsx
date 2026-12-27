"use client";

/**
 * The part beside the part model's card, in the hero's pencil style: the bar it is cut from
 * shrinks to the nut, then each feature turns red as its row comes up. Drawn only while on
 * screen; without WebGL 2 there is simply nothing here.
 */

import { useEffect, useRef } from "react";

import type { Camera } from "../hero/camera";
import { chain, cross, dot, move, normalize, scale, turnZ, type Vec3 } from "../hero/math";
import { createRenderer, type Renderer } from "../hero/renderer";
import { collector, IDS, type Part } from "../hero/scenes/types";
import { ease, mix } from "../hero/timeline";
import { featureAt } from "./pages/PartModelPage";

const DISTANCE = 142;

function cameraFor(width: number, height: number): Camera {
  const z = normalize([0.52, 0.36, 0.86]);
  const x = normalize(cross([0, 1, 0], z));
  const y = cross(z, x);
  const eye: Vec3 = [z[0] * DISTANCE, z[1] * DISTANCE, z[2] * DISTANCE];
  const f = 1 / Math.tan((13 * Math.PI) / 180);
  const [near, far] = [10, 2000];
  return {
    view: [x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, eye), -dot(y, eye), -dot(z, eye), 1],
    projection: [(f * height) / width, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) / (near - far), -1, 0, 0, (2 * far * near) / (near - far), 0],
    distance: DISTANCE,
    project: () => [width / 2, height / 2], // the nut is always in the middle
  };
}

export default function NutView({ p, className = "" }: { p: number; className?: string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const renderer = useRef<Renderer | null>(null);
  const started = useRef(false);
  const near = p > -0.6 && p < 1.1;

  // Made the first time it is needed, kept until the page is left.
  useEffect(() => {
    if (!near || started.current || !canvas.current) return;
    started.current = true;
    const gl = canvas.current.getContext("webgl2", { alpha: true, antialias: false });
    try {
      renderer.current = gl && !gl.isContextLost() ? createRenderer(gl) : null;
    } catch (error) {
      console.error(error);
    }
  }, [near]);
  useEffect(
    () => () => {
      renderer.current?.dispose();
      renderer.current = null;
      started.current = false;
    },
    [],
  );

  useEffect(() => {
    const element = canvas.current;
    if (!renderer.current || !element || p < -0.15 || p > 1.1) return;
    const ratio = Math.min(1.6, (window.devicePixelRatio || 1) * (element.currentCSSZoom || 1));
    const [width, height] = [element.clientWidth, element.clientHeight];
    const [w, h] = [Math.round(width * ratio), Math.round(height * ratio)];
    if (!w || !h) return;
    if (element.width !== w || element.height !== h) renderer.current.resize(w, h);

    const parts: Part[] = [];
    const place = collector(parts, IDS.gear);
    const turn = turnZ(p * 1.4);
    const cut = ease(0.11, 0.22, p);
    if (cut < 1) {
      const [radius, length] = [mix(23, 20, cut), mix(16, 10, cut)];
      place("cylinder", chain(turn, move(0, 0, -length / 2), scale(radius, radius, length)));
    } else {
      const red = (i: number) => ease(featureAt(i) - 0.01, featureAt(i) + 0.03, p);
      place("nutFaces", turn, { red: ease(0.7, 0.76, p) });
      place("nutOutside", turn, { red: red(0) });
      place("nutThread", turn, { red: red(1) });
      place("nutChamfer", turn, { red: red(2) });
    }
    renderer.current.draw(
      parts,
      cameraFor(width, height),
      { reveal: 0, shade: 0, carReveal: 0, carShade: 0, gearReveal: 1.4 * ease(0, 0.14, p), gearShade: 1.4 * ease(0.04, 0.16, p), chalk: 1, fade: 1, seed: Math.floor(p * 40) % 5 },
      ratio,
    );
  }, [p, near]);

  return <canvas ref={canvas} aria-hidden className={`pointer-events-none ${className}`} />;
}

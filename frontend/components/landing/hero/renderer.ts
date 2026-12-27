/** Draws a scene's parts as a pencil drawing, with plain WebGL 2 (no library). */

import type { Camera } from "./camera";
import { SHAPES, type Shape } from "./meshes";
import type { Part } from "./scenes/types";
import { DRAWING_FRAGMENT, DRAWING_VERTEX, PARTS_FRAGMENT, PARTS_VERTEX } from "./shaders";

/** How far each thing is drawn in, 0 to 1. The gear is drawn separately from what surrounds it. */
export type Look = {
  reveal: number;
  shade: number;
  /** The car is drawn in towards the gear, the rest away from it. */
  carReveal: number;
  carShade: number;
  gearReveal: number;
  gearShade: number;
  /** 1 while the lines lie on the red sheet and are white. */
  chalk: number;
  fade: number;
  /** 0: loose pencil lines. 1: fine, steady ones. */
  neat?: number;
  /** Changes a few times a second, which makes the lines breathe like drawn frames. */
  seed: number;
};

export type Renderer = {
  resize: (width: number, height: number) => void;
  draw: (parts: Part[], camera: Camera, look: Look, pixelRatio: number) => void;
  clear: () => void;
  /** Builds one shape that has not been needed yet, so that no scene has to wait for its shapes. */
  prepare: () => void;
  dispose: () => void;
};

type Program = { program: WebGLProgram; at: (name: string) => WebGLUniformLocation | null };

export function createRenderer(gl: WebGL2RenderingContext): Renderer {
  const canvas = gl.canvas;

  function compile(vertex: string, fragment: string): Program {
    const program = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]] as const) {
      const shader = gl.createShader(type)!;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS) && !gl.isContextLost())
        throw new Error(`Hero animation shader: ${gl.getShaderInfoLog(shader)}`);
      gl.attachShader(program, shader);
      gl.deleteShader(shader);
    }
    gl.linkProgram(program);
    const known = new Map<string, WebGLUniformLocation | null>();
    const at = (name: string) => {
      if (!known.has(name)) known.set(name, gl.getUniformLocation(program, name));
      return known.get(name)!;
    };
    return { program, at };
  }

  const partsPass = compile(PARTS_VERTEX, PARTS_FRAGMENT);
  const drawingPass = compile(DRAWING_VERTEX, DRAWING_FRAGMENT);

  // A shape is built the first time a scene uses it.
  const meshes = new Map<Shape, { array: WebGLVertexArrayObject; buffer: WebGLBuffer; count: number }>();
  function mesh(shape: Shape) {
    let found = meshes.get(shape);
    if (!found) {
      const data = new Float32Array(SHAPES[shape]());
      const array = gl.createVertexArray();
      const buffer = gl.createBuffer();
      gl.bindVertexArray(array);
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
      for (const i of [0, 1]) {
        gl.enableVertexAttribArray(i);
        gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 24, i * 12);
      }
      found = { array, buffer, count: data.length / 6 };
      meshes.set(shape, found);
    }
    return found;
  }

  const target = gl.createFramebuffer();
  const depth = gl.createRenderbuffer();
  const textures = [gl.createTexture(), gl.createTexture()];
  const noVertices = gl.createVertexArray();

  return {
    resize(width, height) {
      canvas.width = width;
      canvas.height = height;
      gl.bindFramebuffer(gl.FRAMEBUFFER, target);
      textures.forEach((texture, i) => {
        gl.bindTexture(gl.TEXTURE_2D, texture);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, width, height, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
        gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0 + i, gl.TEXTURE_2D, texture, 0);
      });
      gl.bindRenderbuffer(gl.RENDERBUFFER, depth);
      gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, width, height);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, depth);
      gl.drawBuffers([gl.COLOR_ATTACHMENT0, gl.COLOR_ATTACHMENT1]);
    },

    draw(parts, camera, look, pixelRatio) {
      const [centreX, centreY] = camera.project([0, 0, 0]);
      // Far shots are measured in bigger steps, so depth keeps its precision and lines their sense of "near".
      const unit = Math.max(1, camera.distance / 548);
      const shared = (pass: Program) => {
        gl.uniform2f(pass.at("res"), canvas.width, canvas.height);
        gl.uniform2f(pass.at("centre"), centreX * pixelRatio, canvas.height - centreY * pixelRatio);
        gl.uniform1f(pass.at("px"), pixelRatio);
        gl.uniform1f(pass.at("reveal"), look.reveal);
        gl.uniform1f(pass.at("carReveal"), look.carReveal);
        gl.uniform1f(pass.at("unit"), unit);
      };

      gl.bindFramebuffer(gl.FRAMEBUFFER, target);
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.disable(gl.BLEND);
      gl.enable(gl.DEPTH_TEST);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.useProgram(partsPass.program);
      shared(partsPass);
      gl.uniformMatrix4fv(partsPass.at("V"), false, camera.view);
      gl.uniformMatrix4fv(partsPass.at("Q"), false, camera.projection);
      for (const part of parts) {
        const { array, count } = mesh(part.shape);
        gl.bindVertexArray(array);
        gl.uniformMatrix4fv(partsPass.at("M"), false, part.matrix);
        gl.uniform1f(partsPass.at("id"), part.id);
        gl.uniform1f(partsPass.at("red"), part.red ?? 0);
        gl.uniform1f(partsPass.at("dark"), part.dark ?? 0);
        gl.uniform1f(partsPass.at("gloss"), part.gloss ?? 0);
        gl.drawArrays(gl.TRIANGLES, 0, count);
      }

      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.disable(gl.DEPTH_TEST);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.useProgram(drawingPass.program);
      shared(drawingPass);
      textures.forEach((texture, i) => {
        gl.activeTexture(gl.TEXTURE0 + i);
        gl.bindTexture(gl.TEXTURE_2D, texture);
      });
      gl.activeTexture(gl.TEXTURE0);
      gl.uniform1i(drawingPass.at("A"), 0);
      gl.uniform1i(drawingPass.at("B"), 1);
      gl.uniform1f(drawingPass.at("distanceTo"), camera.distance / unit);
      for (const name of ["shade", "carShade", "gearReveal", "gearShade", "chalk", "fade", "seed"] as const)
        gl.uniform1f(drawingPass.at(name), look[name]);
      gl.uniform1f(drawingPass.at("neat"), look.neat ?? 0);
      gl.bindVertexArray(noVertices);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },

    prepare() {
      const next = (Object.keys(SHAPES) as Shape[]).find((shape) => !meshes.has(shape));
      if (next) mesh(next);
    },

    clear() {
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
    },

    dispose() {
      meshes.forEach(({ array, buffer }) => {
        gl.deleteVertexArray(array);
        gl.deleteBuffer(buffer);
      });
      gl.deleteVertexArray(noVertices);
      textures.forEach((texture) => gl.deleteTexture(texture));
      gl.deleteRenderbuffer(depth);
      gl.deleteFramebuffer(target);
      gl.deleteProgram(partsPass.program);
      gl.deleteProgram(drawingPass.program);
    },
  };
}

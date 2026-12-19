import React, { useEffect, useRef } from "react";
import fragment from "./plasma.frag?raw";

const vertex = `
attribute vec2 corner;
void main() { gl_Position = vec4(corner, 0.0, 1.0); }
`;

function pipeline(gl) {
  const program = gl.createProgram();
  if (!program) return null;
  for (const [type, code] of [
    [gl.VERTEX_SHADER, vertex],
    [gl.FRAGMENT_SHADER, fragment],
  ]) {
    const shader = gl.createShader(type);
    if (shader) {
      gl.shaderSource(shader, code);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
      gl.deleteShader(shader);
    }
  }
  gl.linkProgram(program);
  const buffer = gl.createBuffer();
  if (!gl.getProgramParameter(program, gl.LINK_STATUS) || !buffer) {
    gl.deleteProgram(program);
    gl.deleteBuffer(buffer);
    return null;
  }
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 3,-1, -1,3]), gl.STATIC_DRAW);
  const corner = gl.getAttribLocation(program, "corner");
  gl.enableVertexAttribArray(corner);
  gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
  const location = (name) => gl.getUniformLocation(program, name);
  gl.uniform3fv(location("u_colors[0]"), new Float32Array([
    0.086, 0.043, 0.043, 0.761, 0.251, 0.165,
    0.957, 0.616, 0.216, 1.000, 0.910, 0.761,
    0,0,0, 0,0,0, 0,0,0, 0,0,0,
  ]));
  gl.uniform4f(location("u_shape"), 1.50, 0.48, 0.50, 0.00);
  gl.uniform4f(location("u_surface"), 2.40, 0.92, -0.50, 1.00);
  gl.uniform4f(location("u_finish"), 3.04, 0.61, 0.016, 0.35);
  gl.uniform4f(location("u_transform"), 7.0, 0.00, 0.16, 0.0);
  gl.uniform4f(location("u_space"), 0, 0, 0.5, 0.5);
  gl.uniform4f(location("u_cursor"), 0, 4.0, 0.65, 0.30);
  const scene = location("u_scene");
  return {
    render(seconds) {
      const { drawingBufferWidth: w, drawingBufferHeight: h } = gl;
      gl.viewport(0, 0, w, h);
      gl.uniform4f(scene, w, h, seconds * 0.86, 4.0);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
    dispose() {
      gl.deleteBuffer(buffer);
      gl.useProgram(null);
      gl.deleteProgram(program);
    },
  };
}

export default function Plasma() {
  const ref = useRef(null);
  useEffect(() => {
    const canvas = ref.current;
    const gl = canvas.getContext("webgl", {
      antialias: false, alpha: false, depth: false, stencil: false,
    });
    if (!gl) return;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let gpu = pipeline(gl);
    let frame = 0, seconds = 0, previous = null;
    function paint(now) {
      if (document.hidden || !gpu) return;
      if (previous !== null) seconds += (now - previous) / 1000;
      previous = now;
      gpu.render(seconds);
      canvas.hidden = false;
      if (!motion.matches) frame = requestAnimationFrame(paint);
    }
    function sync() {
      cancelAnimationFrame(frame);
      previous = null;
      if (!gpu || document.hidden) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const width = Math.max(1, Math.round(canvas.parentElement.clientWidth * dpr));
      const height = Math.max(1, Math.round(canvas.parentElement.clientHeight * dpr));
      if (canvas.width !== width) canvas.width = width;
      if (canvas.height !== height) canvas.height = height;
      frame = requestAnimationFrame(paint);
    }
    function onLoss(event) {
      event.preventDefault();
      cancelAnimationFrame(frame);
      canvas.hidden = true;
      gpu = null;
    }
    function onRestore() {
      gpu = pipeline(gl);
      sync();
    }
    const observer = new ResizeObserver(sync);
    observer.observe(canvas.parentElement);
    document.addEventListener("visibilitychange", sync);
    window.addEventListener("resize", sync);
    motion.addEventListener("change", sync);
    canvas.addEventListener("webglcontextlost", onLoss);
    canvas.addEventListener("webglcontextrestored", onRestore);
    sync();
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      document.removeEventListener("visibilitychange", sync);
      window.removeEventListener("resize", sync);
      motion.removeEventListener("change", sync);
      canvas.removeEventListener("webglcontextlost", onLoss);
      canvas.removeEventListener("webglcontextrestored", onRestore);
      gpu?.dispose();
    };
  }, []);
  return <div className="plasma" aria-hidden="true"><canvas ref={ref} hidden /></div>;
}

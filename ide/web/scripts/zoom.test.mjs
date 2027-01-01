// The research scatter's zoom (ui/hooks/useZoom.ts) where a wheel or a drag could leave it somewhere a reader cannot use.
import assert from "node:assert/strict";
import { test } from "node:test";
import { hooks } from "./harness.mjs";
import { namespace } from "./load.mjs";

async function zoom(base) {
  const h = hooks({ effects: "deps" }), plot = { left: 0, top: 0, w: 100, h: 100 };
  let wheel;
  const el = { current: { addEventListener: (_, f) => { wheel = f; }, removeEventListener() {}, getBoundingClientRect: () => ({ left: 0, top: 0 }) } };
  const { useZoom } = await namespace("ui/hooks/useZoom.ts", { stubs: { react: h.react } });
  const draw = () => h.settle(() => useZoom(el, base, plot));
  draw();
  return { draw, wheel: () => { wheel({ clientX: 50, clientY: 50, deltaY: -500, preventDefault() {} }); return draw(); } };
}

test("where every run has the same drawdown the wheel zooms the returns alone (#6966)", async () => {
  const base = { x: [0, 0], y: [0, 1] }, c = await zoom(base), z = c.wheel();
  assert.deepEqual([...z.x], [0, 0]);
  assert.ok(z.y[0] > 0 && z.y[1] < 1);
  base.x = [0, 0.2];  // a run with a drawdown arrives while zoomed
  assert.deepEqual([...c.wheel().x], [0, 0.2]);
});

test("a drag the browser cancels is over: the pointer moving on pans nothing (#6966)", async () => {
  const c = await zoom({ x: [0, 1], y: [0, 1] }), z = c.wheel();
  const at = (x) => ({ clientX: x, clientY: 50, pointerId: 1, target: { closest: () => null }, currentTarget: { setPointerCapture() {} } });
  z.handlers.onPointerDown(at(50));
  z.handlers.onPointerCancel?.();
  z.handlers.onPointerMove(at(80));
  assert.deepEqual(c.draw().x, z.x);
});

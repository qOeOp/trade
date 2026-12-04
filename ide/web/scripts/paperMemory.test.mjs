// Whether another paper run fits the memory the listing reports (model/paperMemory.ts).
import assert from "node:assert/strict";
import { test } from "node:test";
import { namespace } from "./load.mjs";

const { full } = await namespace("model/paperMemory.ts", { sources: [], packages: [] });

test("a run fits while the free memory holds the smallest one", () => {
  assert.equal(full(undefined), null);
  assert.equal(full({ budget: 3072, reserved: 2048, host_available: null, headroom: 2048, free: 1024, smallest: 896 }), null);
});

test("a full budget and a host short of its headroom say which one stops the next run", () => {
  assert.equal(full({ budget: 3072, reserved: 2560, host_available: null, headroom: 2048, free: 512, smallest: 896 }),
    "Running paper runs reserve 2.5 GiB of the 3.0 GiB paper memory, too little for another; stop one on the Runs page first");
  assert.equal(full({ budget: 3072, reserved: 1024, host_available: 2500, headroom: 2048, free: 452, smallest: 896 }),
    "The host has 2.4 GiB available and keeps 2.0 GiB free, too little for another paper run; stop one on the Runs page first");
});

test("stopping a run is offered only when, with every run stopped, the smallest one would fit", () => {
  const idle = full({ budget: 3072, reserved: 0, host_available: 1229, headroom: 2048, free: 0, smallest: 896 });
  assert.match(idle, /^The host has 1\.2 GiB available.*; stopping runs cannot free that much: free memory on the host$/);
  const short = full({ budget: 3072, reserved: 640, host_available: 1024, headroom: 2048, free: 0, smallest: 896 });
  assert.match(short, /; stopping runs cannot free that much: free memory on the host$/, "1.0 GiB + 0.6 GiB is still under the headroom");
  const small = full({ budget: 512, reserved: 0, host_available: null, headroom: 2048, free: 512, smallest: 640 });
  assert.match(small, /; stopping runs cannot free that much: raise the paper budget \(TRADE_PAPER_MEMORY\)$/);
});

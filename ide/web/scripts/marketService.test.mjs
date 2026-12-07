// Whether the page's server has a Market (overview) service, as state/market.ts reads it from the server's answers.
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const atom = (value) => { const ls = new Set(); return { get: () => value, set: (n) => { value = n; ls.forEach((l) => l()); }, subscribe: (l) => (ls.add(l), () => ls.delete(l)) }; };

/** state/market.ts with the page's requests answered by `answer(path)` (a Response, or a throw for no answer). */
async function market(answer, execution = false) {
  const poller = { next: null };
  const graph = loader({ sources: ["state/market", "lib/presence"], packages: [], stubs: {
    "lib/shared": { shared: (_, next) => next }, "lib/transport": { pageFetch: async (path) => answer(path) },
    "lib/polled": { polled: (read) => { poller.next = read; const first = read(); return { read: () => first, stop() {} }; } },
    "state/atom": { atom, useAtom: (a) => a.get() }, "state/shell": { shell: atom({ page: "runs" }) },
    "lib/plane": { executionPlane: () => execution },
  } });
  const m = await graph.namespace("state/market.ts");
  return { m, service: () => m.useOverviewService(), poll: () => poller.next() };
}
const noAnswer = () => { throw new TypeError("Failed to fetch"); };

test("a page whose own server does not answer does not call a Market service offline: it may have none (#4441)", async () => {
  const { m, service } = await market(noAnswer);
  await m.detectOverview();
  assert.equal(service(), "checking");
});

test("a server that answers 404 has no Market service", async () => {
  const { m, service } = await market(() => new Response("", { status: 404 }));
  await m.detectOverview();
  assert.equal(service(), "absent");
});

test("a server that answers its Market service is down has one, and the page calls it offline", async () => {
  const { m, service } = await market(() => new Response("", { status: 503 }));
  await m.detectOverview();
  assert.equal(service(), "offline");
});

test("a Market service seen before is offline once the page's own server stops answering", async () => {
  let up = true;
  const { m, service, poll } = await market(() => (up ? new Response("{}", { status: 200 }) : noAnswer()));
  await m.detectOverview();
  assert.equal(service(), "present");
  up = false;
  await poll();
  assert.equal(service(), "offline");
});

test("the phone opening while the first health read is out reads the snapshot at once, not a poll later (#4850)", async () => {
  let release, asked = [];
  const out = new Promise((r) => { release = r; });
  const { m } = await market(async (path) => {
    asked.push(path);
    if (path === "/api/overview/health") await out;
    return new Response(path === "/api/overview/snapshot" ? JSON.stringify({ coins: [], global: {}, sources: {} }) : "{}", { status: 200 });
  });
  const detecting = m.detectOverview();
  await Promise.resolve();
  m.marketTabShown.set(true);
  release();
  await detecting;
  assert.ok(asked.includes("/api/overview/snapshot"), asked.join(", "));
});

test("#4913: an execution-plane Web has no Market service and is not asked", async () => {
  const asked = [];
  const { m, service } = await market((path) => { asked.push(path); return new Response("", { status: 404 }); }, true);
  await m.detectOverview();
  assert.equal(service(), "absent");
  assert.deepEqual(asked, []);
});

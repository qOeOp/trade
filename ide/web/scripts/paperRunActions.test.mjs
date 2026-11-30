// Stop, resume and delete of a Paper run: each asks the server for its action, holds the run busy meanwhile, then
// says so and reads the listing again, or shows the refusal; resume and delete ignore a second click while one runs.
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader, namespace as real } from "./load.mjs";

globalThis.window ??= { setTimeout: () => 0 };

async function load(refused = null) {
  const asked = [];
  const { namespace } = loader({ stubs: { "state/phone": { phoneNow: () => false }, "state/stage": { chooseRun() {}, pickWanted() {} },
    "state/shell": { showRunsPage() {} }, "state/session": { sessionRequired: { set() {} } }, "lib/paperApi": { ...await real("lib/paperApi.ts"),
    async paperApi(path, init) {
      const busy = [paper.stopping, paper.resuming, paper.deleting].map((a) => [...a.get()]);
      asked.push([path, init?.method ?? "GET", busy]);
      if (path === refused) throw new Error("no");
      return { runs: [] };
    },
  } } });
  const paper = await namespace("state/paper.ts");
  return { paper, asked };
}
const run = { paper_id: 7, candidate: "rsi@3" };

test("each action asks for its own path with the run held busy, then says so and reads the listing", async () => {
  for (const [action, busy, said] of [["stop", 0, /^Paper stopping · rsi@3/], ["resume", 1, /^Resume requested · run 7/],
    ["delete", 2, /^Paper run deleted · rsi@3 · run 7/]]) {
    const { paper, asked } = await paper_(action);
    assert.deepEqual(asked.map(([path, method]) => [path, method]), [[`/runs/7/${action}`, "POST"], ["/runs", "GET"]]);
    assert.deepEqual(asked[0][2][busy], [7]);
    assert.match(paper.notice.get().text, said);
    assert.deepEqual([paper.stopping, paper.resuming, paper.deleting].map((a) => a.get().size), [0, 0, 0]);
    assert.equal(paper.refusal.get(), null);
  }
});

test("a refused action shows its own refusal, reads no listing and frees the run", async () => {
  for (const [action, title] of [["stop", "Paper run not stopped · rsi@3"], ["resume", "Paper run not resumed · run 7"],
    ["delete", "Paper run not deleted · rsi@3"]]) {
    const { paper, asked } = await paper_(action, `/runs/7/${action}`);
    assert.equal(asked.length, 1);
    assert.equal(paper.refusal.get().title, title);
    assert.deepEqual([paper.stopping, paper.resuming, paper.deleting].map((a) => a.get().size), [0, 0, 0]);
  }
});

test("a second resume or delete while one runs asks nothing", async () => {
  for (const [action, busy] of [["resume", "resuming"], ["delete", "deleting"]]) {
    const { paper, asked } = await load();
    paper[busy].set(new Set([7]));
    await paper[`${action}Paper`](run);
    assert.equal(asked.length, 0);
  }
});

async function paper_(action, refused) {
  const loaded = await load(refused);
  await loaded.paper[`${action}Paper`](run);
  return loaded;
}

import assert from "node:assert/strict";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { dataDir } from "./fixtures.test-support.ts";
import { ThreadStore } from "./threads.ts";

test("a thread file that cannot be read or parsed leaves the others listed", () => {
  const dir = dataDir();
  const store = new ThreadStore(dir);
  const kept = store.create();
  writeFileSync(join(dir, "threads", "00000000-0000-0000-0000-000000000000.json"), "{\"id\": ");
  writeFileSync(join(dir, "threads", "22222222-2222-2222-2222-222222222222.json"), "{}");
  mkdirSync(join(dir, "threads", "11111111-1111-1111-1111-111111111111.json"));
  assert.deepEqual(new ThreadStore(dir).list().map((t) => t.id), [kept.id]);
  assert.throws(() => store.get("00000000-0000-0000-0000-000000000000"), SyntaxError);
});

test("listing threads reads no thread file", (t) => {
  const store = new ThreadStore(dataDir());
  const thread = store.create();
  store.append(thread.id, { id: "m1", parent_id: null, format: "aui/v0", content: { text: "x".repeat(100_000) } });
  store.patch(thread.id, { title: "Drawdown" });
  const parse = t.mock.method(JSON, "parse");
  assert.deepEqual(store.list().map((m) => [m.title, "messages" in m]), [["Drawdown", false]]);
  assert.equal(parse.mock.callCount(), 0);
  store.remove(thread.id);
  assert.deepEqual(store.list(), []);
});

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
  assert.deepEqual(store.list().map((t) => t.id), [kept.id]);
  assert.throws(() => store.get("00000000-0000-0000-0000-000000000000"), SyntaxError);
});

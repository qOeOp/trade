// The status bar's line for a ledger kept on this computer (docs/plans/product-distribution-20261208.zh.md §4.5): it
// says the research exists only here and offers a second location; an unplugged second location shows when it last
// synced; a second location in step, or a published ledger, shows nothing.
import assert from "node:assert/strict";
import { test } from "node:test";
import { text, walk } from "./harness.mjs";
import { namespace } from "./load.mjs";

const backups = (second) => ({ first: { path: "/d/research/backup", synced_at: "2026-12-20T01:00:00+00:00" }, second, media: "/Volumes" });

async function line(ledger) {
  const opened = [];
  const { BackupStatus } = await namespace("widgets/ledger/BackupStatus.tsx", { stubs: {
    "state/ledgerPages": { useRunningLedger: () => ledger, openLedgerPage: (page) => opened.push(page) },
    "state/timeZone": { useTimeZone: () => "UTC" }, "icons/Icon": { Icon: () => null },
    "ui/primitives": { Pressable: function Pressable() { return null; } }, "ui/Tip": { Tip: function Tip() { return null; } } } });
  return { tree: BackupStatus(), opened };
}
const tipText = (tree) => text(walk(tree).find((node) => node.type?.name === "Tip")?.props.children);

test("a ledger kept here only says so and offers a second location", async () => {
  const { tree, opened } = await line({ local: true, backups: backups(null) });
  assert.equal(tipText(tree), "Your research exists only on this computer");
  walk(tree).find((node) => node.type?.name === "Pressable").props.onClick();
  assert.deepEqual(opened, ["backup"]);
});

test("an unplugged second location shows when it last synced and offers nothing", async () => {
  const { tree } = await line({ local: true, backups: backups({ path: "/Volumes/Disk/t", available: false, synced_at: "2026-12-19T08:30:00+00:00" }) });
  assert.match(tipText(tree), /last synced 2026-12-19 08:30/);
  assert.equal(walk(tree).filter((node) => node.type?.name === "Pressable").length, 0);
});

test("a second location in step, or a published ledger, shows nothing", async () => {
  assert.equal((await line({ local: true, backups: backups({ path: "/Volumes/Disk/t", available: true, synced_at: null }) })).tree, null);
  assert.equal((await line({ local: false, backups: null })).tree, null);
  assert.equal((await line(null)).tree, null);
});

// The status bar's line for a ledger kept on this computer (docs/plans/product-distribution-20261208.zh.md §4.5): it
// says the research exists only here and offers a second location; an unplugged, failing or never-synced second
// location says so; a second location synced, or a published ledger, shows nothing.
import assert from "node:assert/strict";
import { test } from "node:test";
import { drawn, hooks, text, walk } from "./harness.mjs";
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
  const { tree } = await line({ local: true, backups: backups({ path: "/Volumes/Disk/t", available: false, synced_at: "2026-12-19T08:30:00+00:00", error: null }) });
  assert.match(tipText(tree), /last synced 2026-12-19 08:30/);
  assert.equal(walk(tree).filter((node) => node.type?.name === "Pressable").length, 0);
});

test("a second location that fails or never synced says so", async () => {
  const failing = await line({ local: true, backups: backups({ path: "/Volumes/Disk/t", available: true, synced_at: null, error: "EXPORT_PATH_INVALID: cannot write" }) });
  assert.equal(tipText(failing.tree), "Second backup failing · last synced never");
  const pending = await line({ local: true, backups: backups({ path: "/Volumes/Disk/t", available: true, synced_at: null, error: null }) });
  assert.equal(tipText(pending.tree), "Second backup not synced yet");
});

test("a second location synced, or a published ledger, shows nothing", async () => {
  assert.equal((await line({ local: true, backups: backups({ path: "/Volumes/Disk/t", available: true, synced_at: "2026-12-20T01:00:00+00:00", error: null }) })).tree, null);
  assert.equal((await line({ local: false, backups: null })).tree, null);
  assert.equal((await line(null)).tree, null);
});

test("naming a second location reads nothing by itself, stays open on a refusal and closes once it is taken", async () => {
  const { react, settle } = hooks({ effects: "deps" }), sent = [], done = [], taken = { local: true, backups: backups({ path: "/Volumes/Disk/t" }) };
  const answers = [{ code: "BACKUP_PATH_INVALID", message: "no such directory" }, taken];
  const { AddBackup } = await namespace("widgets/ledger/AddBackup.tsx", { stubs: { react,
    "lib/setupApi": { addBackup: async (path) => { sent.push(path); return answers.shift(); } },  // no readLedger: importing it would fail
    "state/ledgerPages": { useRunningLedger: () => ({ backups: backups(null) }), showLedger: (l) => { done.push(l); } },
    "ui/Field": { FormButton: () => null, TextField: function TextField() { return null; } }, "ui/primitives": { PANEL: "", SCRIM: "" },
    "widgets/FirstRun": { Failure: function Failure() { return null; } }, "radix-ui": { Dialog: {} } } });
  const draw = () => drawn(settle(AddBackup, { close: () => { done.push("closed"); } })), of = (name) => walk(draw()).find((node) => (node.type?.name ?? node.type) === name);
  const send = async () => { of("form").props.onSubmit({ preventDefault() {} }); await new Promise(setImmediate); };
  assert.equal(of("TextField").props.value, "/Volumes/");
  of("TextField").props.onValue("/Volumes/Disk/t");
  await send();
  assert.deepEqual([of("Failure").props.refusal.code, done], ["BACKUP_PATH_INVALID", []]);
  await send();
  assert.deepEqual([sent, done], [["/Volumes/Disk/t", "/Volumes/Disk/t"], [taken, "closed"]]);
});

// PopoverWidget serves a toolbar widget (a panel below it that its children can close) and a status bar item (its
// detail above it, read again each time it opens).
import assert from "node:assert/strict";
import { test } from "node:test";
import * as React from "react";
import { loader } from "./load.mjs";

let open = false;
const react = { ...React, useState: () => [open, (v) => { open = v; }] };
const part = (type) => (props) => ({ type, props });
const Popover = { Root: part("Root"), Trigger: part("Trigger"), Portal: part("Portal"), Content: part("Content") };
const { PopoverWidget } = await loader({ stubs: { react, "radix-ui": { DropdownMenu: {}, Popover }, "icons/Icon": { Icon: () => null } } })
  .namespace("ui/Dropdown.tsx");
const content = (root) => root.props.children[1].props.children;

test("a toolbar widget opens its panel below, and its children can close it", () => {
  open = true;
  const panel = content(PopoverWidget({ label: "Runs", trigger: "T", children: (close) => ({ close }) }));
  assert.equal(panel.props.side, undefined);
  assert.equal(panel.props.align, "start");
  panel.props.children.close();
  assert.equal(open, false);
});

test("a status item opens its detail above, reading it each time it opens", () => {
  open = false;
  let reads = 0;
  const root = PopoverWidget({ status: true, label: "Sync", trigger: "T", onOpen: () => reads++, children: "detail" });
  root.props.onOpenChange(true);
  root.props.onOpenChange(false);
  assert.equal(reads, 1);
  const detail = content(root);
  assert.deepEqual([detail.props.side, detail.props.align, detail.props.children], ["top", "end", "detail"]);
  assert.match(detail.props.className, /\[&_tbody_tr:last-child_td\]:border-b-0/);
});

import assert from "node:assert/strict";
import { test } from "node:test";
import { Children, createElement, isValidElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader } from "./load.mjs";

const { DataTable, columns } = await loader({ stubs: {
  "icons/Icon": { Icon: () => null },
  "state/linking": { hoverProps: () => ({}) },
} }).namespace("ui/DataTable.tsx");

const col = columns();
const cols = [col.accessor("name", { header: "Name" }), col.accessor("venue", { header: "Venue", enableSorting: false })];
const data = [{ id: "a", name: "alpha", venue: "x" }, { id: "b", name: "beta", venue: "y" }];

// Renders the table through a wrapper that keeps the element tree DataTable returns, so its handlers can be called.
function render(props) {
  let tree;
  const Probe = () => (tree = DataTable(props));
  const html = renderToStaticMarkup(createElement(Probe));
  return { html, tree };
}
const find = (node, match, out = []) => {
  if (!isValidElement(node)) return out;
  if (match(node)) out.push(node);
  Children.forEach(node.props.children, (child) => find(child, match, out));
  return out;
};

test("a sortable header is a button and says its order; a header that does not sort is neither", () => {
  const { html } = render({ data, columns: cols, rowId: (r) => r.id, initialSort: [{ id: "name", desc: false }] });
  const [name, venue] = html.match(/<th[^>]*>[\s\S]*?<\/th>/g);
  assert.match(name, /aria-sort="ascending"/);
  assert.match(name, /<button type="button"/);
  assert.doesNotMatch(venue, /aria-sort|<button/);
});

test("a clickable row takes focus and opens on Enter or Space, but not on a key pressed inside it", () => {
  const opened = [];
  const { html, tree } = render({ data, columns: cols, rowId: (r) => r.id, onRow: (r) => opened.push(r.id) });
  assert.equal(html.match(/<tr tabindex="0"/g)?.length, 2);
  const [row] = find(tree, (el) => el.type === "tr" && el.props.onKeyDown);
  const key = (k, inside = false) => {
    const self = {};
    row.props.onKeyDown({ key: k, currentTarget: self, target: inside ? {} : self, preventDefault() {} });
  };
  key("Enter"); key(" "); key("a"); key("Enter", true);
  assert.deepEqual(opened, ["a", "a"]);
});

test("a table without onRow leaves its rows out of the tab order", () => {
  const { html } = render({ data, columns: cols, rowId: (r) => r.id });
  assert.doesNotMatch(html, /<tr tabindex/);
});

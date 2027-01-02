// A run's contracts (ui/Contracts.tsx, model/contracts.ts): named up to three, else one line that opens them, and
// what choosing in the panel makes of the list that is sent.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { hooks, text, walk } from "./harness.mjs";
import { namespace } from "./load.mjs";

const model = await namespace("model/contracts.ts");
const POOL = ["BTCUSDT", "ETHUSDT", "SOLVUSDT", "1000PEPEUSDT", "XRPUSDT"];

test("leaving out, putting back and adding keep the offered order, so a list put back is the one offered", () => {
  const less = model.changed(POOL, POOL, ["ETHUSDT"], false);
  assert.deepEqual(less, ["BTCUSDT", "SOLVUSDT", "1000PEPEUSDT", "XRPUSDT"]);
  assert.deepEqual(model.changed(POOL, less, ["ETHUSDT"], true), POOL);
  assert.deepEqual(model.changed(POOL, less, ["ADAUSDT", "ETHUSDT"], true), [...POOL, "ADAUSDT"]);
  assert.deepEqual(model.members(POOL, ["ADAUSDT", "BTCUSDT"]), [...POOL, "ADAUSDT"], "one left out stays in view");
});

test("the box finds a contract, and adds what it names once it finds none or names several", () => {
  const search = (query, chosen = POOL) => { const { shown, add, bad } = model.searched(query, POOL, chosen); return [shown.length, [...add], [...bad]]; };
  assert.deepEqual(search(""), [5, [], []]);
  assert.deepEqual(search("sol"), [1, [], []], "SOLVUSDT is found, and not taken for it");
  assert.deepEqual(search("xrp", POOL.slice(0, 4)), [1, ["XRPUSDT"], []], "one left out is put back by its name");
  assert.deepEqual(search("pepeusdt"), [1, ["PEPEUSDT"], []], "named whole, it can be added beside 1000PEPEUSDT");
  assert.deepEqual(search("solusdt"), [0, ["SOLUSDT"], []]);
  assert.deepEqual(search("ada"), [0, ["ADAUSDT"], []], "a bare coin is its USDT contract");
  assert.deepEqual(search("BTCUSDC"), [0, [], ["BTCUSDC"]], "nothing here trades a contract quoted in USDC");
  assert.deepEqual(search("btcusdt, ADAUSDT eth", ["BTCUSDT"]), [2, ["ADAUSDT", "ETHUSDT"], []], "a pasted list adds those not chosen");
  assert.deepEqual(search("BTC-USDT"), [0, [], ["BTC-USDT"]]);
});

test("coins are named without USDT only where every contract is quoted in it", () => {
  assert.equal(model.shortName(POOL)("1000PEPEUSDT"), "1000PEPE");
  assert.equal(model.shortName([...POOL, "BTCUSDC"])("BTCUSDT"), "BTCUSDT");
});

const none = () => null;
async function component(phone = false) {
  const { react, render, mount } = hooks(), part = ({ children }) => children ?? null;
  const exports = await namespace("ui/Contracts.tsx", { stubs: { react: { ...react, useId: () => "about" }, "state/phone": { usePhone: () => phone }, "icons/Icon": { Icon: none }, "ui/Sheet": { Sheet: none },
    "radix-ui": { Popover: { Root: part, Trigger: part, Portal: part, Content: part } } } });
  return { Contracts: exports.Contracts, render, mount };
}

test("up to three contracts are named as they were; more are one line with where they come from", async () => {
  const { Contracts, render } = await component();
  assert.equal(renderToStaticMarkup(render(Contracts, { symbols: POOL.slice(0, 3) })), "<span>BTCUSDT, ETHUSDT, SOLVUSDT</span>");
  const line = walk(render(Contracts, { symbols: POOL, from: "this month's pool" })).find((el) => el.props["aria-label"]?.startsWith("Contracts: "));
  assert.equal(line.props["aria-label"], "Contracts: 5 contracts · this month's pool");
  assert.equal(text(line).trim(), "5 contracts · this month's pool");
});

test("the panel's boxes, Enter, Clear and lists send the changed list", async () => {
  const sent = [], picked = [], { Contracts, render, mount } = await component(), outer = walk(render(Contracts, { symbols: POOL.slice(1), edit: {
    offered: POOL, onChange: (list) => sent.push(list), lists: [{ label: "This month's pool", active: false, onPick: () => picked.push(1) }] } }));
  const at = outer.find((el) => el.type?.name === "Panel"), draw = () => walk(render(at.type, at.props));
  mount();  // the panel's own state
  const box = (symbol) => draw().find((el) => el.type?.name === "Checkbox" && el.props["aria-label"] === symbol).props;
  assert.equal(box("BTCUSDT").checked, false, "the one left out is there, unticked");
  box("BTCUSDT").onChange({ target: { checked: true } });
  box("XRPUSDT").onChange({ target: { checked: false } });
  assert.deepEqual(sent.splice(0), [POOL, ["ETHUSDT", "SOLVUSDT", "1000PEPEUSDT"]]);
  const button = (label) => draw().find((el) => el.type?.name === "TextButton" && text(el) === label).props.onClick();
  button("Clear"); button("This month's pool");
  assert.deepEqual([sent.splice(0), picked], [[[]], [1]]);
  const find = () => draw().find((el) => el.type === "input").props;
  find().onChange({ target: { value: "ada" } });
  assert.equal(sent.length, 0, "typing sends nothing");
  const held = [0, 600].map((scrollTop) => { let stopped = false; draw().find((el) => el.props?.role === "group").props.onTouchStart({ currentTarget: { scrollTop }, stopPropagation: () => { stopped = true; } }); return stopped; });
  assert.deepEqual(held, [false, true], "a list scrolled down keeps the drag from closing the sheet");
  let bubbled = 1;
  const enter = (more = {}) => draw()[0].props.onKeyDown({ key: "Enter", target: { type: "text" }, nativeEvent: { isComposing: false }, preventDefault() {}, stopPropagation: () => { bubbled = 0; }, ...more });
  enter({ nativeEvent: { isComposing: true } });
  assert.deepEqual([sent.length, bubbled], [0, 1], "the Enter that ends a composition adds nothing");
  enter({ metaKey: true, target: { type: "button" } });
  assert.deepEqual([sent.splice(0), find().value, bubbled], [[[...POOL.slice(1), "ADAUSDT"]], "", 0], "⌘Enter adds what is typed and starts nothing");
  bubbled = 1; enter({ metaKey: true });
  assert.equal(bubbled, 1, "with nothing typed it is the dialog's");
  find().onChange({ target: { value: "BTC-X SOLUSDT" } }); enter();
  assert.deepEqual([sent.splice(0), find().value], [[[...POOL.slice(1), "SOLUSDT"]], "BTC-XUSDT"], "what is no symbol stays in the box");
  assert.match(text(draw()[0]), /Not a USDT contract: BTC-XUSDT/);
});

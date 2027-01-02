// #6605, the IDE's items: the repository a first start takes, a sector tile's foot, and the notices' own row.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { find, hooks, walk } from "./harness.mjs";
import { loader } from "./load.mjs";

const none = () => null, flat = (html) => html.split(/<[^>]+>/).join("");

test("a first start takes the repositories the service takes (ledger/first_run.py origin_of)", async () => {
  const { namespace } = loader({ stubs: {} });
  const { namesRepository } = await namespace("lib/setupApi.ts");
  for (const text of ["owner/repo", " owner/repo/ ", "https://www.dolthub.com/repositories/owner/repo", "dolthub.com/repositories/owner/repo/data/main?x=1", "https://doltremoteapi.dolthub.com/owner/repo"]) assert.ok(namesRepository(text), text);
  for (const text of ["https://github.com/owner/repo", "https://www.dolthub.com/owner/repo", "a/b/c", "owner/", "my repo/x y", ""]) assert.ok(!namesRepository(text), text);
});

test("a sector tile's foot shows only what fits whole", async () => {
  const { namespace } = loader({ stubs: { "icons/Icon": { Icon: none } } });
  const { HeatTile } = await namespace("ui/HeatTile.tsx");
  const data = { kind: "sector", name: "Layer 1", coins: [], cap: 1.234e12, value: 1, median: -0.0123, up: 112, down: 134 };
  let longest = 0;
  for (let width = 95; width <= 500; width += 5) {
    const html = renderToStaticMarkup(createElement(HeatTile, { tile: { data, x: 0, y: 0, width, height: 120 }, color: "funding", local: 87,
      frame: { width: 1200, height: 800, maxArea: 60_000, minArea: 2000 }, hovered: false, selected: false, onPick() {} }));
    const pad = Number(/padding:([\d.]+)/.exec(html)[1]), size = Number(/font-size:([\d.]+)/.exec(html)[1]), foot = flat(/whitespace-nowrap">([^<]*)<\/div><\/button>/.exec(html)[1]);
    assert.ok(foot.length * size * 0.62 + 2 * pad <= width || !foot.includes("·"), `${width}: ${foot}`);
    longest = Math.max(longest, foot.split("·").length);
  }
  assert.equal(longest, 4, "a wide tile shows all four");
});

test("a first start whose request is refused does not say that the key was added", async () => {
  globalThis.window ??= {};
  const { react, render } = hooks(), FormButton = none;
  const { namespace } = loader({ stubs: { react, "lib/clipboard": { copyText: none }, "ui/Typing": { Typing: none }, "ui/primitives": { External: none, Pressable: none },
    "ui/Field": { FormButton, TextField: none }, "state/atom": { useAtom: none }, "state/paper": { paperService: {} },
    "lib/transport": { pageFetch: async () => ({ status: 400, json: async () => ({ code: "REMOTE_INVALID", message: "no" }) }) } } });
  const { FirstRun } = await namespace("widgets/FirstRun.tsx");
  const setup = { state: "waiting", repository: "owner/ledger", local: false, public_key: "ssh-ed25519 AAAA", key_refusal: null, step: null, refusal: null };
  const page = () => walk(render(FirstRun, { setup, onReady() {}, onOpen() {} }));
  page().find((el) => el.type === FormButton && el.props.children === "Set up public ledger").props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  const answers = page().find((el) => el.type?.name === "Answers");
  assert.equal(answers.props.keyAdded, false);
});

test("the page's notices take a row of its layout, all of them, so none covers a control", async () => {
  const names = ["UnresolvedRuns", "MissingVersion", "PaperRefusal"], marks = Object.fromEntries(names.map((n) => [n, () => n])), Shell = () => null;
  const { namespace } = loader({ stubs: {
    "radix-ui": { Tooltip: { Provider: none } }, "widgets/FirstRun": { FirstRun: none }, "model/view": { NO_VIEW: {}, ViewProvider: none },
    "state/atom": { useAtom: none }, "state/firstRun": { firstRun: {} }, "shell/Shell": { Shell }, "widgets/MissingVersion": marks, "widgets/paper/PaperRefusal": marks,
    "widgets/live/LiveDialogs": { LiveDialogs: none }, "widgets/ledger/LedgerPages": { LedgerPages: none }, "widgets/live/UnresolvedRuns": marks } });
  const tree = (await namespace("App.tsx")).App({ view: null });
  assert.equal(walk(tree).find((el) => /\bfixed\b/.test(el.props?.className ?? "")), undefined);
  assert.deepEqual(walk(find(tree, Shell).props.notices).map((el) => names.find((n) => marks[n] === el.type)).filter(Boolean), names);
});

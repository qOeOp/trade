// What the tests share besides the loader (load.mjs): a hook runner that renders one component as React would keep
// its state, walks over the element tree a component returns, and the browser's storage as a Map.
import * as React from "react";

/**
 * A hook runner for components called as plain functions: state, refs and memos keep their slots by call order across
 * renders. `effects` says what useEffect does: "none" (never runs), "every" (runs on each render, no slot) or "deps"
 * (runs when its dependencies change, after cleaning up the last run). `react` is the module to stub "react" with.
 */
export function hooks({ effects = "none" } = {}) {
  let slots = [], at = 0, dirty = false;
  const same = (was, deps) => Boolean(was?.deps && deps) && was.deps.length === deps.length && deps.every((d, k) => Object.is(d, was.deps[k]));
  const react = { ...React,
    useState(initial) {
      const i = at++;
      if (!(i in slots)) slots[i] = { value: typeof initial === "function" ? initial() : initial };
      const slot = slots[i];
      return [slot.value, (next) => { slot.value = typeof next === "function" ? next(slot.value) : next; dirty = true; }];
    },
    useRef(initial) { const i = at++; if (!(i in slots)) slots[i] = { current: initial }; return slots[i]; },
    useMemo(f, deps) { const i = at++; if (!same(slots[i], deps)) slots[i] = { deps, value: f() }; return slots[i].value; },
    useCallback: (f, deps) => react.useMemo(() => f, deps),
    useEffect(f, deps) {
      if (effects === "every") f();
      if (effects !== "deps") return;
      const i = at++;
      if (same(slots[i], deps)) return;
      slots[i]?.cleanup?.();
      slots[i] = { deps, cleanup: f() };
    },
  };
  return {
    react,
    /** One render of `component`, its hooks from the first slot. */
    render: (component, props) => { at = 0; dirty = false; return component(props); },
    /** Renders again while a render sets state, as React does before it commits. */
    settle(component, props) {
      let tree;
      do { dirty = false; at = 0; tree = component(props); } while (dirty);
      return tree;
    },
    /** The next hook takes slot `n`: a child component called by hand keeps slots apart from its parent's. */
    seek: (n) => { at = n; },
    /** A new mount: every slot empty. */
    mount: () => { slots = []; at = 0; },
  };
}

/** Every element in a tree a component returned, depth first, through `props.children` and a page's row of buttons
 *  (ui/PanelDialog.tsx Actions), drawn. */
export const walk = (node) => !node || typeof node !== "object" ? []
  : Array.isArray(node) ? node.flatMap(walk) : [node, ...walk(node.type?.name === "Actions" ? node.type(node.props) : node.props?.children)];

/** The first element of `node` of type `type`; else undefined. */
export const find = (node, type) => walk(node).find((el) => el.type === type);

/** What a component whose whole page is one element (ui/PanelDialog.tsx) draws: that element's own component, called. */
export const drawn = (page) => page.type(page.props);

/** The text a tree reads: strings and numbers, joined. */
export const text = (node) => node == null || typeof node === "boolean" ? "" : typeof node !== "object" ? String(node)
  : Array.isArray(node) ? node.map(text).join("") : text(node.props?.children);

/** A Storage (localStorage, sessionStorage) over `kept`. */
export const storage = (kept = new Map()) => ({
  getItem: (key) => kept.get(key) ?? null, setItem: (key, value) => { kept.set(key, value); }, removeItem: (key) => { kept.delete(key); },
});

/** state/machines.ts on a page with no remote machine registered. */
export const NO_MACHINES = { useMachines: () => [], machines: { get: () => [], subscribe() {} }, machineOf: () => undefined, machineRuns: () => [],
  readMachine: async () => {}, machinesDialog: { get: () => null, set() {} } };
/** What this computer's daemon says of each run, as state/paper.ts tells runs of a remote machine apart. */
export const runServices = (service) => ({ runService: (run, own) => own, useRunService: () => service() });

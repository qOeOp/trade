import type { KeyboardEvent } from "react";
import type { LineageNode } from "../../model/types";
import { select } from "../../state/selection";

/** ↑ and ↓ on the canvas: the version on the row above or below the focused one, else the selected one, is selected everywhere, comes into
 *  view and takes the keyboard focus, as in a tree. With neither drawn they start at the first or last. */
export function walk(event: KeyboardEvent<HTMLElement>, nodes: readonly LineageNode[], selected: string | null): void {
  const step = { ArrowUp: -1, ArrowDown: 1 }[event.key];
  // A version's menu is a portal, whose keys React hands on to the canvas.
  if (!step || !event.currentTarget.contains(event.target as Node) || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  const ids = nodes.filter((n) => n.x != null).sort((a, b) => a.row - b.row).map((n) => n.id)
  const focused = (event.target as Element).closest<HTMLElement>(".react-flow__node")?.dataset.id;
  const at = ids.indexOf((focused && ids.includes(focused) ? focused : selected) ?? "");
  const next = ids[at < 0 && step < 0 ? ids.length - 1 : at + step];
  event.preventDefault();
  if (!next) return;
  select(next, { reveal: true });
  event.currentTarget.querySelector<HTMLElement>(`.react-flow__node[data-id="${CSS.escape(next)}"]`)?.focus({ preventScroll: true });
}

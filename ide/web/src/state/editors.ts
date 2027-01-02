// The editor's open file: the source of the selected version, wherever it is chosen, so the editor and Details never
// show two versions. It opens whole; "Compare with parent" shows its change from its parent's source instead, kept on
// across versions until it is turned off or the source view is left. On the research page the editor shows the
// file while Sources is the left tool window last chosen; while Versions is, it shows the lineage instead (shell/Editor.tsx).
import { atom, useAtom } from "./atom";
import { requestFocus } from "./linking";
import { select } from "./selection";
import { shell, showToolWindow } from "./shell";

const comparing = atom(false);
export const useComparing = () => useAtom(comparing);
export const toggleDiff = () => comparing.set(!comparing.get());
shell.subscribe(() => { const { page, last } = shell.get(); if (page !== "research" || last.left !== "sources") comparing.set(false); });

/** Selects version `id`, one the view holds, and opens its source. */
export function openSource(id: string): void {
  select(id);
  showToolWindow("sources", "left");
}

/** Selects version `id` and opens its change from its parent's source. */
export function openDiff(id: string): void {
  openSource(id);
  comparing.set(true);
}

/** Back to the lineage: Versions on the left, the canvas in the editor, from any page. */
export const showLineage = () => showToolWindow("versions", "left");

/** Selects version `id` and brings it into view on the graph, from any page. */
export const locate = (id: string) => { select(id); showLineage(); requestFocus(id); };

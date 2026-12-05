import type { Atom } from "../state/atom";

/** Keyboard focus goes back where it was when `open` was set, once it is cleared: a dialog opened without a Radix
 *  trigger (the palette, by its toolbar button or ⌘K) otherwise leaves focus on <body>, and the next Tab starts at the
 *  top of the page. Not when something else took focus meanwhile (a dialog a palette command opened). Returns the
 *  unsubscribe. */
export function returnFocus(open: Atom<boolean>): () => void {
  let opener: HTMLElement | null = null;
  return open.subscribe(() => {
    // Atoms call their listeners as they are set, before React draws the change, so the opener still has focus.
    if (open.get()) { opener = document.activeElement instanceof HTMLElement ? document.activeElement : null; return; }
    const back = opener;
    opener = null;
    // After the dialog's own close, which runs once React has drawn it closed.
    if (back) window.setTimeout(() => { if (back.isConnected && (!document.activeElement || document.activeElement === document.body)) back.focus(); });
  });
}


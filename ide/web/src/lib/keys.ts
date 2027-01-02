import { tinykeys } from "tinykeys";

/** A Mac, by tinykeys' own test: there `$mod` is ⌘, elsewhere Ctrl. */
const MAC = typeof navigator !== "undefined" && /Mac|iPod|iPhone|iPad/.test(navigator.platform);
const NAMES: Record<string, string> = { "⌘": "Ctrl+", "⌃": "Ctrl+", "⌥": "Alt+", "⇧": "Shift+" };
/** A shortcut written with Mac symbols (⌘K, ⌥8, ⇧Esc) as this platform writes it: unchanged on a Mac,
 *  Ctrl+K, Alt+8, Shift+Esc elsewhere. */
export const keyLabel = (keys: string, mac = MAC) => (mac ? keys : keys.replace(/[⌘⌃⌥⇧]/g, (k) => NAMES[k]!));

/** True while the user is typing in a field, when only a shortcut marked `whileTyping` fires. */
function typing(e: KeyboardEvent): boolean {
  const t = e.target as HTMLElement | null;
  return !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
}

/** True while a dialog covers the page; a menu or panel anchored to its control (Radix's popper) covers nothing. */
const covered = () => document.querySelector(":is([role=dialog], [role=alertdialog], dialog[open]):not([data-radix-popper-content-wrapper] *)") !== null;

/** `closes`: true while the open dialog is the one this shortcut opened, which it then closes. */
type Binding = { keys: string; run: () => void; whileTyping?: boolean; closes?: () => boolean };

/** Binds shortcuts on the window, none of which acts behind a dialog; returns the unbind function. */
export function bind(bindings: readonly Binding[]): () => void {
  return tinykeys(window, Object.fromEntries(bindings.map((b) => [b.keys, (e: KeyboardEvent) => {
    if ((!b.whileTyping && typing(e)) || (covered() && !b.closes?.())) return;
    e.preventDefault();
    b.run();
  }])), { ignore: (e) => e.repeat || e.isComposing });  // its default drops every key pressed in a field, `whileTyping` or not
}

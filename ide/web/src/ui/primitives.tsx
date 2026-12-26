// The smallest generic parts every page uses: the dialog panel and scrim, a bare button, an outside link, a
// shortcut and a spinner.
import type { ComponentProps, ReactNode } from "react";
import { Icon } from "../icons/Icon";
import type { IconName } from "../icons/registry";
import { keyLabel } from "../lib/keys";

/** A centred dialog's panel and the scrim behind any modal; one spelling for every dialog. */
export const PANEL = "fixed left-1/2 top-[18%] z-50 max-h-[calc(82dvh-16px)] w-[440px] max-w-[calc(100vw-32px)] -translate-x-1/2 space-y-3 overflow-y-auto rounded-popup border border-popup-border bg-popup p-4 text-dense shadow-popup outline-none";
export const SCRIM = "fixed inset-0 z-40 bg-scrim";

/** A button whose look is all its content's (a tile, a card, a hover action): the caller styles it whole. */
export const Pressable = (props: ComponentProps<"button">) => <button type="button" {...props} />;

/** A link that opens outside the IDE, underlined in the text colour and marked ↗. */
export const External = ({ href, children }: { href: string; children: ReactNode }) =>
  <a className="text-fg underline decoration-line-strong underline-offset-3 hover:decoration-current" href={href} target="_blank" rel="noreferrer">{children} ↗</a>;

/** A shortcut as the platform writes it: ⌘K on a Mac, Ctrl+K elsewhere. */
export function Kbd({ children }: { children: string }) {
  return <kbd className="rounded-badge border border-line-strong bg-island px-1 font-mono text-small text-fg-faint">{keyLabel(children)}</kbd>;
}

/** A turning ring for work in flight; under reduced motion the `still` icon stands in its place. */
export const Spinner = ({ size = 12, still = "history", className = "" }: { size?: 12 | 16; still?: IconName; className?: string }) =>
  <><Icon name="loading" size={size} className={`${className} motion-safe:animate-spin motion-reduce:hidden`} />
    <Icon name={still} size={size} className={`${className} motion-safe:hidden`} /></>;

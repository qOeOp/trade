import type { ReactNode } from "react";
import { Dialog } from "radix-ui";
import { FormButton } from "./Field";
import { PANEL, SCRIM } from "./primitives";

/** A page's one row of buttons at its right edge: `before`, Close, then `children`, the one that commits. */
export const Actions = ({ close, busy = false, before, children }: { close: () => void; busy?: boolean; before?: ReactNode; children?: ReactNode }) => (
  <div className="flex flex-wrap justify-end gap-2 pt-1">{before}<FormButton disabled={busy} onClick={close}>Close</FormButton>{children}</div>
);

/** A page a link opens has had no click or key yet, and the browser would ring the button it focuses first as if the
 *  keyboard had; the next Tab rings as everywhere. */
function quietly(event: Event) {
  const page = event.currentTarget;
  if (navigator.userActivation?.hasBeenActive !== false || !(page instanceof HTMLElement) || page.contains(document.activeElement)) return;
  event.preventDefault();
  page.querySelector("button")?.focus({ focusVisible: false });
}

/** A centred page over the IDE: its title, a line saying what it is, its own content and its `actions` (Close alone
 *  without; null where the content, a form, ends with them). While `busy` it cannot be closed, by Close, Escape or a
 *  press outside. */
export function PanelDialog({ open = true, busy = false, close, title, note, actions, children }: {
  open?: boolean; busy?: boolean; close: () => void; title: string; note: string; actions?: ReactNode; children: ReactNode;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={(next) => { if (!next && !busy) close(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className={SCRIM} />
        <Dialog.Content className={PANEL} onOpenAutoFocus={quietly}>
          <div>
            <Dialog.Title className="text-ui font-semibold">{title}</Dialog.Title>
            <Dialog.Description className="text-fg-muted">{note}</Dialog.Description>
          </div>
          {children}
          {actions === undefined ? <Actions close={close} busy={busy} /> : actions}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

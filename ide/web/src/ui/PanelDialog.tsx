import type { ReactNode } from "react";
import { Dialog } from "radix-ui";
import { FormButton } from "./Field";
import { PANEL, SCRIM } from "./primitives";

/** A centred page over the IDE: its title, a line saying what it is, its own content and Close. While `busy` it cannot
 *  be closed, by Close, Escape or a press outside. */
export function PanelDialog({ open = true, busy = false, close, title, note, children }: {
  open?: boolean; busy?: boolean; close: () => void; title: string; note: string; children: ReactNode;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={(next) => { if (!next && !busy) close(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className={SCRIM} />
        <Dialog.Content className={PANEL}>
          <div>
            <Dialog.Title className="text-ui font-semibold">{title}</Dialog.Title>
            <Dialog.Description className="text-fg-muted">{note}</Dialog.Description>
          </div>
          {children}
          <div className="flex justify-end pt-1"><FormButton disabled={busy} onClick={close}>Close</FormButton></div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

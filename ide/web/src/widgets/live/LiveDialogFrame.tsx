import { useEffect, useRef, type ReactNode } from "react";
import { Dialog } from "radix-ui";
import { FormButton } from "../../ui/Field";
import { SCRIM } from "../../ui/primitives";

/** One scroll body, opening with the Live service's `notice` when it has one; the same dialog becomes a
 *  full-screen form in a narrow window. */
export function LiveDialogFrame({ open, close, title, description, notice, children, footer, narrow = false }: {
  open: boolean; close: () => void; title: string; description: string; notice?: string | null; children: ReactNode; footer: ReactNode; narrow?: boolean;
}) {
  const heading = useRef<HTMLHeadingElement>(null), body = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (open) { heading.current?.focus(); if (body.current) body.current.scrollTop = 0; }
  }, [open]);
  return <Dialog.Root open={open} onOpenChange={(next) => { if (!next) close(); }}>
    <Dialog.Portal>
      <Dialog.Overlay className={SCRIM} />
      <Dialog.Content onOpenAutoFocus={(event) => { event.preventDefault(); heading.current?.focus(); }}
        className={`fixed inset-0 z-50 flex h-dvh w-screen flex-col bg-popup text-dense shadow-popup outline-none sm:inset-auto sm:left-1/2 sm:top-1/2 sm:h-auto sm:max-h-[calc(100dvh-64px)] sm:max-w-[calc(100vw-48px)] sm:-translate-x-1/2 sm:-translate-y-1/2 sm:rounded-popup sm:border sm:border-popup-border ${narrow ? "sm:w-[520px]" : "sm:w-[720px]"}`}>
        <header className="shrink-0 space-y-3 border-b border-line px-4 pb-3 pt-[max(0.75rem,env(safe-area-inset-top))]">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0 space-y-1">
              <Dialog.Title ref={heading} tabIndex={-1} className="text-ui font-semibold outline-none">{title}</Dialog.Title>
              <Dialog.Description className="text-small text-fg-muted">{description}</Dialog.Description>
            </div>
            <FormButton aria-label="Close dialog" onClick={close} className="min-w-0">Close</FormButton>
          </div>
        </header>
        <div ref={body} className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-4">
          {notice && <p role="status" className="mb-4 text-small text-misses-fg">{notice}</p>}{children}
        </div>
        <footer className="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-line px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">{footer}</footer>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>;
}

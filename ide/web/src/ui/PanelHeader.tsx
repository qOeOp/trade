import type { ReactNode } from "react";
import type { IconName } from "../icons/registry";
import { IconButton } from "./IconButton";

/** `useIdle`, a hook: the action would do nothing now, so it is greyed; it is read apart from the window the header
 *  belongs to, which may set what it reads as it draws. */
export type HeaderAction = { id: string; icon: IconName; label: string; keys?: string; run: () => void; active?: boolean; useIdle?: () => boolean };

const never = () => false;
/** One action. Greyed it keeps its tooltip, which a disabled button would not show, and the keyboard's focus. */
function Action({ icon, label, keys, active, run, useIdle = never }: HeaderAction) {
  const idle = useIdle();
  return <IconButton icon={icon} label={label} keys={keys} active={active} aria-disabled={idle || undefined} onClick={idle ? undefined : run} />;
}

/** A tool window's header row, the same on every island: the bold title (or tabs) at the left, its
 *  icon actions at the right. */
export function PanelHeader({ title, children, actions }: { title?: string; children?: ReactNode; actions: readonly HeaderAction[] }) {
  return (
    <div className="flex h-(--header-h) shrink-0 items-center gap-2 px-3">
      {title && <h2 className="shrink-0 font-semibold">{title}</h2>}
      {children}
      {actions.length > 0 && (
        <div className="ml-auto flex shrink-0 items-center gap-0.5">
          {actions.map((a) => <Action key={a.id} {...a} />)}
        </div>
      )}
    </div>
  );
}

import type { InputHTMLAttributes } from "react";
import { Icon } from "../icons/Icon";

/** A checkbox in the page's colours, the same in light and dark and on every browser: a box with the field's border on
 *  the page's surface, filled as the primary button and checked in its text colour when on. A native one follows the system's look
 *  instead (iOS fills it black in dark). */
export function Checkbox({ className = "", ...rest }: Omit<InputHTMLAttributes<HTMLInputElement>, "type">) {
  return (
    <span className={`relative inline-grid size-4 shrink-0 place-items-center ${className}`}>
      <input type="checkbox" {...rest}
             className="peer col-start-1 row-start-1 size-4 appearance-none rounded-badge border border-line-strong bg-island outline-none checked:border-primary checked:bg-primary focus-visible:ring-2 focus-visible:ring-focus/40 disabled:opacity-50" />
      <Icon name="check" size={12} className="pointer-events-none col-start-1 row-start-1 text-primary-fg opacity-0 peer-checked:opacity-100" />
    </span>
  );
}

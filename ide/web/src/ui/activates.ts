import type { KeyboardEvent } from "react";

/** A clickable row's props: it takes focus and opens on Enter or Space as on a click, unless the key was pressed on a
 *  control inside the row. */
export const activates = (open: () => void) => ({
  tabIndex: 0, onClick: open,
  onKeyDown: (e: KeyboardEvent<HTMLElement>) => {
    if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault();
    open();
  },
});

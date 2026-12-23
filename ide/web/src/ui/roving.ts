import type { KeyboardEvent } from "react";

// One focus stop for a row of options (WAI-ARIA tabs and radio group): Tab reaches the chosen option, or the first
// that can be chosen when none is; the arrow keys, Home and End move to another, choose it and focus it, wrapping
// at the ends and passing over a disabled one. `role` names the options inside the row, in the order of `items`.
export function roving<T>({ items, value, onChange, role }: {
  items: readonly { id: T; disabled?: boolean }[]; value: T; onChange: (id: T) => void; role: "tab" | "radio";
}) {
  const open = items.map((one) => !one.disabled);
  const chosen = items.findIndex((one, i) => open[i] && one.id === value);
  const stop = chosen >= 0 ? chosen : open.indexOf(true);
  return {
    tabIndex: (i: number) => (i === stop ? 0 : -1),
    onKeyDown: (e: KeyboardEvent<HTMLElement>) => {
      const options = [...e.currentTarget.querySelectorAll<HTMLElement>(`[role="${role}"]`)];
      const from = options.indexOf(e.target as HTMLElement);
      const to = from < 0 ? -1 : next(open, from, e.key);
      if (to < 0) return;
      // The key is the row's: a list around it that moves on the same keys (the Runs menu) must not move too.
      e.preventDefault(); e.stopPropagation();
      if (to !== from) { onChange(items[to]!.id); options[to]?.focus(); }
    },
  };
}

/** ↑ ↓ in a popup's list: the focus moves to the row (each matching `rows`) before or after it, no further than the
 *  ends, and from the search box to the first. Only the outermost element of the popup takes it: a list inside that
 *  took it too would move the focus twice. */
export const stepping = (rows: string) => (e: KeyboardEvent<HTMLElement>) => {
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  const all = [...e.currentTarget.querySelectorAll<HTMLElement>(rows)], at = all.indexOf(document.activeElement as HTMLElement);
  all[e.key === "ArrowDown" ? at + 1 : Math.max(0, at - 1)]?.focus();
  e.preventDefault();
};

/** The option a key moves to from `from`, or -1 when the key does not move. */
function next(open: readonly boolean[], from: number, key: string) {
  const n = open.length;
  const walk = (start: number, d: 1 | -1) => {
    for (let k = 0, i = start; k < n; k++, i = (i + d + n) % n) if (open[i]) return i;
    return -1;
  };
  switch (key) {
    case "ArrowRight": case "ArrowDown": return walk((from + 1) % n, 1);
    case "ArrowLeft": case "ArrowUp": return walk((from - 1 + n) % n, -1);
    case "Home": return walk(0, 1);
    case "End": return walk(n - 1, -1);
    default: return -1;
  }
}

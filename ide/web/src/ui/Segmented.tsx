import type { ReactNode } from "react";

const LOOKS = {
  // A segmented control in a form, as macOS picks one of a few: the options sit in a recessed track on the frame
  // colour, the chosen one raised onto the island with a hairline; as wide, as tall and as round as the fields
  // around it. Views elsewhere switch with text tabs (Tabs.tsx).
  segmented: ["flex w-full items-center gap-0.5 rounded-control bg-frame p-0.5",
    "inline-flex h-6 min-w-0 grow items-center justify-center gap-1.5 whitespace-nowrap rounded-badge px-2 transition-colors",
    "bg-island text-fg shadow-raised ring-1 ring-line-strong", "text-fg-muted hover:text-fg"],
  // One of a few filters over a list, as small chips in a row: the chosen one on the selection fill, the others
  // muted until hovered; each may carry a faint count. Quieter than the segmented look.
  chips: ["flex flex-wrap gap-1", "inline-flex h-6 items-center gap-1 rounded-badge px-2 text-small transition-colors",
    "bg-selection text-fg", "text-fg-muted hover:bg-hover hover:text-fg"],
} as const;

/** One of a few options, picked as a radio group, in one of `LOOKS`. */
export function Segmented<T extends string>({ items, value, onChange, label, look = "segmented" }: {
  items: readonly { id: T; label: ReactNode; count?: number }[]; value: T; onChange: (id: T) => void; label: string;
  look?: keyof typeof LOOKS;
}) {
  const [group, item, on, off] = LOOKS[look];
  return (
    <div role="radiogroup" aria-label={label} className={group}>
      {items.map((one) => (
        <button key={one.id} type="button" role="radio" aria-checked={one.id === value} onClick={() => onChange(one.id)}
                className={`${item} ${one.id === value ? on : off}`}>
          {one.label}{one.count !== undefined && <span className="text-fg-faint">{one.count}</span>}
        </button>
      ))}
    </div>
  );
}

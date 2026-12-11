import type { ReactNode } from "react";
import { fillRole, inkRoles, type Step } from "../model/heat";
import { Icon } from "../icons/Icon";
import { v } from "../theme/roles";

// A veto year the development period cuts short: the part it took is hatched.
const HATCH = "repeating-linear-gradient(135deg, transparent 0 4px, color-mix(in oklab, currentColor 22%, transparent) 4px 5px)";

/** One History heatmap tile: `step` the annual return's colour (null: the grey middle), `quiet` muted text for a
 *  segment with nothing to read or counted in no verdict, `short` greyed (too short to count), `surprise` a small warning mark in the corner in the tile's ink, legible on every fill (its drawdown is a surprise, which falsifies; no border: the colour is the measure shown and a ring on top of it read as noise), `partial` hatched. With `onPick` it is a button (`label` its name) that shows its run, ringed in the focus blue
 *  while `picked`. */
export function HistoryTile({ step, quiet, short, surprise, partial, children, onPick, picked = false, label }: {
  step: Step | null; quiet: boolean; short: boolean; surprise: boolean; partial: boolean; children: ReactNode;
  onPick?: () => void; picked?: boolean; label?: string;
}) {
  const tile = <Tile step={step} quiet={quiet} short={short} surprise={surprise} partial={partial}>{children}</Tile>;
  if (!onPick) return <div>{tile}</div>;
  return (
    <button type="button" aria-pressed={picked} aria-label={label} onClick={onPick}
            className={`block w-full cursor-pointer rounded-xs ${picked ? "outline-2 outline-offset-1 outline-focus" : ""}`}>{tile}</button>
  );
}

function Tile({ step, quiet, short, surprise, partial, children }: { step: Step | null; quiet: boolean; short: boolean; surprise: boolean; partial: boolean; children: ReactNode }) {
  const [ink] = inkRoles(step);
  return (
    <div className={`relative grid h-7 min-w-[4.75rem] place-items-center whitespace-nowrap rounded-xs px-1.5 text-center tabular-nums ${quiet ? "italic" : ""}`}
         style={{ backgroundColor: short ? v("heat-0") : v(fillRole(step)), color: quiet ? v("fg-muted") : v(ink),
                  backgroundImage: partial ? HATCH : undefined, opacity: short ? 0.6 : 1 }}>
      {children}
      {surprise && <span aria-label="Drawdown surprise" className="absolute right-[2px] top-[2px] grid"><Icon name="warning" size={12} className="size-[9px]" /></span>}
    </div>
  );
}

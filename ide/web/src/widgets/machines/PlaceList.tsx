import { useId, type ReactNode } from "react";
import { placeName, type Place } from "../../lib/place";

type At = { place: Place; text: string; blocked: boolean };
const State = ({ text, blocked }: At) => <span className={`min-w-0 text-small wrap-anywhere ${blocked ? "text-misses-fg" : "text-fg-faint"}`}>{text}</span>;

/** The computers a run can start on, each with its state beside its name (`blocked`: it takes no start now). One is no
 *  choice: a line that says where it runs. Several are a radio group of short rows, the chosen one on a ground of its own.
 *  `foot`: registering another, at the right end of the label's line. */
export function PlaceList({ places, value, onChange, disabled, foot }: {
  places: readonly At[]; value: Place | undefined; onChange: (place: Place) => void; disabled: boolean; foot: ReactNode;
}) {
  const group = useId(), only = places.length === 1 ? places[0]! : null;  // the Live settings show a second list over the launch page's
  return (
    <div role={only ? undefined : "radiogroup"} aria-labelledby={`${group}-label`} className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-3 gap-y-1 text-dense">
      <div className="flex items-baseline gap-x-3">
        <span id={`${group}-label`} className="shrink-0 text-fg-muted">Run on</span>
        {only && <span className="flex min-w-0 flex-wrap items-baseline gap-x-3"><span className="text-fg wrap-anywhere">{placeName(only.place)}</span><State {...only} /></span>}
      </div>
      {/* Pulled out by a row's own padding, so the radios keep the label's line; the states line up. */}
      {!only && <div className="col-span-full row-start-2 -mx-2 grid max-h-44 w-fit grid-cols-[auto_auto_minmax(0,1fr)] gap-y-px overflow-y-auto">
        {places.map((at) => (
          <label key={at.place ?? ""} className="col-span-full grid grid-cols-subgrid items-baseline gap-x-2 rounded-control px-2 py-1 hover:bg-hover has-checked:bg-selection-inactive has-disabled:hover:bg-transparent">
            <input type="radio" name={group} checked={value === at.place} disabled={disabled} onChange={() => onChange(at.place)}
                   className="size-3.5 translate-y-0.5 appearance-none rounded-full border border-line-strong bg-island outline-none checked:border-4 checked:border-primary focus-visible:ring-2 focus-visible:ring-focus/40" />
            <span className="mr-1 min-w-0 text-fg wrap-anywhere">{placeName(at.place)}</span>
            <State {...at} />
          </label>
        ))}
      </div>}
      {/* After the radios, so that the keyboard comes to the choice first. */}
      <span className="col-start-2 row-start-1 text-small">{foot}</span>
    </div>
  );
}

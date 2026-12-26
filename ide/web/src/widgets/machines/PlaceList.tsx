import { useId, type ReactNode } from "react";
import { placeName, type Place } from "../../lib/place";
import { FieldLabel } from "../../ui/Field";

/** One of the computers a run can start on, picked as a radio group, each with its state under its name (`blocked`: it
 *  takes no start now); `wide` sets them side by side. `foot`: registering another. */
export function PlaceList({ places, value, onChange, disabled, foot, wide = false }: {
  places: readonly { place: Place; text: string; blocked: boolean }[]; value: Place | undefined; onChange: (place: Place) => void;
  disabled: boolean; foot: ReactNode; wide?: boolean;
}) {
  const group = useId();  // the Live settings show a second list over the launch page's
  return (
    <fieldset className="min-w-0" disabled={disabled}>
      <legend className="contents"><FieldLabel>Run on</FieldLabel></legend>
      <div className={`max-h-44 overflow-y-auto rounded-control border border-line-strong bg-island ${wide ? "@3xl:flex @3xl:flex-wrap" : ""}`}>
        {places.map(({ place, text, blocked }) => (
          <label key={place ?? ""} className={`flex items-start gap-2 border-b border-line px-2 py-1.5 last:border-b-0 has-checked:bg-selection-inactive ${wide ? "@3xl:flex-1 @3xl:basis-64 @3xl:border-b-0" : ""}`}>
            <input type="radio" name={group} checked={value === place} onChange={() => onChange(place)}
                   className="mt-0.5 size-3.5 shrink-0 appearance-none rounded-full border border-line-strong bg-island outline-none checked:border-4 checked:border-primary focus-visible:ring-2 focus-visible:ring-focus/40" />
            <span className="min-w-0 flex-1 wrap-anywhere">
              <span className="text-fg">{placeName(place)}</span>
              <span className={`block text-small ${blocked ? "text-misses-fg" : "text-fg-faint"}`}>{text}</span>
            </span>
          </label>
        ))}
      </div>
      <p className="mt-1 text-small">{foot}</p>
    </fieldset>
  );
}

import { useId, useState, type KeyboardEvent, type ReactNode } from "react";
import { Popover } from "radix-ui";
import { Icon } from "../icons/Icon";
import { changed, contracts, members, named, searched, shortName } from "../model/contracts";
import { usePhone } from "../state/phone";
import { Checkbox } from "./Checkbox";
import { Sheet } from "./Sheet";
import { TextButton } from "./TextButton";

/** How a list is changed in its panel: `offered` is what it started from, kept in view unticked when left out;
 *  `lists` are the ready-made lists to go back to. `whole`: the list is taken where it is sent, so this says what it is. */
type Edit = { offered: readonly string[]; onChange: (symbols: string[]) => void; whole?: string | null;
  lists: readonly { label: string; active: boolean; onPick: () => void }[] };

/** ← → ↑ ↓ and Home, End over the grid's boxes, and ↓ from the search box into it. */
function move(e: KeyboardEvent<HTMLElement>) {
  const cells = [...e.currentTarget.querySelectorAll<HTMLElement>("input[type=checkbox]")], at = cells.indexOf(document.activeElement as HTMLElement);
  if (!cells.length || (at < 0 && e.key !== "ArrowDown")) return;
  const top = (i: number) => cells[i]!.getBoundingClientRect().top, wrap = cells.findIndex((_, i) => top(i) !== top(0)), across = wrap < 0 ? cells.length : wrap;
  const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: across, ArrowUp: -across, Home: -at, End: cells.length - 1 - at }[e.key];
  if (step === undefined) return;
  e.preventDefault(); e.stopPropagation();
  cells[at < 0 ? 0 : at + step]?.focus();
}

/** The panel: a box that finds a contract (and adds those it names), then every contract in equal columns, a long list
 *  at a fixed height so searching never moves the panel. */
function Panel({ symbols, edit, focus }: { symbols: readonly string[]; edit?: Edit; focus: boolean }) {
  const [query, setQuery] = useState(""), about = useId();
  const all = edit ? members(edit.offered, symbols) : symbols, chosen = new Set(symbols), name = shortName(all);
  const found = searched(query, all, symbols), add = edit ? found.add : [];
  const set = (list: readonly string[], on: boolean) => edit?.onChange(changed(edit.offered, symbols, list, on));
  const enter = () => { if (add.length) { set(add, true); setQuery(found.bad.join(" ")); } };  // what is no symbol stays, said as such
  // While something is typed Enter in the box, and ⌘Enter anywhere here, adds it: a dialog around it does not start without it.
  const key = (e: KeyboardEvent<HTMLElement>) => {
    if (e.key !== "Enter") return move(e);
    if (e.nativeEvent.isComposing || !edit || !query.trim()) return;
    e.stopPropagation();
    if (e.metaKey || e.ctrlKey || (e.target as HTMLInputElement).type === "text") { e.preventDefault(); enter(); }
  };
  const note = edit && found.bad.length ? `Not a Binance symbol: ${found.bad.slice(0, 3).join(", ")}` : null;
  return <div className="flex flex-col gap-2 p-2 text-dense" onKeyDown={key}>
    {edit?.whole ? <p className="grid h-60 place-items-center text-center text-fg-faint">{edit.whole}</p> : <>
      <div className="flex items-center gap-2">
        <input autoFocus={focus} aria-label={edit ? "Find or add contracts" : "Find a contract"} aria-describedby={about} value={query} spellCheck={false} autoCapitalize="characters"
          placeholder={edit ? "Find or add, such as SOLUSDT" : `Search ${all.length} contracts`} onChange={(e) => setQuery(e.target.value)}
          className="h-(--form-h) min-w-0 flex-1 rounded-control border border-line-strong bg-island px-2 text-fg outline-none placeholder:text-fg-faint focus:border-focus" />
        {add.length > 0 && <TextButton size="form" onClick={enter} className="shrink-0">Add {contracts(add)}</TextButton>}
      </div>
      {/* Reached by Tab to scroll it where its cells take no focus. Scrolled down, a drag scrolls it back and does not close the sheet. */}
      <div role="group" aria-label="Contracts" tabIndex={edit ? undefined : 0} onTouchStart={(e) => { if (e.currentTarget.scrollTop > 0) e.stopPropagation(); }} className={`${all.length > 24 ? "h-60" : "max-h-60 min-h-12"} overflow-y-auto rounded-control outline-none focus-visible:ring-1 focus-visible:ring-focus`}>
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(112px,1fr))] gap-x-2">
          {found.shown.map((symbol, i) => <li key={symbol} title={symbol} className="min-w-0">
            {edit ? <label className={`flex h-(--row-h) items-center gap-1.5 rounded-control px-1 hover:bg-hover ${chosen.has(symbol) ? "text-fg" : "text-fg-faint"}`}>
              <Checkbox checked={chosen.has(symbol)} tabIndex={i ? -1 : 0} aria-label={symbol} onChange={(e) => set([symbol], e.target.checked)} />
              <span className="truncate">{name(symbol)}</span>
            </label> : <span aria-label={symbol} className="flex h-(--row-h) items-center px-1"><span className="truncate">{name(symbol)}</span></span>}
          </li>)}
        </ul>
        {!found.shown.length && <p className="px-1 py-1 text-fg-faint">{query ? "No match" : "No contracts yet"}</p>}
      </div>
    </>}
    <div className="flex flex-wrap items-center gap-x-2 border-t border-line pt-2">
      <span id={about} aria-live="polite" className={`mr-auto text-small ${note ? "text-fail-fg" : "text-fg-faint"}`}>{note ?? (query && !edit?.whole ? `${found.shown.length} found` : edit?.whole ? "" : edit ? `${symbols.length} of ${all.length} chosen` : `${all.length} contracts`)}</span>
      {edit?.lists.map((list) => <TextButton key={list.label} size="form" active={list.active} onClick={list.onPick}>{list.label}</TextButton>)}
      {edit && (symbols.length > 0 || edit.whole) && <TextButton size="form" onClick={() => edit.onChange([])}>{edit.whole ? "Name them" : "Clear"}</TextButton>}
    </div>
  </div>;
}

/** A run's contracts: up to three by name; more as one short line, the count and `from`, where the list comes from, that
 *  opens them in a panel (on a phone, a sheet). With `edit` the line always opens it and the list is changed there. */
export function Contracts({ symbols, from, edit, invalid = false }: { symbols: readonly string[]; from?: string | null; edit?: Edit; invalid?: boolean }) {
  const [open, setOpen] = useState(false), phone = usePhone();
  const line = edit?.whole ? from ?? "" : symbols.length ? contracts(symbols) : "Choose contracts", source = from && !edit?.whole && symbols.length && !named(symbols) ? ` · ${from}` : "";
  if (!edit && named(symbols)) return <span>{contracts(symbols)}</span>;
  const trigger: ReactNode = <><span className="truncate">{line}{source && <span className="text-fg-faint">{source}</span>}</span>
    <span className="shrink-0 text-icon"><Icon name="chevron-down" size={12} /></span></>;
  const look = `-mx-1 inline-flex min-w-0 max-w-full items-center gap-1 rounded-control px-1 text-left align-bottom transition-colors hover:bg-hover active:bg-pressed data-[state=open]:bg-pressed ${edit ? invalid ? "h-(--form-h) text-fail-fg" : "h-(--form-h) text-fg" : ""}`;
  const label = `Contracts: ${line}${source}`;
  if (phone) return <>
    <button type="button" aria-haspopup="dialog" aria-expanded={open} aria-label={label} onClick={() => setOpen(true)} className={look}>{trigger}</button>
    <Sheet open={open} onClose={() => setOpen(false)} title="Contracts"><Panel symbols={symbols} edit={edit} focus={false} /></Sheet>
  </>;
  // Modal, so its list scrolls over a dialog too: a dialog holds the wheel to its own content.
  return <Popover.Root modal open={open} onOpenChange={setOpen}>
    <Popover.Trigger aria-label={label} className={look}>{trigger}</Popover.Trigger>
    <Popover.Portal>
      <Popover.Content align="start" sideOffset={4} collisionPadding={8} aria-label="Contracts"
        className="z-50 w-[min(520px,var(--radix-popover-content-available-width))] rounded-popup border border-popup-border bg-popup shadow-popup outline-none">
        <Panel symbols={symbols} edit={edit} focus />
      </Popover.Content>
    </Popover.Portal>
  </Popover.Root>;
}

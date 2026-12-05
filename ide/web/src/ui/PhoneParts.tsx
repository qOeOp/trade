// The pieces a phone's pages are made of (docs/plans/ide-phone-scope-20261111.zh.md): the desktop's card, its
// equity figure (the whole part in the text colour, cents and unit faint), a change in a tinted capsule, a notice
// in a data colour, a section's heading, a held position's row and a sheet's pickable row.
import type { ReactNode } from "react";
import { fixed, signed } from "../lib/paperApi";
import { Icon } from "../icons/Icon";
import { pnlClass, textClass, wash, type DataRole } from "../theme/roles";
import type { Held } from "../model/runSnapshot";
import { MISSING, signedPct } from "../lib/format";

/** A card that opens a page: the desktop's card surface, its chevron at the top right. */
export function PhoneCard({ onClick, label, children }: { onClick: () => void; label: string; children: ReactNode }) {
  return (
    <button type="button" aria-label={label} onClick={onClick}
            className="relative block w-full overflow-hidden rounded-card border border-card-border bg-island-alt text-left active:bg-pressed">
      <span className="absolute right-3 top-2 text-icon"><Icon name="chevron-right" /></span>
      {children}
    </button>
  );
}

/** A row of a sheet's list that a tap picks, a touch target's height; a disabled one is shown, not offered. */
export function PhoneRow({ onClick, disabled, children }: { onClick: () => void; disabled?: boolean; children: ReactNode }) {
  return (
    <button type="button" disabled={disabled} onClick={onClick}
            className="flex min-h-11 w-full items-center gap-2 px-4 text-left active:bg-pressed disabled:active:bg-transparent">
      {children}
    </button>
  );
}

/** An amount as the equity reading shows it: the whole part large, cents and the unit faint. */
export function Amount({ value, size = "large" }: { value: number | null; size?: "large" | "medium" }) {
  const [whole = MISSING, cents = ""] = (value === null ? "" : fixed(value, 2) ?? "").split(".");
  return (
    <span className="whitespace-nowrap font-semibold tabular-nums leading-none tracking-tighter" style={{ fontSize: size === "large" ? 34 : 24 }}>
      {whole}{cents && <span className="text-fg-faint">.{cents}</span>}
      <span className="ml-1.5 align-baseline text-dense font-normal tracking-normal text-fg-faint">USDT</span>
    </span>
  );
}

/** A change in a capsule tinted in profit's or loss's colour: the amount and the percent, or either. */
export function Change({ amount = null, ratio = null }: { amount?: number | null; ratio?: number | null }) {
  // The figure shown first, as its text rounds it: a change that reads as zero is neither gain nor loss (#3954).
  const n = amount != null ? +amount.toFixed(2) : ratio != null ? +(ratio * 100).toFixed(2) : null;
  const role: DataRole | null = n == null || n === 0 ? null : n > 0 ? "meets" : "fail";
  const pct = ratio == null ? null : signedPct(ratio);
  return (
    <span className={`inline-flex h-6 items-center gap-1.5 rounded-badge px-1.5 text-dense tabular-nums ${pnlClass(n)}`}
          style={{ background: role ? wash(role, 14) : undefined }}>
      {amount != null && <span>{signed(amount)}</span>}{amount != null && pct && <span className="opacity-60">·</span>}{pct}
    </span>
  );
}

/** A notice at the top of a page, in the colour of what it says, its icon first. */
export function PhoneNotice({ tone, children }: { tone: "fail" | "misses"; children: ReactNode }) {
  return (
    <p role="status" className={`flex gap-2 rounded-card border px-3 py-2 text-dense ${textClass("fg")}`}
       style={{ background: wash(tone, 8), borderColor: wash(tone, 40) }}>
      <span className="mt-0.5 shrink-0"><Icon name="warning" tone={tone} /></span><span className="min-w-0">{children}</span>
    </p>
  );
}

/** A section's heading on a page: its name, and what it counts or where it is from at the right. */
export const PhoneHeading = ({ title, aside }: { title: string; aside?: ReactNode }) => (
  <div className="flex items-baseline justify-between gap-3 px-3 pb-2 pt-4">
    <h2 className="text-h2 font-semibold text-fg">{title}</h2>
    {aside != null && <span className="min-w-0 truncate text-dense text-fg-faint">{aside}</span>}
  </div>
);

/** A side in its colour: Long and Buy in profit's, Short and Sell in loss's. */
export const Side = ({ long, word }: { long: boolean | null; word?: string }) => long === null ? <span className="text-fg-faint">{MISSING}</span>
  : <span className={long ? "text-pnl-up" : "text-pnl-down"}>{word ?? (long ? "Long" : "Short")}</span>;

/** A held position: the contract, its side, size and entry, its open profit at the right. A long contract name and
 *  price wrap the entry whole onto a second line rather than cut it (1000PEPEUSDT … @ 0.0123456). */
export function HeldLine({ held }: { held: Held }) {
  return (
    <span className="flex items-baseline gap-2 text-dense tabular-nums">
      <span className="min-w-0"><span className="font-semibold">{held.symbol}</span> <Side long={held.long} /> {fixed(held.qty)} <span className="whitespace-nowrap">@ {fixed(held.entry) ?? MISSING}</span></span>
      {held.pnl != null && <span className={`ml-auto shrink-0 ${pnlClass(held.pnl, 2)}`}>{signed(held.pnl)}</span>}
    </span>
  );
}

/** A contract's name that may break before its quote asset (1000PEPE·USDT) when the table is too narrow for it. */
export const Contract = ({ symbol }: { symbol: string }) => { const [, base, quote] = /^(.+?)(USDT|USDC)?$/.exec(symbol) ?? [];
  return quote ? <>{base}<wbr />{quote}</> : <>{symbol}</>; };

/** A held position's entry price, with its mark under it when the table holds several (one mark is the heading's):
 *  a sixth column does not fit a phone's width. */
export function EntryMark({ held, several, places }: { held: Held; several: boolean; places?: number }) {
  const entry = fixed(held.entry, places) ?? MISSING;
  return several ? <>{entry}<span className="block text-small text-fg-muted">{fixed(held.mark, places) ?? MISSING}</span></> : entry;
}

/** The Positions heading's aside: the mark when exactly one position is held (several show theirs in the table), at
 *  `places` decimals (unknown: as many as it needs). */
export const heldAside = (held: readonly Held[], approx: boolean, places = -1): ReactNode =>
  !held.length ? "None open" : held.length === 1 && held[0]!.mark !== null && `mark ${approx ? "≈ " : ""}${fixed(held[0]!.mark, places)}`;

/** A plain table of a few columns at the page's edges: the first column left, the others right; a row of one cell
 *  is a note under the row above it, across the columns. The page's 12 px margin is kept at its edges only: five
 *  columns padded 12 px a side do not fit a 393 px phone. */
export function PhoneTable({ head, rows }: { head: readonly string[]; rows: readonly (readonly ReactNode[])[] }) {
  const pad = (i: number) => `py-2 ${i ? "text-right" : ""} ${i === 0 ? "pl-3 pr-1.5" : i === head.length - 1 ? "pl-1.5 pr-3" : "px-1.5"}`;
  return (
    <table className="w-full border-collapse text-dense tabular-nums">
      <thead><tr className="text-left text-fg-faint">{head.map((h, i) => <th key={h} className={`border-b border-line font-normal ${pad(i)}`}>{h}</th>)}</tr></thead>
      <tbody>{rows.map((row, r) => <tr key={r}>{row.length === 1
        ? <td colSpan={head.length} className="border-b border-line px-3 pb-2 pt-1.5">{row[0]}</td>
        : row.map((cell, i) => <td key={i} className={`border-b border-line ${pad(i)} ${i ? "" : "font-semibold"}`}>{cell}</td>)}</tr>)}</tbody>
    </table>
  );
}

/** A list row that opens in place: its line, and under it what it holds while open. */
export function PhoneDisclosure({ open, onToggle, head, children }: { open: boolean; onToggle: () => void; head: ReactNode; children: ReactNode }) {
  return (
    <div className={`border-b border-line ${open ? "bg-island-alt" : ""}`}>
      <button type="button" aria-expanded={open} onClick={onToggle} className="flex min-h-11 w-full items-center gap-2 px-3 py-2 text-left active:bg-pressed">{head}</button>
      {open && <div className="px-3 pb-3">{children}</div>}
    </div>
  );
}

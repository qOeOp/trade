import { Fragment, type ReactNode } from "react";
import { ANNUAL_DAYS } from "../../model/account";
import { duration, signed, usd } from "../../lib/format";
import { pnlClass } from "../../theme/roles";
import { Missing, Skeleton } from "../../ui/Missing";
import { Tip } from "../../ui/Tip";

type N = number | null | undefined;
/** One stage's readings. `account` and `stats` are absent where the page has none (the graph page),
 *  their values null until read; `reading` and `stale` mark figures still being read so each shows a
 *  pulsing placeholder instead of a missing hyphen. `dd` is the drawdown at the end (`ended`) or when
 *  last seen, or the run's stop. Every figure is a reading: nothing here judges one against a threshold. */
export type Facts = {
  basis: string;
  mdd: N; annual: N; short?: number;
  /** Absent where the page cannot compute them (a phone's paper run): the Ratios group then stays out.
   *  `plans`: the win rate is a sealed run's plan win rate, not the share of closed trades that won. */
  sharpe?: N; winRate?: N; plans?: boolean; reading?: boolean;
  account?: { ret: N; dd: N | "stop"; ended: boolean; stale: boolean };
  stats?: { pf: N; avgWin: N; avgLoss: N; perTrade: N; hold: N; inMarket: N; streak: N; stale: boolean };
};

const digits = (n: number) => (Math.abs(n) * 100).toFixed(2);
const pct = (n: number, places = 2) => `${(Math.abs(n) * 100).toFixed(places)}%`;
const sign = (n: number, plus = true) => (n > 0 && plus ? "+" : n < 0 ? "−" : "");
/** A profit factor; with wins and no losing trade it has no finite value, which "-" (not available) would hide. */
const factor = (n: number) => (Number.isFinite(n) ? n.toFixed(2) : "No losses");
const shown = (n: N, text: (n: number) => ReactNode, busy = false) => (n == null ? (busy ? <Skeleton /> : <Missing />) : text(n));

/** A short form in a row's one line; `whole` is what it stands for, in its tooltip and for a screen reader. */
const Short = ({ whole, children }: { whole: string; children: ReactNode }) => (
  <Tip content={whole}><span className="relative"><span aria-hidden="true">{children}</span><span className="sr-only">{whole}</span></span></Tip>
);
/** The days a run has of those its annual return needs, their unit apart; on a phone, which opens no tooltip, that they are too few. */
const few = (days: number, phone: boolean): Pick<Row, "n" | "u"> => ({
  n: <span className="text-fg-faint"><Short whole={`Annual return is shown from ${ANNUAL_DAYS} days; this run has ${Math.floor(days)}`}>{phone ? "Too short" : `${Math.floor(days)} / ${ANNUAL_DAYS}`}</Short></span>,
  u: !phone && <span aria-hidden="true" className="text-fg-faint">d</span>,
});
/** The characters a cell of the two-column strip holds, its name and its value, at the narrowest it is drawn (Board);
 *  an amount in the ledger keeps to it too, so its narrowest column of names is not cut for a long one. */
const CELL = 22;
/** `n` as `text` has it, or where that does not fit beside `name`, compact: +1.23M. */
const fitted = (name: string, n: number, text: string, u = ""): ReactNode => name.length + text.length <= CELL ? text
  : <Short whole={text}>{sign(n)}{usd(Math.abs(n)).slice(1)}{u}</Short>;
const money = (name: string, n: N, busy = false) => ({ name, value: shown(n, (v) => <span className={pnlClass(v, 2)}>{fitted(name, v, signed(v))}</span>, busy) });
/** The trades' three figures in USDT, in both forms. */
const moneys = (t: NonNullable<Facts["stats"]>) => [money("Average win", t.avgWin, t.stale), money("Average loss", t.avgLoss, t.stale), money("Per trade", t.perTrade, t.stale)];

const STEPS = 5;  // the drawdown track is graduated in fifths of its end

/** The deepest drawdown so far (quiet) and the drawdown now (in the text colour) along a track to its end (a Live
 *  run's drawdown brake), graduated in fifths, its end marked in the amber. */
export function Track({ used, now }: { used: number; now: number }) {
  return (
    <div className="relative h-1.5">
      <div className="absolute inset-0 flex gap-px overflow-hidden rounded-full">
        {Array.from({ length: STEPS }, (_, i) => {
          const fill = (part: number) => `${Math.max(0, Math.min(1, part * STEPS - i)) * 100}%`;
          return (
            <span key={i} className="relative flex-1 bg-grid">
              <span className="absolute inset-y-0 left-0 bg-fg-muted/45" style={{ width: fill(used) }} />
              <span className="absolute inset-y-0 left-0 bg-fg" style={{ width: fill(now) }} />
            </span>
          );
        })}
      </div>
      <span className="absolute -top-0.75 right-0 h-3 w-0.5 rounded-full bg-misses" />
    </div>
  );
}
const Drawdown = ({ f }: { f: Facts }) => <Tip content={f.basis}><span>Max drawdown</span></Tip>;

type Row = { name: ReactNode; n?: ReactNode; u?: ReactNode; sub?: boolean };
type Group = { title: string; aside?: string; rows: Row[] };
const num = (n: N, text: (n: number) => string, u?: string, busy = false): Pick<Row, "n" | "u"> =>
  n == null ? { n: busy ? <Skeleton /> : <Missing /> } : { n: text(n), u };

/** Narrow: one ledger. Each reading a line, its name at the left, its number on one right edge and its
 *  unit in a faint column after it; what qualifies it stands indented under it. */
function Ledger({ f, phone }: { f: Facts; phone: boolean }) {
  const { account: a, stats: t } = f;
  const hold = t?.hold == null ? null : duration(t.hold);
  const groups: Group[] = [
    { title: "Readings", rows: [
      { name: <Drawdown f={f} />, ...num(f.mdd, digits, "%", f.reading) },
      ...a ? [a.dd === "stop" ? { name: "At the stop", sub: true } : { name: a.ended ? "Below peak at end" : "Below peak, last seen", ...num(a.dd, digits, "%", a.stale), sub: true },
        { name: "Return", ...num(a.ret, (n) => `${sign(n)}${digits(n)}`, "%", a.stale) }] : [],
      { name: "Annual return", ...f.short != null ? few(f.short, phone) : num(f.annual, (n) => `${sign(n)}${digits(n)}`, "%", f.reading) },
    ] },
    ...f.sharpe === undefined && f.winRate === undefined && !t ? [] : [{ title: "Ratios", rows: [
      { name: "Sharpe", ...num(f.sharpe ?? null, (n) => `${sign(n, false)}${Math.abs(n).toFixed(2)}`, undefined, f.reading) },
      ...t ? [{ name: "Profit factor", ...num(t.pf, factor, undefined, t.stale) }] : [],
      { name: f.plans ? "Plan win rate" : "Win rate", ...num(f.winRate ?? null, digits, "%", f.reading) },
    ] }],
    ...t ? [
      { title: "Trades", aside: "USDT", rows: moneys(t).map(({ name, value }) => ({ name, n: value })) },
      // the hold's last unit stands in the unit column ("1h 5" "m"), so its number ends on the same edge
      { title: "Time", rows: [{ name: "Median hold", ...hold === null ? { n: t.stale ? <Skeleton /> : <Missing /> } : { n: hold.slice(0, -1), u: hold.slice(-1) } },
        { name: "In market", ...num(t.inMarket, digits, "%", t.stale) }, { name: "Losing streak", ...num(t.streak, (n) => `${n}`, undefined, t.stale) }] },
    ] : [],
  ];
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_auto_auto] pb-2">
      {groups.map((g) => (
        <Fragment key={g.title}>
          <div className="col-span-full grid grid-cols-subgrid border-t border-line-strong pt-2 pb-0.5 text-small text-fg-faint first:pt-1.5">
            <span>{g.title}</span>{g.aside && <span className="text-right">{g.aside}</span>}
          </div>
          {g.rows.map((r, i) => (
            <Fragment key={i}>
              <div className={`col-span-full grid grid-cols-subgrid items-baseline py-0.5 ${i > 0 && !r.sub ? "border-t border-line" : ""}`}>
                <span className={`min-w-0 truncate ${r.sub ? "pl-3 text-fg-faint" : "pr-3 text-fg-muted"}`}>{r.name}</span>
                <span className={`text-right whitespace-nowrap tabular-nums ${r.sub ? "text-fg-muted" : ""}`}>{r.n}</span>
                <span className="min-w-[2ch] pl-px text-fg-faint">{r.u}</span>
              </div>
            </Fragment>
          ))}
        </Fragment>
      ))}
    </div>
  );
}

type Cell = { name: string; value: ReactNode };

/** Wide: the drawdown and the return each a line, the value at the right edge and what qualifies it under
 *  it; every other reading in two columns of cells divided by rules, name at the
 *  left and value at the cell's right edge on one line, under small group headings. The grid is pulled out by a
 *  cell's padding and its rule and clipped, so the left cells start at the card's edge and the right
 *  cells end at it. */
function Strip({ f, phone }: { f: Facts; phone: boolean }) {
  const { account: a, stats: t } = f;
  const ddNote = a?.dd === "stop" ? "at the stop" : typeof a?.dd === "number" ? (a.ended ? `${pct(a.dd)} below the peak at the end` : `last seen ${pct(a.dd)} below the peak`) : null;
  const lines = [
    { name: "Max drawdown", value: shown(f.mdd, pct, f.reading), note: [ddNote] },
    ...a ? [{ name: "Return", value: shown(a.ret, (n) => `${sign(n)}${pct(n)}`, a.stale), note: [] }] : [],
  ];
  const short = f.short != null && few(f.short, phone), annual = short ? <>{short.n}{short.u && <>&nbsp;{short.u}</>}</>
    : shown(f.annual, (n) => <span className={pnlClass(n * 100, 2)}>{fitted("Annual return", n * 100, `${sign(n)}${pct(n)}`, "%")}</span>, f.reading);
  const groups: { title: string; aside?: string; cells: Cell[] }[] = [
    { title: "Returns", cells: [
      { name: "Annual return", value: annual }, { name: "Sharpe", value: shown(f.sharpe ?? null, (n) => `${sign(n, false)}${Math.abs(n).toFixed(2)}`, f.reading) },
      ...t ? [{ name: "Profit factor", value: shown(t.pf, factor, t.stale) }] : [], { name: f.plans ? "Plan win rate" : "Win rate", value: shown(f.winRate ?? null, pct, f.reading) }] },
    ...t ? [
      { title: "Trades", aside: "USDT", cells: [...moneys(t), { name: "Losing streak", value: shown(t.streak, (n) => `${n}`, t.stale) }] },
      { title: "Time", cells: [{ name: "Median hold", value: shown(t.hold, duration, t.stale) }, { name: "In market", value: shown(t.inMarket, pct, t.stale) }] },
    ] : [],
  ];
  return (
    <div className="pb-2">
      <div className="border-t border-line-strong">
        {lines.map((l, i) => (
          <div key={l.name} className={`flex flex-col gap-1 py-1.5 ${i > 0 ? "border-t border-line" : ""}`}>
            <div className="flex items-baseline justify-between gap-3 whitespace-nowrap">
              <span className="text-fg-muted">{l.name === "Max drawdown" ? <Drawdown f={f} /> : l.name}</span>
              <span className="tabular-nums">{l.value}</span>
            </div>
            {l.note.some(Boolean) && <p className="text-small text-fg-faint">{l.note.filter(Boolean).map((x, j) => <span key={j}>{j > 0 && " · "}{x}</span>)}</p>}
          </div>
        ))}
      </div>
      <div className="overflow-hidden"><div className="-mx-3"><div className="-ml-px grid grid-cols-2">
        {groups.map((g) => (
          <Fragment key={g.title}>
            <div className="col-span-full ml-px flex justify-between border-t border-line-strong px-3 pt-1.5 pb-0.5 text-small text-fg-faint"><span>{g.title}</span>{g.aside && <span>{g.aside}</span>}</div>
            {g.cells.map((c) => (
              <div key={c.name} className="flex min-w-0 items-baseline justify-between gap-x-2 whitespace-nowrap border-l border-line-strong px-3 py-0.5">
                <span className="shrink-0 text-fg-muted">{c.name}</span><span className="tabular-nums">{c.value}</span>
              </div>
            ))}
          </Fragment>
        ))}
      </div></div></div>
    </div>
  );
}

/** The card's readings as a compact two-column strip once the card is wide enough for CELL characters in each half (the
 *  default 420px inspector and wider), or as a single-column ledger when narrower. */
export function Board({ f, phone = false }: { f: Facts; phone?: boolean }) {
  return (
    <div data-readings className="@container">
      <div className="@min-[22.75rem]:hidden"><Ledger f={f} phone={phone} /></div>
      <div className="hidden @min-[22.75rem]:block"><Strip f={f} phone={phone} /></div>
    </div>
  );
}

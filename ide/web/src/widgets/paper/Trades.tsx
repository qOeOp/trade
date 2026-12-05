import { dateTime } from "../../lib/time";
import { useTimeZone } from "../../state/timeZone";
import { useMemo, type ReactNode } from "react";
import { fixed, precisions, signed, type Precision } from "../../lib/paperApi";
import { duration, MISSING } from "../../lib/format";
import { observedCloses, stoppedPositions } from "../../model/stoppedPositions";
import { holdings, trades, type Closed } from "../../model/trades";
import { useNow } from "../../ui/hooks/useNow";
import { useAtom } from "../../state/atom";
import { pickedTrade, pickTrade, tradesTab, type Stream } from "../../state/paperStream";
import { TextButton } from "../../ui/TextButton";
import { useOrders } from "./Orders";
import { ordersText } from "../../model/events";
import { pnlClass } from "../../theme/roles";
import { CELL, DETAIL, HEAD, usePickedScroll } from "./table";
import { activates } from "../../ui/activates";

const HOW: Record<Closed["how"], string> = { stop: "Stop", target: "Target", other: "Other" };
// Size and how a trade closed give way first when the page is narrow (table.ts); the contract column goes
// when one contract shows.

const mine = <T extends { symbol: string }>(rows: readonly T[], only: string | null) => (only ? rows.filter((r) => r.symbol === only) : rows);
/** The run's closed trades (`done`) and the positions its stop left open (`ended`), of the contract `only`
 *  (every contract when null): the list below and the count in the window's header. */
export function useTradeRows(s: Stream, only: string | null) {
  const done = useMemo(() => trades(s.lines), [s.lines]);
  const ended = useMemo(() => stoppedPositions(s.lines, observedCloses(s.bars, s.closes), s.seal?.stopped_ns ? s.seal.stopped_ns / 1e6 : null), [s.lines, s.bars, s.closes, s.seal]);
  return { done: mine(done, only), ended: mine(ended, only) };
}

type Cell = ReactNode | [ReactNode, string];
/** A row; one with a span (`id`, `from`, `to` in ms) picks it on a click: highlighted here, shown and marked on the chart. */
function Row({ cells, open = false, span }: { cells: (Cell | null)[]; open?: boolean; span?: { id: string; from: number; to: number } }) {
  const picked = useAtom(pickedTrade) === span?.id && !!span;
  const ref = usePickedScroll<HTMLTableRowElement>(picked);
  return (
    <tr ref={ref} data-selected={picked ? "" : undefined} {...(span && activates(() => pickTrade(span.id, span.from, span.to)))}
        className={`${span ? "cursor-pointer" : ""} ${open && !picked ? "bg-island-alt" : "transition-colors hover:bg-row-hover"}`}>
      {cells.filter((c) => c !== null).map((c, i) => { const [body, extra] = Array.isArray(c) ? c : [c, ""]; return <td key={i} className={`${CELL} ${extra.includes("text-left") ? "" : "text-right"} ${extra}`}>{body}</td>; })}
    </tr>
  );
}
const Faint = ({ children }: { children: ReactNode }) => <span className="text-fg-faint">{children}</span>;

/** The trades of the contract the chart shows (or of every contract on Equity), newest first, with what
 *  is open pinned on top on a tinted row: its mark in the exit's place, its stop and target under
 *  "Closed by", and "holding"; entries still working follow it. Sizes in the contract's lot decimals. The
 *  trade picked on the equity chart is highlighted and scrolled into view; a click on a trade's row picks it
 *  and shows its span on the chart, marked. */
export function Trades({ s, only }: { s: Stream; only: string | null }) {
  const now = useNow(30_000), zone = useTimeZone();
  const digits = useMemo(() => precisions(s.lines), [s.lines]);
  const book = useMemo(() => holdings(s.lines, s.state?.positions ?? null, s.state?.orders ?? [], !!s.seal), [s.lines, s.state, s.seal]);
  const { done, ended } = useTradeRows(s, only);
  const open = mine(book.open, only), pending = mine(book.pending, only);
  const placed = useOrders(s, only);
  const of = (symbol: string): Precision => digits.get(symbol) ?? { price: -1, size: -1 };
  const end = s.seal?.stopped_ns ? s.seal.stopped_ns / 1e6 : now;
  if (!open.length && !pending.length && !done.length && !ended.length) {
    if (!s.state && !s.seal) return <p className="px-3 py-3 text-dense text-fg-faint">No account snapshot yet for this run</p>;
    // Orders that never filled leave no trade: the count leads to them.
    return (
      <p className="flex items-center gap-1 px-3 py-3 text-dense text-fg-faint">
        {s.seal ? "The run ended flat, with no trades" : `Flat, no trades yet${only ? ` on ${only}` : ""}`}
        {placed.length > 0 && <> · <TextButton onClick={() => tradesTab.set("orders")}>{ordersText(placed)}</TextButton></>}
      </p>
    );
  }
  const contract = (symbol: string, strong = false): Cell | null => (only ? null : [strong ? <span className="font-medium">{symbol}</span> : symbol, "text-left"]);
  const side = (long: boolean): [ReactNode, string] => [long ? "Long" : "Short", `text-left ${long ? "text-pnl-up" : "text-pnl-down"}`];
  const heads = [
    !only && <th key="contract" className={`${HEAD} text-left`}>Contract</th>, <th key="side" className={`${HEAD} text-left`}>Side</th>,
    <th key="size" className={`${HEAD} text-right ${DETAIL}`}>Size</th>, <th key="entry" className={`${HEAD} text-right`}>Entry</th>, <th key="exit" className={`${HEAD} text-right`}>Exit / last</th>,
    <th key="by" className={`${HEAD} text-left ${DETAIL}`}>Closed by</th>, <th key="held" className={`${HEAD} text-right`}>Held</th>, <th key="pnl" className={`${HEAD} text-right`}>P&amp;L</th>, <th key="closed" className={`${HEAD} text-right`}>Closed / stopped</th>,
  ].filter(Boolean);
  return (
    <>
    <table className="w-full border-collapse text-dense tabular-nums">
      <thead><tr>{heads}</tr></thead>
      <tbody>
        {open.map((o) => {
          // Every working stop and target, nearest first: a position can hold more than one of each.
          const p = of(o.symbol), prices = (kind: string) => o.orders.filter((w) => w.kind === kind).map((w) => fixed(w.price, p.price)).join(" / ");
          const stop = prices("stop"), target = prices("target");
          return <Row key={o.id} open span={{ id: `open:${o.id}`, from: o.since || end, to: end }} cells={[
            contract(o.symbol, true), side(o.long), [fixed(o.quantity, p.size), DETAIL], fixed(o.average, p.price) ?? MISSING,
            [<><Faint>mark </Faint>{fixed(o.mark, p.price) ?? MISSING}</>, ""],
            [<>{stop && <><Faint>stop </Faint>{stop}</>}{stop && target && <Faint> · </Faint>}{target && <><Faint>target </Faint>{target}</>}
              {!stop && !target && <span className="text-misses-fg">no protection</span>}</>, `text-left ${DETAIL}`],
            o.since ? duration(end - o.since) : MISSING, [signed(o.pnl), pnlClass(o.pnl, 2)], ["holding", "text-fg-muted"],
          ]} />;
        })}
        {pending.map((w) => (
          <Row key={w.id} open cells={[
            contract(w.symbol, true), [`${w.side === "BUY" ? "Buy" : "Sell"} ${w.type.toLowerCase()}`, "text-left text-fg-muted"], [fixed(w.quantity, of(w.symbol).size), DETAIL],
            fixed(w.price, of(w.symbol).price) ?? MISSING, "", [<Faint>working entry</Faint>, `text-left ${DETAIL}`], "", "", ["waiting", "text-fg-muted"],
          ]} />
        ))}
        {ended.map((t) => {
          const p = of(t.symbol);
          return <Row key={`stopped:${t.id}`} span={{ id: `stopped:${t.id}`, from: t.opened || t.stopped, to: t.stopped }} cells={[
            contract(t.symbol), side(t.long), [fixed(t.quantity, p.size), DETAIL], fixed(t.entry, p.price) ?? MISSING,
            [<span title={t.observed === null ? "No price observed after entry" : dateTime(t.observed, zone)}><Faint>last </Faint>{fixed(t.last, p.price) ?? MISSING}</span>, ""],
            [<Faint>No closing fill</Faint>, `text-left ${DETAIL}`], t.opened ? duration(t.stopped - t.opened) : MISSING,
            [signed(t.pnl), pnlClass(t.pnl, 2)], [<span title={dateTime(t.stopped, zone)}>At stop · {dateTime(t.stopped, zone)}</span>, "text-fg-muted"],
          ]} />;
        })}
        {done.map((t) => {
          const p = of(t.symbol);
          return <Row key={t.id} span={{ id: t.id, from: t.opened || t.closed, to: t.closed }} cells={[
            contract(t.symbol), side(t.long), [fixed(t.quantity, p.size), DETAIL], fixed(t.entry, p.price) ?? MISSING, fixed(t.exit, p.price) ?? MISSING,
            [HOW[t.how], `text-left text-fg-muted ${DETAIL}`], t.opened ? duration(t.closed - t.opened) : MISSING, [signed(t.pnl), pnlClass(t.pnl, 2)], [dateTime(t.closed, zone), "text-fg-muted"],
          ]} />;
        })}
      </tbody>
    </table>
    {ended.length > 0 && <p className="px-3 py-2 text-small text-fg-faint">At stop: last recorded trade price and price P&amp;L, before fees and funding. These positions were not carried forward or closed by a fill.</p>}
    </>
  );
}

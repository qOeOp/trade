import { dateTime, utcInstant } from "../../lib/time";
import { useTimeZone } from "../../state/timeZone";
import { Fragment, useState, type ReactNode } from "react";
import { fixed, marketThrough, MISSING, plural } from "../../lib/format";
import { symbolOf, type Precision } from "../../lib/journal";
import { placeOf } from "../../lib/place";
import { Skeleton, TableSkeleton } from "../../ui/Missing";
import { NextSteps } from "../../ui/NextSteps";
import { TextButton } from "../../ui/TextButton";
import { Tip } from "../../ui/Tip";
import { FormButton } from "../../ui/Field";
import { pickTrade, usePickedTrade } from "../../state/paperStream";
import { CELL, HEAD, usePickedScroll } from "./table";
import { activates } from "../../ui/activates";
import { compare, type Cause, type Fed, type Comparison, type Group, type OrderRow, type RowClass, type SideDown, type Stage } from "../../state/compare";

const STAGE: Record<Stage, string> = { decision: "Order", fill: "Fill", fee: "Fee", funding: "Funding" };
const KIND: Record<RowClass, string> = { same: "same", time: "time", type: "type", quantity: "size", price: "price", amount: "amount", run_only: "only on paper", replay_only: "only in the replay" };
const FED: Record<Fed, string> = { metrics: "metrics", premium_index: "premium index", index_price: "index price" };
const CAUSE: Record<Exclude<Cause, "consequence">, string> = {
  settlement: "Binance settled the delisted contract", missing_bar: "a live bar was missing, and a replay without it decides as the run did", late_bar: "a live bar was still on its way",
  late_aggregate: "a longer kline had not reached the source in time", bar_mismatch: "a live bar differed from the archive, and a replay on it decides as the run did",
  metrics: "the metrics received differed from the archive", premium_index: "the premium index received differed from the archive",
  index_price: "the index price received differed from the archive", entry_gate: "the run held, withdrew or did not send the entry",
  held: "the run was held after a restart: no new entries, its own withdrawn",
  unbooked_funding: "the paper account books no funding, so an entry sized from equity differed",
  warmup: "the warm-up differed from the archive", contract_terms: "the contract terms or fee rates differed", window_end: "at the stop", unexplained: "unexplained" };
/** Why the connection reading Binance's send times was down (engine/kline_events.py). */
const SIDE_DOWN: Record<SideDown, string> = { starting: "not connected yet", closed: "closed", silent: "silent", refused: "refused", error: "failed" };
const ROLE: Record<string, string> = { entry: "entry", stop: "stop", target: "target" };
const WRAPPING = CELL.replace("whitespace-nowrap", "whitespace-normal");  // the Result cell: its clauses wrap between them

/** The head's right side on Comparison: the interval replayed (the last day of market data under the pointer),
 *  and "Replay again". */
export function CompareTools({ r, run }: { r: Comparison | null; run: string }) {
  const zone = useTimeZone();
  if (r?.state !== "done" || !r.result) return null;
  const { window: w, market_day: day, data_source: source, preliminary } = r.result;
  return (
    <>
      <Tip content={source === "rest" ? <>Preliminary: {preliminary?.market_day ? <>market {marketThrough(preliminary.market_day)}, then </> : null}Binance REST</> : <>Replayed with market {marketThrough(day)}</>}>
        <span className="whitespace-nowrap tabular-nums">{dateTime(utcInstant(w.start), zone, "minute")} → {dateTime(utcInstant(w.end), zone, "minute")}</span>
      </Tip>
      <TextButton onClick={() => void compare(run)}>Replay again</TextButton>
    </>
  );
}

const Count = ({ n, one, many = `${one}s`, tone }: { n: number; one: string; many?: string; tone: string }) => (
  <span><span className={n ? tone : "text-fg-muted"}>{n}</span> {n === 1 ? one : many}</span>
);
const Dot = ({ tone }: { tone: string }) => <i className={`mr-1.5 inline-block size-1.5 rounded-full align-middle ${tone}`} />;

/** What a group's first difference is: one side alone, or the stage and kind of its first differing order. */
function differs(g: Group): string {
  if (g.class === "run_only") return "Paper only";
  if (g.class === "replay_only") return "Replay only";
  if (g.stage === "funding") return "Funding";
  const row = g.first == null ? null : g.orders[g.first];
  return row && g.stage ? `${STAGE[g.stage]} ${KIND[row.class]}` : "Differs";
}

/** When an order row happened (ns): the earlier side's fill, else its order; a group's span (ms) and the id it is picked by. */
const atNs = (row: OrderRow) => Math.min(...[row.run, row.replay].flatMap((s) => (s ? [s.fill?.ts_ns ?? s.init_ns] : [])));
const spanOf = (g: Group, ms = g.orders.map((o) => Math.floor(atNs(o) / 1e6)), from = Math.min(...ms)) => ({ id: `compare:${g.instrument}:${from}`, from, to: Math.max(...ms) });

/** One order of a group: its fill (or its order when it never filled) on each side. The group's result stands on its
 *  first difference's row (its first row when that is funding); its other rows are grey. A click picks the group: its rows highlighted, its span marked on the chart. */
function Row({ g, row, i, only, p }: { g: Group; row: OrderRow; i: number; only: boolean; p: Precision }) {
  const zone = useTimeZone(), span = spanOf(g), picked = usePickedTrade() === span.id, ref = usePickedScroll<HTMLTableRowElement>(picked && i === 0);
  const same = g.class === "same", suspect = !!g.look_ahead_suspect, follows = g.cause === "consequence";
  const lead = i === (g.first ?? 0);
  const price = (side: OrderRow["run"]) => {
    const value = side?.fill?.px ?? side?.price ?? side?.trigger;
    return value ? <span className={side?.fill ? "" : "text-fg-faint"}>{fixed(value, p.price) ?? value}</span> : <span className="text-fg-ghost">{MISSING}</span>;
  };
  const at = atNs(row), bps = row.price_bps ?? null, delay = row.delay_ms ?? row.decision_delay_ms ?? null;
  return (
    <tr ref={ref} data-selected={picked ? "" : undefined} {...activates(() => pickTrade(span.id, span.from, span.to))} className={`cursor-pointer transition-colors hover:bg-row-hover ${same || follows || !lead ? "text-fg-muted" : ""}`}>
      {!only && <td className={`${CELL} text-left`}>{lead ? symbolOf(g.instrument) : ""}</td>}
      <td className={`${CELL} text-left text-fg-muted`}>{row.side === "BUY" ? "Buy" : "Sell"} {ROLE[row.role] ?? row.role}</td>
      <td className={`${CELL} text-left text-fg-muted`}>{dateTime(Math.floor(at / 1e6), zone)}</td>
      <td className={`${CELL} text-right`}>{price(row.run)}</td>
      <td className={`${CELL} text-right`}>{price(row.replay)}</td>
      <td className={`${CELL} text-right text-fg-muted`}>{delay == null ? "" : `${delay >= 0 ? "+" : "−"}${Math.abs(delay) < 1000 ? `${Math.abs(delay)} ms` : `${(Math.abs(delay) / 1000).toFixed(1)} s`}`}</td>
      <td className={`${CELL} text-right ${bps ? "" : "text-fg-faint"}`}>{bps == null ? "" : bps === 0 ? "0" : `${bps > 0 ? "+" : "−"}${Math.abs(bps).toFixed(1)}`}</td>
      <td className={`${WRAPPING} text-left`}>
        {same && row.refused_alone ? null : same || (!lead && row.class === "same") ? <span className="text-fg-faint">Same</span> : !lead ? <span className="text-fg-muted">{STAGE[row.stage ?? "decision"]} {KIND[row.class]}</span> : <>
          <span className="whitespace-nowrap"><Dot tone={suspect ? "bg-fail" : follows ? "bg-fg-muted" : "bg-misses"} />
          <span className={suspect ? "text-fail-fg" : follows ? "text-fg-muted" : "text-misses-fg"}>{differs(g)}</span></span>
          {row.class === "quantity" && <>{" "}<span className="whitespace-nowrap text-fg-muted">{fixed(row.run?.fill?.qty ?? row.run?.qty, p.size) ?? MISSING} vs {fixed(row.replay?.fill?.qty ?? row.replay?.qty, p.size) ?? MISSING}</span></>}
          {g.cause && <>{" "}<span className="whitespace-nowrap text-fg-muted">· {suspect ? "look-ahead suspect"
            : g.cause === "consequence" ? `after the difference at ${g.follows ? dateTime(utcInstant(g.follows), zone) : MISSING}` : CAUSE[g.cause]}</span></>}
          {g.by_hand && <>{" "}<span className="whitespace-nowrap text-misses-fg">· read by hand: other prices paid or another decision</span></>}
          {!!g.evidence?.early_bars && <>{" "}<span className="whitespace-nowrap text-fg-muted">· {plural(g.evidence.early_bars, "bar")} early, up to {Number(g.evidence.early_lead_ms).toFixed(1)} ms: the run's clock was behind</span></>}
          {!!g.evidence?.published_late_bars && <>{" "}<span className="whitespace-nowrap text-fg-muted">· {plural(g.evidence.published_late_bars, "bar")} sent late by Binance{g.evidence.publication_delay_ms ? `, up to ${(Number(g.evidence.publication_delay_ms) / 1000).toFixed(1)} s` : ""}</span></>}
          {!!g.evidence?.unknown_bars && <>{" "}<span className="whitespace-nowrap text-fg-muted">· {plural(g.evidence.unknown_bars, "bar")} with no Binance send time, reason unknown</span></>}
          {!!g.evidence?.side_down_bars && <>{" "}<span className="whitespace-nowrap text-fg-muted">· {plural(g.evidence.side_down_bars, "bar")} with no Binance send time: send-time stream {g.evidence.side_down_reasons.map((r) => SIDE_DOWN[r] ?? r).join(", ")}</span></>}
        </>}
        {row.refused_alone && <>{" "}<span className="whitespace-nowrap text-misses-fg">Refused on one side</span></>}
      </td>
    </tr>
  );
}

function Prompt({ children, action, label, extra }: { children: ReactNode; action?: () => void; label?: string; extra?: ReactNode }) {
  return (
    <div className="flex h-full min-h-24 flex-col items-center justify-center gap-3 px-3 text-center text-dense text-fg-muted">
      <div className="max-w-[52ch] text-pretty">{children}</div>
      {(action || extra) && <div className="flex flex-wrap items-center justify-center gap-2">
        {action && <FormButton primary icon="run" onClick={action}>{label}</FormButton>}
        {extra}
      </div>}
    </div>
  );
}

/** A sealed run against its replay on the archive, in one line of counts and then each group: an entry order with
 *  its position's stops and exits, paired with the replay's. A group's first difference (an order, its fill, its fee
 *  or the position's funding) stands on its row with why: a live bar missing, late or unlike the archive's, the
 *  warm-up, the contract terms or fee rates, the stop, or none of these, which for something only the replay did
 *  marks a look-ahead suspect. Once a contract's paths part, its later differences follow from the first and are
 *  grey. Differences are amber, suspects red. When nothing differs, the matching groups fold into one row. */
export function Compare({ r, run, only, digits }: {
  r: Comparison | null; run: string; only: string | null; digits: ReadonlyMap<string, Precision>;
}) {
  const [open, setOpen] = useState(false);
  const zone = useTimeZone();
  if (!r || r.key !== run || r.state === "comparing") {
    return (
      <div className="flex flex-col">
        <div className="flex flex-wrap items-center gap-3 px-3 py-2 text-dense">
          <Skeleton className="w-24" /><Skeleton className="w-20" /><Skeleton className="w-28" />
          {r?.state === "comparing" && <span className="ml-auto text-small text-fg-faint">Replaying on the archive… a run of an hour takes about half a minute.</span>}
        </div>
        <TableSkeleton rows={4} />
      </div>
    );
  }
  if (r.state === "none") return <Prompt action={() => void compare(run)} label="Replay and compare">Replay this run on the archived bars of the same interval, with the same source, image and warm-up, and compare every order. Nothing is recorded.</Prompt>;
  if (r.state === "failed" || !r.result) {
    const uncovered = r.error?.code === "COMPARE_UNCOVERED";
    // a remote machine's run ("tokyo/2") is compared on the archive only
    return <Prompt action={() => void compare(run)} label="Try again"
      extra={uncovered && !placeOf(run).machine && <TextButton size="form" onClick={() => void compare(run, true)}>Compare now on Binance REST</TextButton>}>
      <span className={uncovered ? "" : "text-fail-fg"}>{uncovered ? "The market does not hold this run's minutes yet. " : `${r.error?.code ?? "Failed"}: `}</span>{r.error?.message}
      <NextSteps steps={r.error?.next_actions} className="mt-2 text-left" />
    </Prompt>;
  }
  const { groups, inputs, replay, summary, equity } = r.result;
  const barsOf = (only ? [inputs[only]].filter(Boolean) : Object.values(inputs)).map((c) => c!.bars);
  const missing = barsOf.reduce((n, b) => n + b.missing_bars, 0), late = barsOf.reduce((n, b) => n + b.late_bars, 0);
  const early = barsOf.reduce((n, b) => n + b.early_bars, 0), unknown = barsOf.reduce((n, b) => n + b.unknown_bars, 0);
  const sideDown = barsOf.reduce((n, b) => n + b.side_down_bars, 0);
  const unlike = barsOf.reduce((n, b) => n + b.differing_bars, 0);
  const sentLate = barsOf.reduce((n, b) => n + b.published_late_bars, 0);
  const lateAggregate = barsOf.reduce((n, b) => n + b.late_aggregate_bars, 0);
  const barCounts = <span className="text-fg-faint">{plural(missing, "live bar")} missing, {late} late to the run, {early} early, {unlike} unlike the archive{lateAggregate ? `, ${plural(lateAggregate, "longer kline")} not with the source in time` : ""}{sentLate ? `, ${sentLate} sent late by Binance` : ""}{unknown ? `, ${unknown} with no Binance send time (reason unknown)` : ""}{sideDown ? `, ${sideDown} with no Binance send time (send-time stream down)` : ""}</span>;
  const fedCounts = (Object.keys(FED) as Fed[]).flatMap((kind) => {
    const shown = only ? inputs[only]?.[kind] : summary;
    if (!shown) return [];
    const counts = shown as Record<string, unknown>;
    const [gone, slow, other] = ["missing", "late", "differing"].map((what) => Number(counts[`${what}_${kind}`]));
    return gone || slow || other
      ? [<span key={kind} className="text-misses-fg">{FED[kind]}: {gone} missing, {slow} late, {other} unlike the archive</span>] : [];
  });
  // The account's equity, whichever contract is shown: a minute that differs for no known cause is a divergence.
  const unexplained = summary.equity_unexplained_minutes, firstUnexplained = equity.differences.find((d) => d.cause === "unexplained");
  const equityLine = unexplained > 0 && <p className="px-3 pb-2 text-dense tabular-nums text-fail-fg">
    <Dot tone="bg-fail" />{plural(unexplained, "equity minute")} {unexplained === 1 ? "differs" : "differ"} for no known cause
    {firstUnexplained && <span className="text-fg-muted">{" "}· first at {dateTime(utcInstant(firstUnexplained.minute), zone, "minute")}: paper {firstUnexplained.run}, replay {firstUnexplained.replay}</span>}
  </p>;
  const invalid = replay.status === "invalid" && <p className="px-3 pb-2 text-dense text-fail-fg">The replay is invalid: {replay.problems.map((p) => p.code ?? p.message).join(", ")}</p>;
  const prelim = r.result.data_source === "rest" && <p className="px-3 pt-2 text-dense text-misses-fg">Preliminary: {r.result.preliminary?.market_day ? `market ${marketThrough(r.result.preliminary.market_day)}, later minutes` : "every minute"} from Binance REST, not the archive. Replay again once the archive covers the run.</p>;
  if (!groups) return (
    <div className="flex flex-col">
      {prelim}
      <p className="flex flex-wrap gap-x-2 gap-y-1 px-3 py-2 text-dense tabular-nums text-fg-muted">
        <span className="text-fail-fg">The replay wrote no order events, so its orders cannot be compared</span>
        <span className="text-fg-faint">·</span>{barCounts}
        {fedCounts.map((item) => <Fragment key={item.key}><span className="text-fg-faint">·</span>{item}</Fragment>)}
      </p>
      {equityLine}
      {invalid}
    </div>
  );
  // Newest first, what differs above what is the same.
  const mine = (only ? groups.filter((g) => symbolOf(g.instrument) === only) : groups).slice().reverse();
  const refused = (g: Group) => g.orders.some((o) => o.refused_alone);
  const differ = mine.filter((g) => g.class !== "same" || refused(g)), same = mine.filter((g) => g.class === "same" && !refused(g));
  const count = (k: Group["class"]) => mine.filter((g) => g.class === k).length;
  const suspects = mine.filter((g) => g.look_ahead_suspect).length;
  const following = mine.filter((g) => g.cause === "consequence").length;
  const shown = differ.length || open ? [...differ, ...same] : differ;
  return (
    <div className="flex flex-col">
      {prelim}
      <p className="flex flex-wrap gap-x-2 gap-y-1 px-3 py-2 text-dense tabular-nums text-fg-muted">
        {[
          <span key="same"><span className="text-fg">{same.length}</span> of {plural(mine.length, "trade")} the same</span>,
          <Count key="differ" n={count("differs")} one="differs" many="differ" tone="text-misses-fg" />,
          <Count key="paper" n={count("run_only")} one="only on paper" many="only on paper" tone="text-misses-fg" />,
          <Count key="replay" n={count("replay_only")} one="only in the replay" many="only in the replay" tone="text-misses-fg" />,
          ...(mine.some(refused) ? [<Count key="refused" n={mine.filter(refused).length} one="with an order refused on one side" many="with an order refused on one side" tone="text-misses-fg" />] : []),
          <Count key="suspects" n={suspects} one="look-ahead suspect" tone="text-fail-fg" />,
          ...(following ? [<span key="following" className="text-fg-faint">{following} after an earlier difference</span>] : []),
          ...(mine.some((g) => g.by_hand) ? [<Count key="by-hand" n={mine.filter((g) => g.by_hand).length} one="to read by hand" many="to read by hand" tone="text-misses-fg" />] : []),
          <span key="bars">{barCounts}</span>,
          ...fedCounts,
        ].flatMap((item, i) => (i ? [<span key={`sep-${i}`} className="text-fg-faint">·</span>, item] : [item]))}
      </p>
      {equityLine}
      {invalid}
      {mine.length ? (
        <table className="w-full border-collapse text-dense tabular-nums">
          {shown.length > 0 && <thead><tr>
            {!only && <th className={`${HEAD} text-left`}>Contract</th>}<th className={`${HEAD} text-left`}>Order</th><th className={`${HEAD} text-left`}>Time</th>
            <th className={`${HEAD} text-right`}>Paper</th><th className={`${HEAD} text-right`}>Replay</th>
            <th className={`${HEAD} text-right`}>Delay</th><th className={`${HEAD} text-right`}>Price, bp</th><th className={`${HEAD} text-left`}>Result</th>
          </tr></thead>}
          <tbody>
            {shown.flatMap((g, k) => g.orders.map((row, i) => <Row key={`${k}-${row.run?.order ?? ""}-${row.replay?.order ?? ""}-${i}`} g={g} row={row} i={i} only={!!only} p={digits.get(symbolOf(g.instrument)) ?? { price: -1, size: -1 }} />))}
            {!differ.length && (
              <tr><td colSpan={only ? 7 : 8} className={`${CELL} bg-island-alt text-left text-fg-faint`}>
                <TextButton className="-ml-1 text-small" onClick={() => setOpen(!open)}>{open ? "Hide the matching trades" : `Show the ${plural(same.length, "matching trade")}`}</TextButton>
              </td></tr>
            )}
          </tbody>
        </table>
      ) : <p className="px-3 py-3 text-dense text-fg-faint">Neither side sent an order{only ? ` on ${only}` : ""}</p>}
    </div>
  );
}

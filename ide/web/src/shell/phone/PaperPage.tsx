import { useEffect, useMemo } from "react";
import { PhonePage } from "../../ui/PhoneBar";
import { Skeleton } from "../../ui/Missing";
import { Amount, Change, Contract, EntryMark, heldAside, PhoneHeading, PhoneTable, Unknown } from "../../ui/PhoneParts";
import { Contracts } from "../../ui/Contracts";
import { Side } from "../../ui/Position";
import { health } from "../../widgets/runs/RunTile";
import { useNow } from "../../ui/hooks/useNow";
import { lineOf } from "../../lib/lines";
import { runKey, type PaperRun } from "../../lib/paperApi";
import { placeOf } from "../../lib/place";
import { fixed, signed } from "../../lib/format";
import { precisions } from "../../lib/journal";
import { orders, ordersText, priceText, quantityText } from "../../model/events";
import { follow, useStream, type Stream } from "../../state/paperStream";
import { paperEquity, paperHeld, paperIssues, paperUnknown } from "../../model/runSnapshot";
import { useAtom } from "../../state/atom";
import { awayText, machines } from "../../state/machines";
import { runService, useListingAt, usePaperService } from "../../state/paper";
import { closeRun } from "../../state/phone";
import { useResearchLines } from "../../state/researchLines";
import { DAY_MS } from "../../lib/time";
import { useTimeZone } from "../../state/timeZone";
import { pnlClass, textClass } from "../../theme/roles";
import { ANNUAL_DAYS, annualized, drawdownNow } from "../../model/account";
import { Board, type Facts } from "../../widgets/detail/ReadingsBoard";
import { EquityLine } from "../../widgets/phone/EquityLine";
import { clock, keep, since, Version } from "./RunCards";

const SHOWN = 20;  // the latest orders a phone lists; every one is on the desktop
import { PhoneTop } from "./PhoneTop";

/** When a paper run started and, once sealed, stopped, in ms: a sealed run's listing has no readings, its seal has both. */
const ms = (ns: number | null | undefined) => (ns != null ? ns / 1e6 : null), span = (run: PaperRun) => ({ start: ms(run.readings?.started_ns ?? run.seal?.started_ns), stop: ms(run.seal?.stopped_ns) });
/** The desktop's readings card for a paper run, from its listing: the max drawdown (now: on the whole path its stream
 *  sends, as the listing's outline of it can miss the peak), the return (by its stop, once sealed) and the annual return once it has run 30 days. */
function facts(run: PaperRun, s: Stream | null, now: number): Facts {
  const money = paperEquity(run), { start, stop } = span(run), end = stop ?? now;
  const days = start === null ? 0 : (end - start) / DAY_MS;
  return {
    basis: "Measured on the account's minute snapshots", mdd: run.readings?.max_drawdown ?? run.max_drawdown,
    annual: annualized(money.ret, days), short: days < ANNUAL_DAYS ? days : undefined,
    account: { ret: money.ret, dd: s?.readings ? drawdownNow(money.starting, s.readings.equity) : null, ended: stop !== null, stale: !s?.readings && !s?.loaded },
  };
}

/** A paper run's page: its equity and health, its line against the start, the readings card, what it holds and the
 *  orders it placed, filled or not, from its stream (with its first contract's bars, the lightest a stream sends),
 *  followed while the page is open. */
export function PaperPage({ id }: { id: string }) {
  const place = placeOf(id).machine, listing = useListingAt(place), all = useAtom(machines), own = usePaperService(), lines = useResearchLines().lines, zone = useTimeZone(), now = useNow(30_000);
  const run = listing?.runs.find((r) => runKey(r) === id) ?? null, service = runService(run, own), first = run?.symbols[0] ?? null;
  useEffect(() => { follow(first ? id : null, first); return () => follow(null, null); }, [id, first]);
  const stream = useStream(), s = stream?.key === id ? stream : null;
  const placed = useMemo(() => orders(s?.lines ?? []), [s?.lines]), digits = useMemo(() => precisions(s?.lines ?? []), [s?.lines]);
  const money = run ? paperEquity(run) : null;
  const levels = useMemo(() => (money ? [{ value: money.starting, title: "Start" }] : []), [money?.starting]);
  const back = { label: "Runs", onClick: closeRun };
  if (!run || !money) {
    if (listing || (place && all && !all.some((m) => m.name === place))) return <><PhoneTop back={back} aside={`Paper ${id}`} /><p className="p-4 text-dense text-fg-faint">This paper run is not listed.</p></>;
    const away = place ? all?.find((m) => m.name === place)?.paper.error : null;
    if (away || (!place && service === "offline")) return <><PhoneTop back={back} aside={`Paper ${id}`} /><p className="p-4 text-dense text-fg-faint">{away ? `${place} ${awayText(away)}` : "Paper is not answering"}. This run shows once it does.</p></>;
    return (
      <>
        <PhoneTop back={back} aside={`Paper ${id}`} />
        <PhonePage>
          <div className="space-y-2 px-3 pt-3"><Skeleton className="w-40" /><Skeleton className="w-52" /><Skeleton className="w-32" /></div>
          <div className="px-3 pt-3 text-dense">
            <Board f={{ basis: "Measured on the account's minute snapshots", mdd: null, annual: null, reading: true,
                        account: { ret: null, dd: null, ended: false, stale: true } }} />
          </div>
        </PhonePage>
      </>
    );
  }
  const h = health(run, now, zone), held = paperHeld(run), issues = paperIssues(run), line = run.candidate ? lineOf(lines, run.candidate) : null;
  // A contract's prices at its instrument's decimals, as the journal's bars and orders print them; as many as a price needs until it is read.
  const places = (symbol: string) => digits.get(symbol)?.price ?? -1;
  const bar = run.readings?.last_bar_ns != null ? run.readings.last_bar_ns / 1e6 : null, { start, stop } = span(run);
  return (
    <>
      <PhoneTop back={back} aside={`Paper ${id}`} line={line?.name ?? null} />
      <PhonePage>
        <div className="space-y-1 px-3 pt-3">
          <p className="flex min-w-0 items-baseline gap-2 text-dense"><Version name={run.candidate} /><span className={`shrink-0 ${textClass(h.tone)}`}>{h.text}</span></p>
          <p className="text-small text-fg-faint"><Contracts symbols={run.symbols} /> · Sandbox fills{start !== null && ` · since ${since(start, zone, now)}`}</p>
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-1"><Amount value={money.equity} /><Change ratio={money.ret} /></p>
          <p className="text-small">
            {issues.map((i, k) => <span key={i.text} className={textClass(i.tone)}>{k ? " · " : ""}{i.text}</span>)}
            <span className="text-fg-faint">{issues.length ? " · " : ""}{keep(bar !== null ? `last bar ${clock(bar, zone)}` : stop !== null ? `stopped ${since(stop, zone, now)}` : "no bar yet")}</span>
          </p>
        </div>
        {money.points.length > 1 && <div className="px-3 pt-3"><EquityLine points={money.points} levels={levels} places={0} /></div>}
        <div className="px-3 pt-3 text-dense">
          <Board phone f={facts(run, s, now)} />
        </div>
        <PhoneHeading title={held.length === 1 ? "Position" : "Positions"} aside={heldAside(held, false, paperUnknown(run) && <Unknown />, places(held[0]?.symbol ?? ""))} />
        {held.length > 0 && <PhoneTable head={["Contract", "Side", "Qty", held.length > 1 ? "Entry / Mark" : "Entry", "P&L"]} rows={held.map((p) => [
          <Contract symbol={p.symbol} />, <Side long={p.long} />, fixed(p.qty), <EntryMark held={p} several={held.length > 1} places={places(p.symbol)} />,
          <span className={pnlClass(p.pnl, 2)}>{signed(p.pnl)}</span>])} />}
        <PhoneHeading title="Orders" aside={s?.loaded ? (placed.length ? ordersText(placed) : "None yet") : <Skeleton className="w-24" />} />
        {placed.length > 0 && <PhoneTable head={["Contract", "Side", "Price", "State"]} rows={placed.slice(0, SHOWN).map((o) => {
          const d = digits.get(o.symbol) ?? { price: -1, size: -1 }, state = !o.done && s?.seal ? "Open at stop" : o.state;
          return [
            <>{o.symbol}<span className="block text-small font-normal text-fg-muted">{since(o.placed, zone, now)}</span></>,
            <Side long={o.buy} word={o.buy === null ? undefined : o.buy ? "Buy" : "Sell"} />,
            <>{priceText(o, d) ?? o.type.toLowerCase()}<span className="block text-small text-fg-muted">{priceText(o, d) === null ? "" : `${o.type.toLowerCase()} · `}{quantityText(o, d)}</span></>,
            <><span className={o.failed ? "text-fail-fg" : o.state === "Filled" ? "" : "text-fg-muted"}>{state}</span><span className="block text-small text-fg-muted">{since(o.at, zone, now)}</span></>,
          ];
        })} />}
        {placed.length > SHOWN && <p className="px-3 pt-2 text-small text-fg-faint">The latest {SHOWN} of {placed.length} orders.</p>}
        <p className="px-3 pb-4 pt-2 text-small text-fg-faint">Orders past the last {SHOWN}, charts, trades, events and Stop and seal are on the desktop.</p>
      </PhonePage>
    </>
  );
}

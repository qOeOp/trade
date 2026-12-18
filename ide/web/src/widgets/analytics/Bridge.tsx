// The Profit and loss card in Details (detail/StagePerformance.tsx): what moved equity since the start (model/bridge.ts).
// The closed trades come first, each contract's wins and losses before fees with bars to the largest of them, the
// top TOP of each and the rest, two or more, in one row until Show all; then the bridge from the gross to the net on its own
// scale, and the return and the fees' share under it.
import { useState } from "react";
import { baseAsset, fixed } from "../../lib/paperApi";
import { MISSING } from "../../lib/format";
import type { Account } from "../../model/account";
import type { Bridge, Kind, Step } from "../../model/bridge";
import { pnlClass } from "../../theme/roles";
import { CoinLogo } from "../../ui/CoinLogo";
import { TextButton } from "../../ui/TextButton";
import { Tip } from "../../ui/Tip";
import { signed } from "../../lib/paperApi";

// What a step is.
const NOTE: Record<Kind, (up: boolean) => string> = {
  win: () => "winning trades before fees",
  loss: () => "losing trades before fees",
  other: () => "Realized without a closed trade",
  funding: (up) => (up ? "Funding received" : "Funding paid"),
  open: (up) => (up ? "Open positions in profit" : "Open positions at a loss"),
  fees: () => "Fees on every fill",
};

/** A row: its name after its contract's coin logo, what it is and its full amount on hover, its amount, and its bar
 *  from `from` to `to` on its group's scale (`at` gives a place, 0 to 1), none for a row that sums others. Trades and
 *  the net take the profit or loss colour, the gross and the other steps the neutral bar. An end on zero is square,
 *  where a bar meets the zero line (or, without one, lines up with the bars beside it); a free end is round. */
type Row = { name: string; coin?: string; note: string; from: number; to: number; value: number; tone: "up" | "down" | "bar"; total?: boolean; bar?: false };
/** How many contracts' wins, and how many contracts' losses, show before Show all: the largest. */
const TOP = 5;
const BAR = { up: "bg-pnl-up", down: "bg-pnl-down", bar: "bg-bar" } as const;
// The amount column and the gap between columns, in px; the name column is as wide as the longest name
// (Supply is monospaced: CHAR px a character at text-dense), from 40 to 120px, after a LOGO slot and
// LOGO_GAP when any row has a contract, so every name starts in one column whether its logo loads or not.
const VALUE = 84, GAP = 8, CHAR = 7.5, LOGO = 14, LOGO_GAP = 6;

function Line({ r, at, dp, name, logos }: { r: Row; at: (x: number) => number; dp: number; name: number; logos: boolean }) {
  const lo = at(Math.min(r.from, r.to)), hi = at(Math.max(r.from, r.to)), value = r.value;
  const zero = (x: number) => Math.abs(x) < 1e-9, ends = zero(Math.min(r.from, r.to)) ? "rounded-r-full" : zero(Math.max(r.from, r.to)) ? "rounded-l-full" : "rounded-full";
  return (
    <Tip content={<span className="tabular-nums">{r.note} <span className="text-fg-muted">{signed(value)} USDT</span></span>}>
      <div className="grid h-5.5 items-center tabular-nums" style={{ gap: GAP, gridTemplateColumns: `${name}px minmax(0,1fr) ${VALUE}px` }}>
        <span className="flex min-w-0 items-center" style={{ gap: LOGO_GAP }}>
          {logos && <span className="flex shrink-0" style={{ width: LOGO }}>{r.coin && <CoinLogo coin={r.coin} />}</span>}
          <span className={`truncate ${r.total ? "text-fg" : "text-fg-muted"} ${r.name === "Net" ? "font-semibold" : ""}`}>{r.name}</span>
        </span>
        <span className="relative h-1">
          {r.bar !== false && <i className={`glide absolute inset-y-0 ${ends} ${BAR[r.tone]}`} style={{ left: `${lo * 100}%`, width: `max(3px, ${(hi - lo) * 100}%)` }} />}
        </span>
        <span className={`text-right ${pnlClass(value, dp)} ${r.name === "Net" ? "font-semibold" : ""}`}>{signed(value, dp)}</span>
      </div>
    </Tip>
  );
}

/** The run's closed trades and bridge: each contract's wins, then its losses, before fees, the largest TOP of each
 *  (the rest summed in one row until Show all) and Other, their bars from one edge to the largest of them, so a
 *  contract reads against the others and not against the gross; then the gross and the net from zero and each cost
 *  from where the last left equity, on their own linear scale with a zero line when equity went below the start;
 *  under it the return and the equity, and the share of the gross the fees took. */
export function PnlBridge({ a, b }: { a: Account; b: Bridge }) {
  const [all, setAll] = useState(false);
  const words = (kind: "win" | "loss") => (kind === "win" ? "wins" : "losses"), tone = (kind: "win" | "loss") => (kind === "win" ? "up" : "down");
  const contract = (s: Step & { kind: "win" | "loss" }): Row => ({
    name: `${baseAsset(s.name)} ${words(s.kind)}`, coin: s.name, note: `${s.name} ${NOTE[s.kind](s.value > 0)}`,
    from: 0, to: Math.abs(s.value), value: s.value, tone: tone(s.kind),
  });
  const group = (kind: "win" | "loss") => {
    const list = b.trades.filter((s): s is Step & { kind: typeof kind } => s.kind === kind).sort((x, y) => Math.abs(y.value) - Math.abs(x.value));
    const cut = all || list.length <= TOP + 1 ? list.length : TOP, rest = list.slice(cut), rows = list.slice(0, cut).map(contract);
    const sum = rest.reduce((t, s) => t + s.value, 0);
    if (rest.length) rows.push({ name: `${rest.length} more ${words(kind)}`, note: `${rest.length} more contracts' ${NOTE[kind](sum > 0)}`, from: 0, to: Math.abs(sum), value: sum, tone: tone(kind), bar: false });
    return { rows, folded: rest.length, n: list.length };
  };
  const wins = group("win"), losses = group("loss");
  const others = b.trades.filter((s) => s.kind === "other").map((s): Row => ({ name: s.name, note: NOTE.other(s.value > 0), from: 0, to: Math.abs(s.value), value: s.value, tone: "bar" }));
  const trades = [...wins.rows, ...losses.rows, ...others], largest = Math.max(0, ...trades.filter((r) => r.bar !== false).map((r) => r.to));
  const toLargest = (x: number) => (largest > 0 ? x / largest : 0), foldable = wins.n > TOP + 1 || losses.n > TOP + 1;
  let run = b.gross;
  const toNet = b.costs.map((s): Row => { const r: Row = { name: s.name, note: NOTE[s.kind](s.value > 0), from: run, to: run + s.value, value: s.value, tone: "bar" }; run += s.value; return r; });
  const sign = (x: number) => (x < 0 ? "down" : "up");
  const gross: Row = { name: "Gross", note: "Closed trades before fees", from: 0, to: b.gross, value: b.gross, tone: "bar", total: true };
  const net: Row = { name: "Net", note: "Equity now less the starting balance", from: 0, to: b.net, value: b.net, tone: sign(b.net), total: true };
  const sums = [gross, ...toNet, net], ends = sums.flatMap((r) => [r.from, r.to]);
  const lo = Math.min(0, ...ends), hi = Math.max(0, ...ends), at = (x: number) => (hi > lo ? (x - lo) / (hi - lo) : 0);
  const steps = [...b.trades, ...b.costs], rows = [...trades, ...sums];
  const fees = a.fees ?? 0, share = b.gross > 0 && fees > 0 ? `fees took ${Math.round((fees / b.gross) * 100)}%` : null;
  // The return to two places in percent; its arrow and colour read that figure, so 0.00% has neither (#3954).
  const pc = a.ret === null ? null : +(a.ret * 100).toFixed(2) || 0;
  const ret = pc === null ? MISSING : `${pc > 0 ? "↑" : pc < 0 ? "↓" : ""}${Math.abs(pc).toFixed(2)}%`;
  const rule = <i className="my-1 h-px bg-line" />, logos = rows.some((r) => r.coin);
  const name = Math.min(120, Math.max(40, Math.ceil(Math.max(...rows.map((r) => r.name.length)) * CHAR))) + (logos ? LOGO + LOGO_GAP : 0);
  const line = (scale: (x: number) => number) => (r: Row) => <Line key={`${r.coin ?? ""} ${r.name}`} r={r} at={scale} dp={b.dp} name={name} logos={logos} />;
  return (
    <div className="flex flex-col gap-1 text-dense">
      <div role="group" aria-label={`Profit and loss since the start: ${[...steps.map((s) => `${s.kind === "win" || s.kind === "loss" ? `${s.name} ${words(s.kind)}` : s.name} ${signed(s.value)}`), `Gross ${signed(b.gross)}`, `Net ${signed(b.net)}`].join(", ")}`} className="flex flex-col">
        {trades.length > 0 && <>
          {trades.map(line(toLargest))}
          {foldable && <TextButton className="self-start" onClick={() => setAll(!all)}>{all ? "Show less" : `Show all ${wins.n + losses.n} contract rows`}</TextButton>}
          {rule}
        </>}
        <div className="relative flex flex-col">
          {lo < 0 && <i className="absolute inset-y-0 w-px bg-line-strong" style={{ left: `calc(${name + GAP}px + (100% - ${name + VALUE + 2 * GAP}px) * ${at(0)})` }} />}
          {line(at)(gross)}
          {toNet.map(line(at))}
          {rule}
          {line(at)(net)}
        </div>
      </div>
      <div className="flex justify-between gap-2 border-t border-line pt-1.5 text-small text-fg-faint tabular-nums">
        <span className="truncate"><span className={`font-semibold ${pnlClass(pc)}`}>{ret}</span> {fixed(a.equity, 2) ?? MISSING} USDT</span>
        {share && <span className="shrink-0">{share}</span>}
      </div>
    </div>
  );
}

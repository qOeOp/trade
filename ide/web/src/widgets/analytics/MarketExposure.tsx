import { Fragment, type ReactNode } from "react";
import { change, MISSING, pct, signedPct, fixed, signed } from "../../lib/format";
import type { MarketExposure as ExposureRow, PeriodBreakdown } from "../../model/backtest";
import { pnlClass } from "../../theme/roles";
import { Section } from "../../ui/Section";
import { Tip } from "../../ui/Tip";

/** The P&L colour of a fraction printed in percent to `digits` places: zero's colour when the text reads zero. */
const pctClass = (v: number | null, digits: number) => pnlClass(v === null ? null : v * 100, digits);

/** A column heading, with its explanation on hover when it has one. */
function Head({ tip, right = false, children }: { tip?: string; right?: boolean; children: ReactNode }) {
  const label = <span className={`${right ? "text-right " : ""}text-small text-fg-faint`}>{children}</span>;
  return tip ? <Tip content={tip}>{label}</Tip> : label;
}

const dailyAlpha = (alpha: number | null) => (alpha === null ? MISSING : `${change(alpha * 100, 3)}/d`);

/** One benchmark's return split bar: when Alpha and Beta share the same sign, a stacked proportional bar;
 *  when they pull in opposite directions, a zero-centred bar showing Beta vs Alpha around 0. Alpha is drawn
 *  without a gain or loss colour: the report sets no significance level for it. */
function SplitBar({ betaReturn, alphaReturn }: { betaReturn: number | null; alphaReturn: number | null }) {
  if (betaReturn === null || alphaReturn === null) return null;
  const bAbs = Math.abs(betaReturn), aAbs = Math.abs(alphaReturn), span = bAbs + aAbs;
  if (span <= 0) return null;
  const sameSign = (betaReturn >= 0 && alphaReturn >= 0) || (betaReturn <= 0 && alphaReturn <= 0);
  if (sameSign) {
    const aPct = Math.round((aAbs / span) * 100), bPct = 100 - aPct;
    return (
      <div className="flex flex-col gap-1">
        <div className="flex h-1 overflow-hidden rounded-full bg-pressed">
          <div className="bg-fg-muted opacity-55 transition-[width] duration-150" style={{ width: `${bPct}%` }} />
          <div className="bg-fg transition-[width] duration-150" style={{ width: `${aPct}%` }} />
        </div>
        <div className="flex justify-between text-small text-fg-faint tabular-nums">
          <span>Beta {bPct}%</span>
          <span>Alpha {aPct}%</span>
        </div>
      </div>
    );
  }
  const maxSide = Math.max(bAbs, aAbs), bHalf = Math.round((bAbs / maxSide) * 50), aHalf = Math.round((aAbs / maxSide) * 50);
  return (
    <div className="flex flex-col gap-1">
      <div className="relative h-1 overflow-hidden rounded-full bg-pressed">
        <span className="absolute inset-y-0 left-1/2 w-px bg-line-strong" />
        <div className="absolute inset-y-0 bg-fg-muted opacity-55"
             style={betaReturn >= 0 ? { left: "50%", width: `${bHalf}%` } : { right: "50%", width: `${bHalf}%` }} />
        <div className="absolute inset-y-0 bg-fg"
             style={alphaReturn >= 0 ? { left: "50%", width: `${aHalf}%` } : { right: "50%", width: `${aHalf}%` }} />
      </div>
      <div className="flex justify-between text-small text-fg-faint tabular-nums">
        <span>Beta {signedPct(betaReturn, 1)}</span>
        <span>Alpha {signedPct(alphaReturn, 1)}</span>
      </div>
    </div>
  );
}

/** A sealed research run's Alpha vs Beta return decomposition (`market_exposure` slice): Dimson (one-day lag)
 *  regression against the equal-weight crypto basket and BTC, showing Beta, the fitted days' simple-return
 *  sums the report gives, daily Alpha and its t-value (Alpha over its Newey-West standard error). The report
 *  sets no significance level, so Alpha takes no gain or loss colour and its t-value is shown beside it. */
export function MarketExposure({ rows }: { rows: readonly ExposureRow[] }) {
  if (!rows.length) return null;
  const primary = rows[0]!;
  // With no value of either, why: the report's own reason, in the card's place.
  if (rows.every((r) => r.beta === null && r.alpha === null)) return (
    <Section title="Alpha and beta"><p className="text-dense text-fg-muted">{primary.note ?? "The report gives no alpha or beta."}</p></Section>
  );
  return (
    <Section title="Alpha and beta" aside={primary.days ? `${primary.days} fitted days, Dimson 1d lag` : "Dimson 1d lag"}>
      <div className="flex flex-col gap-2">
        <SplitBar betaReturn={primary.betaReturn} alphaReturn={primary.alphaReturn} />
        <div className="grid grid-cols-[minmax(0,1fr)_repeat(5,auto)] items-baseline gap-x-2 gap-y-1 text-dense tabular-nums">
          <span />
          <Head tip="Dimson (1979) market slope b0 + b1 (same-day plus prior-day benchmark return)" right>Beta</Head>
          <Head tip="Cumulative simple return explained by passive benchmark movement over the fitted days" right>Beta ret</Head>
          <Head tip="Cumulative simple excess return (intercept × fitted days) over the fitted days" right>Alpha ret</Head>
          <Head tip="Daily intercept from the Dimson regression (Newey-West automatic-bandwidth standard error in tooltip)" right>Alpha/d</Head>
          <Head tip="Daily Alpha over its Newey-West standard error; the report sets no significance level" right>t</Head>
          {rows.map((r) => {
            const t = r.alpha !== null && r.alphaSe !== null && r.alphaSe > 0 ? r.alpha / r.alphaSe : null;
            return (
              <Fragment key={r.benchmark}>
                <span className="truncate text-fg-muted" title={r.note ?? undefined}>{r.label}</span>
                <span className="text-right text-fg">{r.beta === null ? MISSING : r.beta.toFixed(2)}</span>
                <span className={`text-right ${pctClass(r.betaReturn, 1)}`}>{signedPct(r.betaReturn, 1)}</span>
                <span className="text-right font-medium text-fg">{signedPct(r.alphaReturn, 1)}</span>
                <span className="text-right text-fg"
                      title={r.alphaSe !== null ? `SE ${(r.alphaSe * 100).toFixed(3)}%/d` : undefined}>{dailyAlpha(r.alpha)}</span>
                <span className="text-right text-fg-muted">{t === null ? MISSING : t.toFixed(2)}</span>
              </Fragment>
            );
          })}
        </div>
      </div>
    </Section>
  );
}

type Value = readonly [look: string, text: ReactNode];
/** One part or reading: its name, what it is when that needs saying, and its values. */
type Row = readonly [name: ReactNode, tip: string | null, ...values: Value[]];

const plain = (text: ReactNode): Value => ["text-fg", text], muted = (text: ReactNode): Value => ["text-fg-muted", text];
const gain = (v: number | null): Value => [pctClass(v, 1), signedPct(v, 1)], total = (v: number | null): Value => [`font-medium ${pctClass(v, 1)}`, signedPct(v, 1)];

/** One breakdown: a line per row the report gives (false: it does not), its name first and each value in its own look,
 *  under a heading per column when it has `heads`; with headings and no row, nothing. */
function Breakdown({ columns, heads = [], rows }: { columns: string; heads?: readonly (readonly [name: string, tip?: string])[]; rows: readonly (Row | false)[] }) {
  if (heads.length && !rows.length) return null;
  return (
    <div className={`grid ${columns} items-baseline gap-x-3 gap-y-1`}>
      {heads.map(([name, tip], i) => <Head key={name} tip={tip} right={i > 0}>{name}</Head>)}
      {rows.map((row, r) => {
        if (!row) return null;
        const [name, tip, ...values] = row;
        return (
          <Fragment key={r}>
            <Tip content={tip}><span className="text-fg-muted">{name}</span></Tip>
            {values.map(([look, text], i) => <span key={i} className={`text-right ${look}`}>{text}</span>)}
          </Fragment>
        );
      })}
    </div>
  );
}

/** Time and market-state decomposition from the report (`by_regime`, `by_period`, `capital_scaled`, `dev_years`,
 *  `dev_quarters`, `closed_by_year`): performance across high/low basket volatility days, development years and quarters, closed cycles by
 *  close year, month consistency, outlier-day dependence and exposure timing. The timing term takes no gain or
 *  loss colour: its sign alone does not identify sizing skill (`MEASURE_NOTES`). */
export function PeriodsAndRegimes({ p }: { p: PeriodBreakdown }) {
  return (
    <Section title="Periods and regimes" aside="by market state and date">
      <div className="flex flex-col gap-3 text-dense tabular-nums">
        <Breakdown columns="grid-cols-[minmax(0,1fr)_repeat(3,auto)]" heads={[["Volatility regime"], ["Days"], ["Daily"], ["Total"]]}
          rows={p.regimes.map((g) => [g.label, null, muted(g.days), [pctClass(g.dailyReturn, 3), dailyAlpha(g.dailyReturn)], total(g.totalReturn)])} />
        <Breakdown columns="grid-cols-[minmax(0,1fr)_auto_auto]" heads={[
          ["Development year", "The development window cut at the trade start's anniversaries (UTC), each year's compound return; a last part year when the window ends between two"],
          ["Return"],
          ["Drawdown", "Each year's sealed maximum drawdown of the bar-close MARK equity; the run is continuous, so a year's drawdown may fall from an earlier year's peak"],
        ]} rows={p.devYears.map((y) => [`${y.start} – ${y.end}`, null, total(y.ret), muted(pct(y.drawdown))])} />
        <Breakdown columns="grid-cols-[minmax(0,1fr)_auto]" heads={[
          ["Development quarter", "A window under two years cut every three months from the trade start (UTC), each quarter's compound return; a last part quarter when the window ends between two"],
          ["Return"],
        ]} rows={p.devQuarters.map((q) => [<>{q.start} – {q.end}{q.partial && <span className="text-fg-faint"> (part)</span>}</>, null, total(q.ret)])} />
        <Breakdown columns="grid-cols-[minmax(0,1fr)_repeat(4,auto)]"
          heads={[["Close year", "Closed cycles by the UTC calendar year of their close"], ["Closed"], ["Price P&L"], ["Fees"], ["Funding"]]}
          rows={p.closedYears.map((y) => [y.year, null, muted(y.closed), [`font-medium ${pnlClass(y.price, 0)}`, signed(y.price, 0)], muted(fixed(y.fees, 2) ?? MISSING), muted(signed(y.funding, 2))])} />
        <Breakdown columns="grid-cols-[minmax(0,1fr)_auto]" rows={[
          p.monthsWonShare !== null && [`Positive months${p.monthsCount ? ` (${p.monthsCount})` : ""}`, null, plain(pct(p.monthsWonShare))],
          p.residualAfterTop5Days !== null && ["Ex top 5 days", "Compounded return left after removing up to five daily log returns in the direction of their total: the largest when the total is positive or zero, the smallest when it is negative", gain(Math.expm1(p.residualAfterTop5Days))],
          p.exBestYearAnnual !== null && ["Ex best year (annualized)", "The window's annual return over its days without the best whole development year", gain(p.exBestYearAnnual)],
          p.worstQuarter !== null && ["Worst whole quarter", "The lowest return of a whole development quarter; a part quarter is left out", gain(p.worstQuarter)],
          p.exBestQuarterAnnual !== null && ["Ex best quarter (annualized)", "The window's annual return over its days without the best whole development quarter", gain(p.exBestQuarterAnnual)],
          (p.upMonthNotional !== null || p.downMonthNotional !== null) && ["Notional (up / down mo)", "Mean daily gross notional in months where the equal-weight basket rose vs fell",
            plain(`${fixed(p.upMonthNotional, 0) ?? MISSING} / ${fixed(p.downMonthNotional, 0) ?? MISSING}`)],
          (p.levelTerm !== null || p.timingTerm !== null) && ["Scale (level / timing)", "Exposed P&L split into mean-notional level term vs daily notional-sizing timing covariance", plain(`${signed(p.levelTerm, 0)} / ${signed(p.timingTerm, 0)}`)],
        ]} />
      </div>
    </Section>
  );
}

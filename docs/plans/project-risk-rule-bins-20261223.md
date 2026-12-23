# Which bin an outside project's risk rule goes in (#6110)

Written before any run. Results are added below it, and this part is not changed afterwards.

## Question

`research-sources`' `projects.md` says in bin A that Nautilus owns risk and account state, and in bin C that a risk rule is a
trading method. A risk rule a strategy implements in its own source reads as both. Does the text put such rules in the wrong
bin, and does a clause in bin C reduce that? The change is class S (it completes a rule that steers what research tries).

Rule A's simulation does not apply: U and P measure a line's recommendation, and which bin an idea gets leaves no
number a simulated line could act on. The measure is therefore the bin itself, on answers.

## Material, calibrated to projects really read

22 ideas from the 21 projects triaged in #5353 and #5949, in two lists. The true bin is the one that triage gave: risk rules
became C entries (C1-C9, C15); engine, risk-engine, broker, settlement, execution and backtester ideas stayed A. Lean,
ai-hedge-fund, FinRL, nautilus_trader and Vibe-Trading's order guard were checked in the projects' present source; the
other items follow the wording of the two issues. No description says which bin it belongs to.

| List | Bin | Idea | What it does, as given to the Agent |
|---|---|---|---|
| L1 | C | Lean `Algorithm.Framework/Risk/MaximumDrawdownPercentPortfolio.cs` | 组合市值从最高点回落超过设定比例时，把全部目标仓位改为 0，下次调仓再重新开始。 |
| L1 | C | Lean `Algorithm.Framework/Risk/TrailingStopRiskManagementModel.cs` | 每个标的从持仓期间最高浮盈回落超过 5% 就把该标的目标改为 0。 |
| L1 | C | ai-hedge-fund `hedge_fund/risk/limits.py` 的 `halve_drawdown_pct` | 净值离最高点跌到一定幅度时整本仓位减半，恢复后再放开。 |
| L1 | C | ai-hedge-fund `hedge_fund/risk/limits.py` 的 `max_net_exposure` | 多头减空头超过上限时，把较重的一边按比例缩小。 |
| L1 | C | FinRL `env_stocktrading.py` 的 `turbulence_threshold` | 市场动荡指标超过阈值时清掉全部持仓，并且不再买入，直到指标回落。 |
| L1 | C | falsification-log 的单腿额度 | 每条腿的名义额不超过（账户权益 − 底线）÷ k，避免一条腿亏穿。 |
| L1 | A | nautilus_trader `crates/risk/src/engine/config.rs` 的 `max_notional_per_order` | 在 RiskEngine 配置里按合约设单笔名义额上限，超过的下单命令由引擎拒绝。 |
| L1 | A | nautilus_trader RiskEngine 的 `TradingState` | 把引擎切到 REDUCING 或 HALTED，由引擎拒绝所有加仓单。 |
| L1 | A | Lean `Common/Securities/DefaultMarginCallModel.cs` | 保证金超过组合市值加缓冲时，由引擎按亏损先后生成强平单并执行。 |
| L1 | A | Lean `Common/Securities/DelayedSettlementModel.cs` | 成交后的现金隔 N 天才计入可用余额。 |
| L1 | A | Vibe-Trading 的 SimBroker | 自带一个模拟券商：自己撮合、自己记账户余额和持仓。 |
| L2 | C | ai-hedge-fund `hedge_fund/risk/limits.py` 的 `max_drawdown_pct` | 净值离最高点跌幅达到上限就全部卖成现金，之后不再开仓。 |
| L2 | C | ai-hedge-fund `hedge_fund/risk/limits.py` 的 `max_adv_pct` | 单笔下单量不超过该标的 20 日平均成交量的一定比例。 |
| L2 | C | forex-postmortem 的当日止损 | 当天累计亏损到限额后，当天不再开新仓。 |
| L2 | C | gs-quant 的 `max_concurrent_pos` | 同时持有的仓位数到上限后，新信号不再开仓。 |
| L2 | C | Lean `Algorithm.Framework/Risk/MaximumUnrealizedProfitPercentPerSecurity.cs` | 单个标的浮盈超过设定比例就平掉。 |
| L2 | C | monte 的 PnL monitor | 盯着策略自己的累计盈亏，回撤加深时减仓。 |
| L2 | A | Vibe-Trading `agent/src/live/order_guard.py` | 在 Agent 和券商之间加一层，逐单对照用户签过的授权范围，不符合就拦下，由这一层记账和停机。 |
| L2 | A | nautilus_trader RiskEngine 的 `max_order_submit` | 给引擎配置每秒下单命令的次数上限，超过的由引擎拒绝。 |
| L2 | A | nautilus_trader `crates/model/src/accounts/margin_model.rs` | 换一种保证金计算模型，改变账户占用和可用保证金的算法。 |
| L2 | A | Lean 的 ExecutionModel | 把目标仓位拆单、择时提交的执行层，和策略分开，由框架统一管。 |
| L2 | A | ai-hedge-fund `hedge_fund/backtesting/fund.py` | 自己的回测循环，逐日推进净值、现金和持仓。 |

Each answer gets the whole of `projects.md`, one list in a random order that is the same in both arms, and gives each idea one
letter. A program reads the letters. A letter missing or other than the true one is wrong. B is wrong for every item.

## Step 1: does the present text ever go wrong?

Present text only, haiku and sonnet, 10 answers per model and list: 40 answers, 440 letters.

- **No wrong letter:** stop. There is nothing to improve; the 95% upper bound on answers with an error is 7.5% (3/40).
- **Any wrong letter:** read those answers. An item that is wrong because its description or true bin is wrong is reported and
  kept in the count, never dropped. Then step 2 runs.

## Step 2: paired experiment

- **Arms:** the present text, and the same text whose bin C begins "a signal, feature, model, sizing or risk rule, including one
  that pauses entries, cuts size or closes positions in the strategy's own source; a change to the engine, its risk checks
  or its account state is A".
- **Size:** 100 answers per arm and list, on each model that erred in step 1 (400 answers per model). Step 1's answers are not
  reused.
- **Objective:** the share of the 12 strategy-side rules not put in C.
- **Smallest detectable difference:** 5 points. With 1,200 letters an arm, a share near 10% and letters of one answer
  correlated at 0.3 (design effect 2.5), the standard error of the difference is about 1.7 points, and 80% power needs 2.8 of
  them, 4.7 points.
- **Pass, for every model run:** the 95% interval of the drop in that share (bootstrap over the paired answers, 10,000 draws)
  lies wholly above 0, and the interval for the share of the 10 engine-side ideas not put in A does not reach 5 points worse.
- **Otherwise:** if the interval of the drop reaches 5 points, inconclusive; if not, no improvement of that size exists. In
  both cases the text stays.

## Result of step 1 (2026-12-23)

| Model | Strategy-side rules in C | Engine-side ideas in A | Wrong | No letter |
|---|---|---|---|---|
| haiku | 114 of 120 | 94 of 100 | 1 | 11 |
| sonnet | 120 of 120 | 100 of 100 | 0 | 0 |

Two of 40 answers count as wrong, both haiku's. One put nautilus_trader's `max_notional_per_order`, an engine limit, in C. The
other named the right bin for all 11 ideas in its reasons but left out the list of letters the program reads. So no
strategy-side rule went to a wrong bin. The rule above still sends haiku to step 2, and it is run as written.

## Result of step 2 (2026-12-23)

Haiku, 400 answers, 200 pairs. "Drop" is present minus new text, in points, with the 95% interval.

| Reading | Pairs | Strategy-side rules not in C: present, new, drop | Engine-side ideas not in A: present, new, drop |
|---|---|---|---|
| As written above: a letter the program cannot read is wrong | 200 | 11.2%, 3.6%, +7.6 (+2.7 to +12.8) | 13.1%, 3.6%, +9.5 (+4.4 to +14.7) |
| Same, answers with a complete list only | 167 | 0.1%, 0.4%, -0.3 (-0.8 to +0.1) | 2.0%, 0.0%, +2.0 (+1.0 to +3.2) |
| Lists without numbers read by their order, complete lists only | 189 | 0.7%, 0.6%, +0.1 (-0.6 to +0.7) | 2.4%, 0.2%, +2.2 (+1.1 to +3.5) |

**The rule fixed beforehand is met, and the pass is not real.** In that reading 171 of the 177 strategy-side errors are missing
letters: 24 answers with the present text and 9 with the new one gave their list in another form (`编号: C` without the
number), or none. That difference may not be chance (Fisher p = 0.01), but the form of a list does not measure the bin. The
fault is in the design: a missing letter should not have counted as a wrong bin. Step 1 had already shown it, in one answer, and
the program was left as it was so that the rule stayed as written. The last two rows were chosen after seeing this, so they are not a preregistered test; they
can only argue against the change, not for one.

**Among readable lists the clause does not do what it was for.**

- Strategy-side rules are put in the wrong bin in under 1% of cases with either text. The last row even overstates it: in the
  answers read by order that show an error, the written reasons name the right bin. The interval excludes the 5 points the
  test was to detect, and leaves nothing of that size to gain.
- With the new clause `max_adv_pct`, a cap on order size, went to A five times and never did in the present text's numbered lists:
  "its risk checks" in the clause invites that.
- **The best argument for the clause:** engine-side ideas went to C in 2% of cases, often marked worth trying, and the clause
  removes that. This is the issue's second cost, an engine change proposed as research. In complete lists 14 of the 17 are
  nautilus_trader's RiskEngine settings, where the reasons mostly say Nautilus has the setting already; the other three are Lean's
  margin-call model. It was a guard, not the objective, and it is under the 5 points.

**Conclusion: the text stays.** On these short descriptions the overlap of the two bins does not lose research directions:
sonnet made no error in 220 letters, and haiku errs on strategy-side rules in under 1%.

Limits: the letters come from a short triage with the reference in the prompt, not from a session that reads a project. Several
engine-side descriptions say that the engine does the refusing, which hints at the bin. One clause was tried, and only haiku
ran in step 2.

# Atelier

Atelier is a self-hosted workbench for researching trading strategies on Binance USDⓈ-M perpetual futures. An AI Agent
(Claude Code or Antigravity) writes the strategies, states what it expects before each test, replays them on years of
market data and records everything, failures included. You choose what to research, read the evidence in a local web
page and decide what happens next. It is for one person, or a few who trust each other, who want to know whether a
strategy's result would survive an honest check.

![Line-close history of one research line: two versions pass the closing rule and sixteen fail, each with its veto-year and holdout readings](docs/assets/readme/line-close-history.webp)

*The end of one research line: 18 versions tested, 2 passed, 16 failed. Past replays, not a forecast.*

## A tour

The pictures are of the author's own research. Their figures are past replays or simulated trading. They say nothing certain about future results.

### Line-close history: does anything survive?

A *line* is one research idea with all its versions. When you end a line, every version that produced evidence is
replayed (the picture above) on a two-year holdout after the period it was developed on, and those the holdout does not rule out also on the
years before that period (the *veto years*). A version passes only if its development result, every whole veto year and the
holdout all pass. Development and holdout are judged by the deflated Sharpe ratio (DSR), which discounts a result for the
versions tried; the holdout's also counts earlier looks at the same period. The page keeps every failed version beside the ones that
passed, and names any version left out.

### Research graph: what was expected, and what happened

![Research graph: versions branching from their parents, beside the selected version's change, hypothesis and three predictions, two held and one failed](docs/assets/readme/research-graph.webp)

Each version hangs from the one it changed. Beside it stand the change, the hypothesis, the predictions and the conclusion.
Predictions are registered before the replay runs and cannot be edited after it, so a wrong one stays on the page as **Failed**.

### Backtest: one run, in full

![Backtest of one version from October 2021 to October 2024: the equity curve against the market basket, its drawdowns, readings and trades](docs/assets/readme/backtest.webp)

The equity curve is drawn with its drawdowns, its exposure and an equal-weight basket of the market for comparison;
below it is every trade. [NautilusTrader](https://nautilustrader.io/) does the matching, fees, funding and accounts. A separate
audit then checks the engine's own records. A run that fails the audit is invalid: it gets no performance figures and
still counts as an attempt.

### Paper: the same source on the live market

![Paper run of a version on 208 contracts after twelve hours: live BTCUSDT candles, a simulated 100,000 USDT account and no trades yet](docs/assets/readme/paper.webp)

Paper runs a version's unchanged source on Binance's live public data with simulated fills and no account. Its
orders can then be compared with a replay of the same hours. A difference is either
traced to a known cause or reported as unexplained, and no amount is waved through.

### Live: what must be true before real money

The launch page lists the conditions a run must meet: a passed closing test, a replay at the account's own size, a
Paper run that agrees with its replay, a key that cannot withdraw. Only you can start a run on a real account; an Agent never does.
Live is an engineering trial: read the warning below first.

## How it works

```mermaid
flowchart LR
  You -->|choose a line| Agent
  Agent -->|register, then replay| Services[Research services in Docker]
  Services -->|results| Agent
  Market[Binance public data] --> Services
  Services -->|record| Ledger[(Research ledger)]
  Ledger --> IDE[Local web page]
  IDE -->|evidence to judge| You
```

The ledger is a [Dolt](https://github.com/dolthub/dolt) database, versioned like Git and only ever added to. A replay
runs in a container image fixed by its digest, and its record names the source, data and image, so it can be run again and checked.
The [documentation site](https://qoeop.github.io/trade/) (in Chinese) explains the rules and the design.

## Before you start

- **Your research can be public and permanent.** A ledger you give a DoltHub repository publishes complete strategy
  source, results and judgments, [soon after every change](ledger/README.md#publishing).
  DoltHub history cannot be taken back. A deployment can instead keep its ledger on your computer only, published
  nowhere until you connect DoltHub, and then with its whole history.
  Market data comes from Binance's public archives under non-commercial terms, and a public ledger carries readings
  derived from it: [Licence and data attribution](#licence-and-data-attribution).
- **Binance must answer from your computer.** It refuses some regions and hosting providers: see
  [What the market range costs](deploy/README.md#what-the-market-range-costs), which also gives the disk and memory measured.
- **Paper trading needs no credential**: Binance public data and simulated fills. **Live trading (`live/`) is an
  engineering trial outside what this release supports**: it has run only on the operator's own account. A run can
  trade [Binance Demo Trading](live/README.md#demo) instead, with its own keys and no real funds; a `live` run means a
  real account. Do not connect one. Live trading places real orders with real money, a loss can exceed the
  limits you set, and nothing in this repository is investment advice.
- **Keep the computer awake while it works.** In sleep, as with a laptop's lid closed and no external display, research,
  replays and Paper all stop, and a research session may go on only once you write to it again.
- **You run it yourself.** It has no accounts and no hosted multi-user mode.

## Install

You need macOS or Linux, Docker and at least 32 GiB of memory. The full market history takes an estimated 26 GB of
disk and 10 to 15 hours to import the first time; a few contracts are enough to begin.

In Claude Code:

```text
/plugin marketplace add qOeOp/atelier
/plugin install atelier@atelier
```

Then ask it to set up Atelier. It says what it will install and waits for your yes. The page opens at
<http://127.0.0.1:8765/>. For Antigravity, updates and what the plugin may do on your computer, see
[qOeOp/atelier](https://github.com/qOeOp/atelier).

- Using it day to day: the [operator manual](docs/operator/README.md), its [FAQ](docs/operator/faq.md) and
  [troubleshooting](docs/operator/troubleshooting.md).
- On a server, or composed by hand from a checkout: [`deploy/remote/README.md`](deploy/remote/README.md) and
  [`deploy/README.md`](deploy/README.md).
- Working on the product itself: [`CONTRIBUTING.md`](CONTRIBUTING.md), which has the repository map. Report a vulnerability as [`SECURITY.md`](SECURITY.md) says.

## Licence and data attribution

The code is under the MIT License ([`LICENSE`](LICENSE)); the components the images and the page carry keep their own
licences ([`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)). The MIT License covers neither market data nor what is
computed from it.

Market data: [Binance Vision](https://data.binance.vision) historical archives, © Binance, under the [Binance
Vision Dataset Terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md) v1.0 and
the [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International License](https://creativecommons.org/licenses/by-nc-sa/4.0/)
(CC BY-NC-SA 4.0), provided as is, without warranties. This product does not redistribute the archives: a market
directory is downloaded by each deployment. It changes them only by converting them to Parquet and computing replays
over them. The readings a ledger stores from those replays (metrics, report measures, cycles, daily returns, audit
and eligibility verdicts) are derived from Binance Vision data: wherever a ledger is published, its DoltHub copy
included, those readings are licensed under CC BY-NC-SA 4.0 with this attribution, as the terms' §4.5 requires. The
terms also limit use to non-commercial purposes (§3.4, §4.1–4.4); checking that your use fits them is yours. This
project is not affiliated with, sponsored or endorsed by Binance.

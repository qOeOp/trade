# R1 2d：`--leverage` 与合约条款比对（2026-11-11）

> 2026-12-26 精简；原文：[r1-2d-leverage-terms-20261111.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/r1-2d-leverage-terms-20261111.zh.md)

状态：已实施（`engine/config.py`、`engine/paper_terms.py`、`engine/live_venue.py`）。上接
[r1-runtime-contract](r1-runtime-contract-20261110.zh.md) 第 6 节（A9）。

用户决定（2026-11-11）："r1那些问题就按照他推荐的来就行"。

- **Q1 默认杠杆 3。** 入场上限是 3 倍权益，杠杆 1 时这种入场会因保证金不足被拒。
- **Q2 保证金率 1/1**（`bars`），原生杠杆 = `--leverage`，冻结 = 名义 / 杠杆，与 Binance 一致。原来三处都冻结"名义 × 0.1"，相当于 10 倍杠杆。
  不选"保留 0.1、原生杠杆 × 0.1"：存的值与 Binance 杠杆不同，是同一事实的两种写法，每个读者都要换算。
- **Q3 Live 条款比对**读只读挂载的市场目录，不用 Paper 上次运行记下的条款。

## rc7 的公式（实测）

挂单冻结 = 名义 × `margin_init` / 杠杆；成交后持仓冻结 = 名义 × `margin_maint` / 杠杆。`StandardMarginModel`（`quotes`）不看杠杆。

## Paper 的折算

rc7 的 Binance 加载器把两个比率都写成 0.1，Python `Cache` 没有 `add_instrument`，Sandbox 配置没有 `margin_model` 或按合约的比率，
所以 Paper 换不掉比率：Sandbox 的原生杠杆 = `--leverage` × 0.1（`LOADER_MARGIN`），冻结结果相同；存的仍是 Binance 杠杆。
加载的比率不是 0.1 时拒绝，不会悄悄按错的杠杆跑。
上游 [#5531](https://github.com/nautechsystems/nautilus_trader/issues/5531)、
[#5580](https://github.com/nautechsystems/nautilus_trader/pull/5580)、
[#4697](https://github.com/nautechsystems/nautilus_trader/issues/4697) 未进 rc7；修好并升级后去掉 `LOADER_MARGIN`。

## 其余规则

- Live 从不改交易所的杠杆（`futures_leverages` 传 `None`），只检查它等于声明值。
- 比对最小价位、数量步长、最小名义价值，按十进制比较。Nautilus 没有"与外部条款比对"的功能，这一步是本产品的信任边界。
- `replay reproduce` 总是传 `--leverage`：只在不等于默认值时传，默认值一改旧值就会漏传。

## 4. 新增保存字段审查（独立子代理，2026-11-11）

- 回放沿用 `effective_config.account.default_leverage`，不加键：不同杠杆就是不同配置。
- `paper_run.config.leverage`：接受，是操作者每次运行选的独立事实。封存时与 runner 实际值不等记 `LEVERAGE_MISMATCH`，运行无效。
- Live manifest `config.leverage`：接受（私有执行记录）。
- Paper `inputs/terms.json`：运行输入，不存；拒绝文字写出交易所的实际值，因为那个观察不会再现。

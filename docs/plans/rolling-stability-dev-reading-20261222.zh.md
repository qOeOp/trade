# 滚动 90 天稳定性作开发期读数：用账本留出期读数检验的预注册（2026-12-22）

状态：**FAIL，不改**。预注册在运行前写定并推送（提交 df1bb154d）。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 一行"Rolling 60/90-d stability and regime slices as the dev reading"（#5157）。只做实验，不改技能、产品代码或账本。

## 问题

开发期读数取"最差的整年夏普"，还是取"开发期内滚动 90 天夏普的最小值"，哪个更能选出、排出留出期表现好的候选？

## 数据（总体就是账本历史，不另做模拟）

- v0.4–v0.7 取自公开 DoltHub `vincent/trade-research` 浅克隆，v0.8 取自 `~/.local/share/trade/archive/20261222T021408Z-0f91368eeca8` 的备份在 /tmp 恢复的副本。只读。
- 单位：一个候选。开发期是该候选结束于 2024-10-01、跨度最长的 `history` 试验；留出期是 2024-10-01 至 2026-10-01 的 `history` 试验。两段都要是 `passed` 运行，日收益取 `run_return`。
- 只用至少有 5 个这样的候选的路线。

## 两种读数

- 现行：开发期按 365 天切块（最后一块至少 183 天），各块年化夏普的最小值。
- 新：开发期滚动 90 天（步长 5 天）年化夏普的最小值。只报告：滚动 60 天、整段开发期夏普。

## 目标与判定（运行前写定）

- **U（主判定）**：每条路线各按一种读数选出最高的候选，记它的留出期夏普 − 0.5。ΔU = 新 − 现行，对路线平均。
- **Δρ（辅判定）**：路线内读数与留出期夏普的 Spearman 相关，按候选数加权平均，新 − 现行。
- 95% 区间：按路线重抽的自助法 10,000 次，种子 5352。
- δ_U = 0.10（留出期夏普），δ_ρ = 0.15（#5352 这一行按 Fisher z 写的检测量级）。
- **PASS**：ΔU 与 Δρ 的区间下端都 > 0。
- **FAIL**：ΔU 上端 < δ_U 且 Δρ 上端 < δ_ρ（两种改进都被排除），或任一项上端 < −δ（证实损失）。
- 其他：**不定**。这时按实测的每线差值标准差算出检出 δ_U 所需的路线数（双侧 0.05、80%）。路线数超过账本已有的，就记为现有数据下无法判定。

## 功效（运行前估算）

v0.8 一代内候选留出期夏普的线内标准差约 0.5–1，路线层面一次选择的差值标准差估计 0.5–1。检出 0.10 需要 (2.80 × 0.75 / 0.10)² ≈ 440 条路线，账本只有十几条。所以预测 ΔU 判不出，要靠 Δρ（候选有数百个）。若 Δρ 也判不出，这一行按功效不可行记录，提议关闭。

## 执行

- 脚本 `roll.py`（下文全文），sha256 `7d99a91fdd4ad68661317a7c395d1cc4124accaca718191118397acf54848968`：`python roll.py DIR`。预注册前只做了语法检查。

## 结果：FAIL，不改

- 409 个候选、10 条路线（v0.4 三条、v0.5 三条、v0.8 四条）；v0.6、v0.7 没有一条线有 5 个以上同时具备两段读数的候选。
- **ΔU = −0.206 [−0.532, +0.078]**：上端 < δ_U = 0.10，改进被排除。
- **Δρ = −0.130 [−0.279, +0.023]**：上端 < δ_ρ = 0.15，改进被排除。路线内 Spearman：滚动 90 天最小值 0.209，最差整年 0.339。
- 只报告：滚动 60 天 0.150，整段开发期夏普 0.270。窗口越短，排序越差。
- 每线差值标准差 0.52；单凭 ΔU 检出 0.10 需要约 213 条路线。判定靠 Δρ，两个上端都低于 δ，所以是 FAIL，不是功效不足。
- 处置：开发期读数不改。#5352 这一行记为 FAIL。

## 脚本 roll.py

```python
"""#5352 row "Rolling 60/90-d stability as the dev reading": does the minimum rolling 90-day development Sharpe
pick and rank holdout (2024-10-01..2026-10-01) outcomes better than the worst development year?
Usage: python roll.py DIR  (DIR holds <gen>.trials.csv and <gen>.ret.csv read from the v0.4-v0.8 ledgers). Seed 5352."""
import sys, json, glob, os
import numpy as np, pandas as pd

D, SEED, B, DELTA_U, DELTA_R, MIN_C = sys.argv[1], 5352, 10000, 0.10, 0.15, 5
rng = np.random.default_rng(SEED)
sr = lambda x: x.mean() / x.std() * np.sqrt(365) if len(x) > 2 and x.std() > 0 else np.nan
rows = []
for f in sorted(glob.glob(os.path.join(D, '*.trials.csv'))):
    g = os.path.basename(f).split('.trials')[0]
    t = pd.read_csv(f); r = pd.read_csv(os.path.join(D, g + '.ret.csv')).sort_values(['trial_id', 'ts_event_ns'])
    ret = {k: v.native_return.to_numpy() for k, v in r.groupby('trial_id')}
    for (line, c), x in t.groupby(['line_id', 'c']):
        dev = x[x.e == '2024-10-01'].assign(span=lambda y: pd.to_datetime(y.e) - pd.to_datetime(y.s)).sort_values('span')
        ho = x[(x.s == '2024-10-01') & (x.e == '2026-10-01')]
        if dev.empty or ho.empty or dev.trial_id.iloc[-1] not in ret or ho.trial_id.iloc[0] not in ret:
            continue
        d = ret[dev.trial_id.iloc[-1]]
        years = [sr(d[i:i + 365]) for i in range(0, len(d) - 182, 365)]
        roll = lambda w: np.nanmin([sr(d[i:i + w]) for i in range(0, len(d) - w + 1, 5)]) if len(d) >= w else np.nan
        rows.append(dict(gen=g, line=f'{g}/{line}', worst_year=np.nanmin(years), roll90=roll(90), roll60=roll(60),
                         dev_sr=sr(d), ho_sr=sr(ret[ho.trial_id.iloc[0]])))
df = pd.DataFrame(rows).dropna()
lines = [l for l, x in df.groupby('line') if len(x) >= MIN_C]
df = df[df.line.isin(lines)]
by = {l: x for l, x in df.groupby('line')}

def stats(ls):
    pick = lambda x, k: x.ho_sr.iloc[int(np.argmax(x[k].to_numpy()))] - 0.5
    du = np.mean([pick(by[l], 'roll90') - pick(by[l], 'worst_year') for l in ls])
    rho = lambda k: np.average([by[l][[k, 'ho_sr']].rank().corr().iloc[0, 1] for l in ls], weights=[len(by[l]) for l in ls])
    return du, rho('roll90') - rho('worst_year'), rho('roll90'), rho('worst_year')

est = stats(lines)
bs = np.array([stats(list(rng.choice(lines, len(lines)))) for _ in range(B)])
lo, hi = np.nanquantile(bs, [0.025, 0.975], axis=0)
per_line = [by[l].ho_sr.iloc[int(np.argmax(by[l].roll90.to_numpy()))] - by[l].ho_sr.iloc[int(np.argmax(by[l].worst_year.to_numpy()))] for l in lines]
sd = float(np.std(per_line, ddof=1))
res = dict(candidates=len(df), lines=len(lines), gens=sorted(df.gen.unique()),
           dU=[est[0], lo[0], hi[0]], d_rho=[est[1], lo[1], hi[1]], rho_roll90=est[2], rho_worst_year=est[3],
           per_line_sd=sd, lines_needed_for_dU=int(np.ceil((2.80 * sd / DELTA_U) ** 2)))
pas = lo[0] > 0 and lo[1] > 0
res['verdict'] = 'PASS' if pas else 'FAIL' if (hi[0] < DELTA_U and hi[1] < DELTA_R) or hi[0] < -DELTA_U or hi[1] < -DELTA_R else 'INCONCLUSIVE'
r60 = np.average([by[l][['roll60', 'ho_sr']].rank().corr().iloc[0, 1] for l in lines], weights=[len(by[l]) for l in lines])
res['report_only'] = dict(rho_roll60=r60, rho_dev_sr=np.average([by[l][['dev_sr', 'ho_sr']].rank().corr().iloc[0, 1] for l in lines], weights=[len(by[l]) for l in lines]))
print(json.dumps(res, indent=1, default=float))
```

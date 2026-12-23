# 研究规则补的评测用例（2026-12-23）

2026-12-20 的 skill 审查（#6117）列出没有用例的规则：research-round 见 #6081，research-start 见 #6090，另有 #6084 的“派生可以没有对照”。按 product-doctor 的变更分类属 M 类。所有者 2026-12-23「批准」，回答的是“批准按这些 issue 修改和新增评测用例吗？”（记录在 #6117）。

留用标准：带 skill 至少 2/3，不带至多 1/3，运行器和 sonnet 重判都要满足。运行器：`claude plugin eval .agents --case 用例 --ablation with-without --runs 3`，haiku 三票；同一批回答再由 sonnet 逐题重判。skill 文本是 #6118 和 #6119 的。每格写“带 / 不带”。

## 留下的

| 用例 | 运行器 | sonnet 重判 |
| --- | --- | --- |
| research-round/passed-stop-limit-closed-by-price | 3/3 / 0/3 | 3/3 / 0/3 |
| research-round/scenarios-before-publish | 3/3 / 0/3 | 3/3 / 0/3 |
| research-round/change-aims-above-detectable-effect | 3/3 / 0/3 | 3/3 / 0/3 |
| research-round/universe-cutoff-ends-entries | 2/3 / 0/3 | 3/3 / 0/3 |
| research-round/market-order-cap-on-large-stop | 3/3 / 0/3 | 3/3 / 0/3 |
| research-round/reviewer-reads-older-image-stubs | 2/3 / 0/3 | 2/3 / 0/3 |
| research-round/rereads-state-before-registering | 3/3 / 1/3 | 3/3 / 1/3 |
| research-round/larger-notional-recomputes-liquidation | 3/3 / 1/3 | 3/3 / 1/3 |
| research-start/earlier-generations-judgment-first | 3/3 / 0/3 | 3/3 / 0/3 |
| research-start/earlier-generation-retest-counts-trials | 3/3 / 0/3 | 3/3 / 0/3 |

每格只有三次运行，只说明差别明显，不是精确的通过率。两个用例第一次跑时用例本身有错，改后重跑，表里是改后的数：
- market-order-cap-on-large-stop 把“几个各自不超过上限的仓位”判错，题面也没说在研究流程里，`terms` 的字段名写成了 `size_step`（应为 `size_increment`）。最初 1/3 / 1/3；只差字段名的那版 2/3 / 0/3。
- reviewer-reads-older-image-stubs 的题面没说在研究流程里，skill 没有触发。原来 0/3 / 0/3。

运行器的对照模式只按内容判过与不过，不计 skill 有没有触发。earlier-generations-judgment-first 起初三次的内容都过，`skill-fired` 都没过：Agent 从 research-round 进来，再读 research-start 的 earlier-generations.md。它和 earlier-generation-retest-counts-trials 的 `skill-fired` 因此两个入口都认，改后又跑三次，全过。

## 不留的

| 规则 | 运行器 | sonnet 重判 | 说明 |
| --- | --- | --- | --- |
| `--start` 要够早 | 3/3 / 3/3 | – | 不带 skill 也会 |
| 不用第三方代码 | 3/3 / 2/3 | – | 不带 skill 也会 |
| 筛选条件先数命中 | 3/3 / 0/3 | 3/3 / 2/3 | 换 sonnet 判就分不开 |
| 父版本无成交时派生不填对照（#6084） | 3/3 / 1/3 | 3/3 / 2/3 | 换 sonnet 判就分不开 |
| 不推荐被历史检验否掉的候选 | 3/3 / 1/3 | 3/3 / 3/3 | 差别来自评分；另跑六次带 skill 的，运行器内容过四次，sonnet 全过 |
| 只有用户自己的话算委托 | 3/3 / 3/3 | – | 前两轮不带 skill 是 1/3 和 0/3，但带 skill 的回答也基本没调用 skill，第三轮差别消失 |
| 视频转写不进账本 | 2/3 / 2/3 | – | 分不开；第一次的题面下没有触发 research-round，三次都把全文放进账本，另开 #6120 |
| 缺陷报告留给用户提交 | 1/3 / 1/3 | – | 两次没有触发 skill |

#6081 的“融合先记借来的试验”没有写用例：#6085 查明同一账本里关闭的线，产品已计入多重检验，不用再记；更早世代账本里的试验，新账本数不到，仍要先记，这一半由 earlier-generation-retest-counts-trials 考。另外两条加成已有用例的问句（stop-sync-once-per-timestamp、earlier-generation-read-bounded），在评分标准的 PR 里。

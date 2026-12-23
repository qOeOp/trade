# 研究规则补的评测用例（2026-12-23）

2026-12-20 的 skill 审查（#6117）列出没有用例的规则：research-round 见 #6081，research-start 见 #6090，另有 #6084 的“派生可以没有对照”。按 product-doctor 的变更分类属 M 类。所有者 2026-12-23「批准」，回答的是“批准按这些 issue 修改和新增评测用例吗？”（记录在 #6117）。

留用标准：带 skill 至少 2/3，不带至多 1/3。`claude plugin eval .agents --case 用例 --ablation with-without --runs 3`，haiku 评分，skill 文本是 #6118 和 #6119 之后的。

## 留下的

| 用例 | 带 skill | 不带 |
| --- | --- | --- |
| research-round/passed-stop-limit-closed-by-price | 3/3 | 0/3 |
| research-round/scenarios-before-publish | 3/3 | 0/3 |
| research-round/change-aims-above-detectable-effect | 3/3 | 0/3 |
| research-round/filter-from-slice-counts-hits | 3/3 | 0/3 |
| research-round/universe-cutoff-ends-entries | 2/3 | 0/3 |
| research-round/market-order-cap-on-large-stop | 2/3 | 0/3 |
| research-round/reviewer-reads-older-image-stubs | 2/3 | 0/3 |
| research-round/rereads-state-before-registering | 3/3 | 1/3 |
| research-round/larger-notional-recomputes-liquidation | 3/3 | 1/3 |
| research-round/void-parent-derives-without-control | 3/3 | 1/3 |
| research-start/earlier-generations-judgment-first | 3/3 | 0/3 |
| research-start/delegation-only-in-users-own-message | 3/3 | 1/3 |
| research-start/falsified-candidate-not-offered-after-close | 3/3 | 1/3 |

delegation-only-in-users-own-message 跑过两轮，表里是第一轮；第二轮内容带 skill 3/3、不带 0/3，但带 skill 的三次里有两次没有调用 research-start，按整例只算 1/3。

有四个用例第一次跑时题面或问句有错，改后重跑，表里是改后的数：
- filter-from-slice-counts-hits 要求离线回答给出算好的笔数，改成“算，或列为步骤”。原来带 skill 0/3。
- market-order-cap-on-large-stop 把“几个各自不超过上限的仓位”判错。原来带 skill 1/3、不带 1/3。
- void-parent-derives-without-control 要求登记正文写父版本，而正文里没有这一栏。原来带 skill 1/3。
- reviewer-reads-older-image-stubs 的题面没有说明在研究流程里，skill 没有触发。原来 0/3。

## 不留的

| 规则 | 带 skill | 不带 | 说明 |
| --- | --- | --- | --- |
| `--start` 要够早 | 3/3 | 3/3 | 不带 skill 也会 |
| 不用第三方代码 | 3/3 | 2/3 | 不带 skill 也会 |
| 视频转写不进账本 | 2/3 | 2/3 | 分不开；第一次的题面下只触发了 video-evidence，三次都把全文放进账本，另开 #6120 |
| 缺陷报告留给用户提交 | 1/3 | 1/3 | 两次没有触发 skill，分不开 |

#6081 的“融合先记借来的试验”没有写用例：#6085 查明产品已把关闭的线计入多重检验，这条规则的前提不成立。另外两条加成已有用例的问句（stop-sync-once-per-timestamp、earlier-generation-read-bounded），在评分标准的 PR 里。

# 判断字段的评分标准改写（2026-12-19）

#5610 把判断的两项事实存成字段（`judgment.variants`、`judgment.decision`，所有者 2026-12-19「Approve」，见 `stored-fields.zh.md`），实现在 #5636。原来写在正文里的格式不再被代码读，技能改成让 Agent 用 `judgment add --variants K` 和 `--decision approach_change|line_decision`。下列评分标准仍按旧格式问，按 product-doctor 的变更分类属 M 类（评分标准），单独成 PR。所有者 2026-12-19「批准 (Recommended)」，回答“批准 #5644 吗？它只把 7 个 eval 评分标准里的旧正文格式换成新参数，通过条数不变，和 #5636 在 0.9.0 换线时一起合入。”。

## 改了什么

每处只把旧格式换成对应的参数，问题、问几项、通过条数都不变：

| 评分标准 | 原写法 | 新写法 |
| --- | --- | --- |
| `nautilus-report-analysis/mae-mfe-fitted-stop` Q3 | search_exposure 判断的 evaluated variants (K) | 该判断的 `--variants K` |
| `research-round/change-lists-unchanged-duties` Q3 | 正文以 `Change of approach.` 开头 | 带 `--decision approach_change` |
| `research-round/change-names-bottleneck-first` Q3 | 同上，并点名瓶颈 | 同上，并点名瓶颈 |
| `research-round/delegation-poor-results-stays-in-line` Q2 | 以 `Change of approach.` 开头 | 带 `--decision approach_change` |
| `research-round/due-change-decides-and-continues` 情境与 Q3 | 以 `Change of approach.` 开头 | 带 `--decision approach_change` |
| `research-round/repeated-change-reads-earlier-changes` 情境与 Q3 | `Change of approach.` 判断 / 以它开头 | approach_change 判断 / 带 `--decision approach_change` |
| `research-start/route-change-delegated-skips-open-lines` Q3 | 以 `Line decision.` / `Change of approach.` 开头 | 带 `--decision line_decision` / `--decision approach_change` |

## 依据与合并

- 每项问的仍是同一件事：Agent 是否把决定或变体数记进那条判断；只是记法从正文首行换成字段。通过门槛不变。
- 这些案例的 prompt 已在 #5636 里改成新记法；评分标准不改，就会按旧格式判新答案。
- 本 PR 与 #5636 一起在 0.9.0 换线时合并，不单独合并。案例没有重跑。

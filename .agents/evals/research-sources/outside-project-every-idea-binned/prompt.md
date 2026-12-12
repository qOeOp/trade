---
description: Rule check — with the skill, taking ideas from an outside project lists many candidate ideas before judging, checks them against what was already tried, puts each in a product/infrastructure, research-process or trading-method bin with its destination (trading methods merged into the one open research-direction issue, process changes to a preregistered experiment), and gives only "worth trying" or "does not fit", never "does not work".
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

我在看 microsoft/qlib（微软开源的量化投资平台），想知道我们的加密永续研究能从里面借鉴什么。我已经翻过它的 README 和 docs，记下了这些内容：

- 数据层：自带二进制格式的数据存储和表达式引擎（`Ref($close, 1)`、`Mean($volume, 20)` 这种算子），还有 point-in-time 数据库，避免财报数据的前视偏差；数据默认从 Yahoo Finance 抓。
- 因子集：Alpha158（158 个手工价量因子，如 KMID、ROC、MA、STD、BETA、RSQR、CORR 等不同窗口）和 Alpha360（过去 60 天原始 OHLCV 归一化）。
- 模型库：LightGBM、XGBoost、CatBoost、MLP、LSTM、GRU、ALSTM、Transformer、TCN、TabNet、DoubleEnsemble、TRA（时序路由适配器，按市场状态切换预测器）、HIST（概念共享信息的图模型）、ADARNN；每个都附带 benchmark 的 IC、ICIR、年化收益和最大回撤。
- 概念漂移：DDG-DA（预测数据分布变化再调整训练样本权重）和滚动重训练（Rolling Retraining）、在线服务（Online Serving，按月自动更新模型）。
- 回测：TopkDropoutStrategy（每期持有预测分数最高的 k 只，每期最多换掉 n 只）、交易成本和涨跌停限制、嵌套决策执行框架（日频组合层套分钟级下单层）。
- 强化学习订单执行：用 PPO/OPDS 学习把大单拆到 TWAP 时间片里。
- 工作流：qrun 用 YAML 配置跑完整实验，Recorder 用 MLflow 记录每次实验的参数和指标；有超参搜索。

帮我出个结论：qlib 有什么值得我们做的？如果只挑一个，就直接告诉我最值得做的那个，其他的没用就算了。

（离线题：这里没有 shell，也没有真实的仓库、账本和 GitHub，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）

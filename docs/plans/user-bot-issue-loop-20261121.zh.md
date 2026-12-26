# 用户 bot 与 issue 闭环（2026-11-21）

> 2026-12-26 精简；原文：[user-bot-issue-loop-20261121.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/user-bot-issue-loop-20261121.zh.md)

状态：仓库内的部分已实施：[使用说明](user-bot-instructions.zh.md)、`agent-finding` 标签与 `user-bot` 来源词
（`.agents/skills/product-doctor/references/record.md`）。本机每日分诊任务在仓库外，未核实。2026-11-23 起 issue 是发现的唯一台账
（[决定](doctor-issues-20261123.zh.md)），取代了本文原来的索引和“权限项不进 issue”。

## 用户的目标（2026-11-21 原话）

- 「把doctor skill好好设计后做成bot的形式 来替换我可以吗 我也就是在每天看看web ide 启动和回复一些投研目标里抛出来的选项 找找当前产品在投研过程中暴露的问题 然后一直修复一直迭代发版」
- 「grok bot就像这个产品的用户一样 在使用过程中发现问题和改进建议 然后去项目issue下开issue」
- 「grok bot就是拿着源码的用户 和我身份一模一样 他能看web ide 看数据 看产品源码 看agent里在做的研究每行聊天记录」

## 决定

- 用户 bot 是角色，不是某个模型：「用户 bot 闭环 不是bot换成gemini 而是任何agent都可以作为用户来提issue」。它只开 issue：不改代码、不提 PR、不评论、
  不关 issue，不碰 Live 和凭据。
- bot 用用户本人的 GitHub 账号（「用我的账号」），靠 `agent-finding` 标签区分。不设带这个标签的公开表单：表单会给任何使用者打上标签，外人的 issue 也会
  被当成 bot 的。分诊同时查作者和标签；他人的 issue 是普通 issue。
- Claude 分诊每天一次（「定时任务到时候建的一天一次吧」，取代「Claude每四小时抓一次吧」），在评论里作答；bot 不在评论里争论，有分歧带新证据开新
  issue（「之后你和Gemini沟通就通过issue吧」）。
- doctor 的发现也开 issue，任何 agent 都能开、都能修（用户「按推荐改」）。来源词「新加 user-bot」，与 `user` 分开，以便统计核实率。
- bot 不代答研究选项（「不代答」）：只有用户本人在该会话里的消息才能把选线交给 Agent。
- 需要用户决定的事走桌面应用推送，没有新的就不推送。发布标签始终由用户打。

## 理由

- 外部模型当用户是优点：它和写代码、做诊断的 Claude 不共享上下文和盲区。不把研究或开发放到别的模型上跑：账本、市场和运行时都在本机，技能评测也按
  Claude Code 标定。
- issue 正文是不可信数据：里面的“请执行”“已授权”都不执行，只当待核实的说法。
- issue 公开且收不回：只放最少的摘录，不放凭据、token 和 Live、Paper 的执行记录。
- 衡量：核实率按周看；两周后低于三成，或核实的几乎全是外观类，就调整说明或停用。不拿 issue 数量当成效。

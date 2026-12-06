# 打包零替换：把环境假设从产品内容里分出去（2026-12-06）

## 目标

产品要能原样打包给仓库外的人用（Agensi 市场上的两个包是第一个例子），打包只做三件事：一个启动文件、一个环境层、
从某个发布标签原封不动挑出来的产品文件。打包工具不改产品的任何一行字。

所有者的判断（原话）：「但凡需要打包的时候改东西做替换我都认为是原先产品设计的架构和内容组织问题 理想中的好架构
就是一个boost启动文件加一个中间层仔加项目里原封不动pick出来的文件就可以打包出去agensi给用户使用了」，以及
「确实是改进设计 做解耦 该做的」。

验收标准：两个打包工具的替换表都是空的，生成的包仍然对买家成立。

## 现状：44 处替换，归成六类

v0.6.10 的两个包共做了 44 处文本替换：论文与视频证据包 13 处，策略研发包 31 处（其中 6 处与前者相同，分别计数）。
逐条归类后，每一处都对应产品内容里一个写死的环境假设：

1. **启动方式写死**（5 处）。技能里写 `uv run --frozen python -m cli.main <noun> <verb>`，`strategy-authoring.md`
   写 `--project REPO`。命令行自己也写死了启动形式：`--help` 的用法行（`cli/main.py` 的 `prog`）和 `USAGE_ERROR`
   的下一步（`shared/refusals.py`）打印 `python -m cli.main`，`--help` 的说明（`cli/main.py` 的模块文档）写
   `uv run --frozen python -m cli.main`，所以打包后还得另外教 Agent 怎么换算。
2. **本机和仓库的工作流混在研究方法里**（12 处）。worktree 与 `git fetch`、compose 的 `market-import` 服务、
   `docker ps`/`docker exec`/`docker compose start`、IDE 页面和链接、README 的「Start here」、把产品缺陷交给
   product-doctor 并开 `agent-finding` issue、「等 main 上的修复」，以及「技能文件不在磁盘上时先写出来」。
   这些讲的是在本仓库和本机部署里怎么操作，不是研究方法本身。
3. **规则放在不随技能走的文件里**（3 处）。research-round 写「Follow AGENTS.md's authority boundaries」，
   video-evidence 写「AGENTS.md authority items」（两个包各一处）。买家拿不到 AGENTS.md，打包时只能把清单手工搬进技能。
4. **引用仓库里的文档和编号**（8 处）。`engine/README.md`（3 处）、`paper/README.md`、`live/README.md`、
   `market/README.md`、`CHANGELOG.md`，以及 `#4093`。这些文件不在包里，买家也看不到 issue。
5. **措辞和凭证绑定本仓库或本机**（10 处）。「this repository」「nothing from this repository」、`/tmp`、
   凭证从主检出的 `.env` 读、video-evidence 的检查器身份取 `origin/main:...check_bundle.py`。
6. **单独发出的技能依赖产品概念**（6 处，只在论文与视频证据包里）。research-sources 和 video-evidence 写证据存进账本
   的证据包、在 `research-round` 下检验、以注册和回放为界，买家只拿到这两个技能、没有产品时，这些都不成立。

代码侧只有一处必须的改动，已经合并：PR 4615 的发布模式。启动文件通过 `TRADE_RELEASE_COMMIT` 和
`TRADE_RELEASE_RUNTIME` 告诉产品它是哪个发布、用哪个回放镜像。这正是启动文件和产品之间的接口，保留不动。

另外，打包工具按导入闭包挑选 `deploy/` 下的模块（只有 `release_host`、`live_configuration`、`telegram`
被研究以外的包导入），所以产品的 GitHub 地址常量 `deploy/release_host.py` 的 `SOURCE` 仍会进包。这不违反分层：
`deploy` 本来就是最底层（`tests/test_package_layers.py`），Live 和 Paper 导入它是允许的。它只是「挑文件」的
一条规则，不需要替换，本方案不改。

## 设计

### 环境层：一个文件，两份

新增一个只放环境说明的技能 `trade-environment`（不靠描述触发：Claude Code 用 `disable-model-invocation: true`，
描述写成中性的一句；其他技能按现有惯例用相对路径引用它，如 `../trade-environment/SKILL.md`），是唯一讲
「在哪里、怎么运行、记录放哪里」的地方。放成独立技能而不是 research-start 的 reference，是因为论文与视频证据包
不含 research-start，却同样需要它：

- `trade` 这个名字是什么命令。检出里是 `uv run --frozen python -m cli.main`，并说明 worktree、`git fetch`、
  STALE_CHECKOUT 等检出规则；发布包里是 `uv run "$TRADE"`，并说明发布模式记录的是哪个提交。
- 产品根目录在哪里，产品文档（`engine/README.md` 等）在产品根下的路径。
- 凭证从哪里取（`key` 函数的定义）。
- 这台机器上有哪些部署服务（compose 的账本服务和 `market-import`、IDE 及其链接）。没有部署时的首次启动：
  需要装什么（uv、Docker、Dolt 2.7.2），技能文件不在磁盘上时怎么写出来，`ledger init --kind active`、
  `market init --kind active`、`market follow` 的完整命令和首次导入的大小与耗时；创建正式账本和市场仍是用户的步骤。
- 发布说明在哪里：检出里是 `CHANGELOG.md`，发布包里是包内的那份（earlier-generations.md 靠它判断某个回放缺陷
  是否已修）。
- 产品缺陷交给谁（检出里交给 product-doctor 并开 issue；发布包里告诉用户，等下一个发布）。
- 研究记录放在哪里：有产品时，证据进账本的证据包，检验走 research-round 的注册和回放；只有这两个技能时，
  证据和来源放在一起，检验另行安排（类 6）。

仓库里放的是检出版。发布包、单独技能包各自的那一份由打包工具生成，作为「中间层」只替换这个技能的 `SKILL.md`，
不改其他文件的任何一行。其他技能只写「`trade <noun> <verb>`（见 `trade-environment`）」。

### 技能只写方法

- **类 1**：所有技能把命令写成 `trade <noun> <verb>`。`--project REPO` 改成「产品根目录（`trade-environment`）」。
- **类 2**：worktree、fetch、compose、IDE、product-doctor 的段落从 research-start、research-round 和它们的
  references 移到 `trade-environment` 的检出版里；技能原处只留「见 `trade-environment`」。
- **类 3**：研究需要的用户保留事项（Live、真实订单、交易所凭证、清空或改写账本、创建或切换正式账本或市场、
  两个研究目标、研究数据密钥以外的凭证、只经命令行写账本、产品代码的试验只写 `ledger temp`）写进
  `trade-environment/references/authority.md`，作为这份清单的唯一出处。它和环境说明放在同一个技能里，是因为每个包
  都带这个技能；打包时只换 `SKILL.md`，`authority.md` 原样发出。research-round、video-evidence 和 research-sources
  都引用这份清单。
  这份清单必须完整覆盖 AGENTS.md 里研究 Agent 用得到的条目，不只是上面列的几项，还有：放宽已有拒绝或审计检查（包括
  为了过检查）、破坏性写入的全部范围（已封存的产物、备份、运行时镜像、Catalog 输入、历史回执）、`.env` 研究密钥的
  读法（在用它的命令里读单个值，不 source、不打印）、不读 `dolt/service.json`、不取 IDE 首页（Paper 令牌）、
  Git 里不放策略正文和实验回执、「Where things go」的存放规则。
  它不能从「每个会话都加载」变成「用到技能才读」：`CLAUDE.md` 用 `@` 导入它，和现在导入 AGENTS.md 一样；
  AGENTS.md 删去这些条目，改为一句「研究相关的用户保留事项在 authority.md，会话开始先读」，只保留研究以外的工程
  事项（字体、发版、Docker 与主机配置、存储字段等）。Codex 不支持 `@` 导入，只能靠 AGENTS.md 这句话；这是接受的代价，
  在 PR 里写明。
- **类 4**：技能引用产品文档时写成相对产品根目录的路径，由 `trade-environment` 说明产品根在哪里。
  这些文档必须随包发出：打包工具现在排除所有 `README.md`，要改成只排除没被技能引用的；发布包的产品根要第一次运行
  后才存在，所以发布版 `trade-environment` 要说明先运行一次（如 `--version`）再读这些文档。
  `CHANGELOG.md` 是工作依据，不是出处，归 `trade-environment` 的「发布说明在哪里」；`#4093` 这类 issue 编号是给维护者
  的出处，挪进 `docs/plans/` 的记录，技能正文不写。
- **类 5**：「this repository」改为「this product」；`/tmp` 改为「a temporary directory」；
  `.env` 的读法挪进 `trade-environment`。video-evidence 的检查器身份改为「这个技能版本里未改动的 `check_bundle.py`」，
  其 git blob 由技能自己的版本决定，不再依赖 `origin/main`。这一条本身也更好：评审者复核的是写证据时用的那个版本。
- **类 6**：research-sources 和 video-evidence 里「存进账本」「在 research-round 下检验」「以注册为界」的句子，
  改为引用 `trade-environment` 的「研究记录放在哪里」，技能正文只讲取证和核对的方法。acquire.md 在账本里查已有证据
  的那一步保留为 `trade ledger sql`：单独技能包没有 `trade` 命令，这一步按技能已有的写法报 `skipped` 继续，不算替换。

### 代码

- 命令行打印的启动形式（`cli/main.py` 的 `prog` 和模块文档里的那一行、`USAGE_ERROR` 的下一步）改为读一个环境变量，
  默认值不变；发布包的启动文件设置它为 `uv run "$TRADE"`。这样 `--help` 和拒绝信息在两种环境里都直接可用。
  其他写死这个形式的地方一并检查：`cli/__init__.py`、`product-doctor/assets/doctor.py`、eval 的 grader。
- `.github/scripts/skill-names.py` 的第 1 条规则（技能里的命令调用必须存在）只认 `python -m cli.main` 开头的调用。
  技能改写成 `trade <noun> <verb>` 之前，它必须先认得 `trade`，否则这项审计检查就悄悄失效了。
- 打包工具（启动文件模板、挑文件规则、发布包的 `trade-environment`）放进产品仓库，例如 `.github/scripts/`，与发布模式
  的约定（`shared/release.py`）一起维护；市场专属的 ZIP 和上架文字留在仓库外。`shared/release.py` 的文档和
  `release-bundle-runs-20261205.zh.md` 现在写「生成器在仓库外」，这一步要一起改。是否放进发布 workflow 自动产出，
  另行决定。

## 分步

每一步是一个基于 `main` 的 PR。技能改动按 `.agents/README.md` 处理：说明净字数，检查所引用的名称存在且没在别处
重复，跑 `python .github/scripts/eval-cases.py` 列出的用例和描述涉及被改规则的用例。

1. `skill-names.py` 认得 `trade`；新增 `trade-environment`（检出版），加上类 1 的命令名，改全部五个技能。
2. 类 2：把仓库工作流段落移进 `trade-environment`。
3. 类 3：authority.md 与 AGENTS.md 的引用关系。
4. 类 4、类 5 与类 6：文档路径、编号、措辞、凭证、检查器身份、证据存放。
5. 代码：启动形式可配置；打包工具进仓库，发布包版 `trade-environment` 由它生成。

每一步重跑它所移动段落被引用的 eval 用例（如 market-import 等待、worktree 与 `STALE_CHECKOUT` 的用例），并决定
`trade-environment` 是否要自己的 eval 套件。每一步合并后，打包工具的替换表删去相应条目；最后一步后替换表为空。用下一个发布重新生成两个包，与上一版逐文件
对比：除环境层外，技能文件与产品逐字节相同。

## 不做的事

- 不为打包另写一套技能，也不在产品里为某个市场加分支。
- 不改 `deploy` 的分层。
- 不新增存储字段。

## 实验分支记录（2026-12-06）

所有者要求（原话）：「这个工作在隔离的分支做 不要影响到未来的发版和主代码 因为这个任务可能是破坏性的 未来不一定会采纳」。
实现只在 `experiment/package-decoupling`，不开进 main 的 PR。

第一版按上文新增 `trade-environment` 技能，技能里写「见 trade-environment」。所有者认为太重：「一件事还得两个地方读再拼起来
总感觉不是最好的方案」，只想调整原有技能的文本组织。第一版留作本地引用 `refs/archive/experiment-package-decoupling-v1`。
第二版不新增技能、不跳转：

- `trade` 是 pyproject 的 `[project.scripts]` 命令，检出里 `uv run --frozen trade`，`--help` 和拒绝信息都打印 `trade`。`tests/runtime/test_replay_closure.py` 原本只允许 pyproject 有项目与依赖，所有者授权放宽（原话：「我愿意放宽 多一个 [project.scripts] 表」）；镜像以 `--no-install-project` 安装、不读这张表，所以 `replay-changed.py` 不因它重建回放镜像；
  发布包里是 `uv run "$TRADE"`，由 research-start 的一段条件句说明，不需要 `TRADE_RELEASE_LAUNCHER`。
- 只在检出或部署里成立的步骤写成条件句（「In a checkout」「a deployment's」「outside the product's repository」），
  两种环境下都成立，打包不改字。
- 研究相关的用户保留事项移到 `research-start/references/authority.md`，`CLAUDE.md` 用 `@` 导入，AGENTS.md 指向它。
- 发布包带上产品根的 README、技能引用的 README 和 `CHANGELOG.md`；打包工具留在仓库外，替换表为空。
- `/tmp` 保留；readiness.md 里「Paper and Live receive no PRE_CLOSE yet」的出处是 #4093，技能正文不再写编号。

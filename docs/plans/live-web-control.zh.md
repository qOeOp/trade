# Web IDE Live 控制入口

> 2026-12-26 精简；原文：[live-web-control.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/live-web-control.zh.md)

状态：已实施（`live/serve.py`、`live/control.py`、`deploy/release_host.py`；流程见 `deploy/remote/README.md` "Live on this host"）。
原设计的安装声明、源码目录和 `single_order_source_reviewed` 审阅位 2026-11-14 起删除（doctor 20261114-20，用户批准）：每次发布都在每台主机配对 Live 控制，
托管根固定为 `/var/lib/trade-release/live-root`，候选、合约与杠杆在 Live 页按次选择。

页面是 operator 的操作入口，SSH 不属于日常操作。单一可信 operator 是部署前提，不能擅自把所有 IDE 登录者扩成 Live operator。

## 私有边界

- 公网登录代理 → IDE 同源代理 → 私有 Unix socket → Live control → 固定 CLI 命令 → Nautilus。control 不监听 TCP；凭据目录不挂 Web、Agent 或 Paper。
- UDS 只保护最后一跳，不能阻止其他后台容器借 Web 代理访问，所以 `/api/live` 的全部请求还要验证实际 TCP peer 是 `ide-router`。
  不信任 X-Forwarded-For、Host 或用户名头。解析失败不转发。same-origin/nonce 继续承担 CSRF 防护。
- 不防御宿主管理员。
- 控制不接受客户端的文件路径、entry class、镜像字符串、argv、环境变量或"检查已通过"标志；写操作不经 shell。

## 命令与恢复

- 每次操作有 request ID；重复请求只查回原效果，同 ID 不同内容拒绝。未知结果不自动重派发，前端重连只 GET 查回，不自动重发启动。
- `launch_requested` 保持在 Docker 调用前、网络创建之后：never-armed 判断要求每个 launch 都有可核验退出的容器，前移会让网络失败变成无法收敛的虚假启动尝试。
- 有 launch 关联但容器缺失或身份未知时继续 unresolved，不改变释放条件。唯一例外（#6751，用户 2026-12-30「都同意」；账户检查和对账同样适用，用户同日「同意」）：`docker run`
  明确报错，且 Docker 当场答复没有这个容器，或它只是 `Created`、从未启动（随即删除），就记一行 `launch_never_ran`，此后各处当这次启动没有
  发生过：首次启动交还账户，重试照做全部检查；已武装的运行仍是 `interrupted`，可再启动。超时、连不上守护进程或任何疑问都不算确认。
  这个事实要单独记：容器之后缺失也可能是运行过又被删，事后推不出来。
- 凭据上传不可重放：重复 POST 只查原非秘密结果，不比较已删除的 secret，也不保存它的摘要。
- 启动要求明确提交实际 source SHA，服务端不补填；预检成功不免除启动复核。

## 凭据生命周期

- 独立私有目录的不可变版本；这是文件权限保护，不是加密 vault。响应、日志、URL、browser storage 不保存它，GET 不读 key 来制作掩码。
- 活动、身份未知或未解决的运行占用时，不能轮换或移除相关版本。换版本后重新准备。历史对账用原版本，不能猜测不同 key 属于同一账户。
- 移除只删除本地秘密，不在交易所撤销 key。

## 存储与锁（独立评审）

- 接受的私有事实：凭据的 saved/selected/removed 事件与 `credential_ref`；request ID 与非秘密命令；首次准备的 `research_at`；`prepared`、`launch_requested` 上的
  request ID；路由的 owner control。都不能从文件存在、mtime 或时间推出。不存 current/verified/approved 一类状态。
- **发布由实际写 metadata 的宿主进程持 `account.lock`**，覆盖空闲检查和事务、路由写入。否决了"子进程持锁、回复 held、宿主再写"：子进程回复后死亡会释放锁，宿主却可能继续写。
  锁文件缺失不新建，symlink 或 inode 改变不接受；不能另建锁或放宽权限绕过。
- 发布事务开始和提交前各检查一次空闲；期间暂停新的准备、启动、对账和凭据变更，精确查回与 STOP 保留。途中发现未知状态就恢复旧 pair，不终止真实 runner。
- 提交成功后在同一把锁内停旧 control。2026-11-21 由协作式排空改为直接停止，用户委托：「需要我定的部份最后也是一样由你决定按推荐做」；锁内已确认空闲，排空是多余机制。

## 状态

请求接受、宿主进程、原生连接、订单事件、仓位、停止意图、最终 venue flat、custody release 与资源归档分别显示。STOP 返回不等于已平仓，无证据不是空仓。
GET 纯读，不能调用有释放、归档或回收副作用的 status。HTTP 只返回审核过的字段与固定错误文字，不透传原生 reason、异常、私有路径或原日志。

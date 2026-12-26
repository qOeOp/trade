# Paper 守护进程进 compose：决定记录（2026-10-29）

> 2026-12-26 精简；原文：[paper-compose-deployment.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/paper-compose-deployment.zh.md)

状态：已实施（`deploy/compose.yaml`、`deploy/docker-api/`；现行说明见 `deploy/README.md`）。Dolt 随后也进了 compose
（[ledger-compose-service](ledger-compose-service.zh.md)），本文“第一阶段”的宿主机 Dolt 部分已不适用。

起因：2026-10-28 Docker 重启后，手动起的 `paper serve` 没人拉起来，运行既不封存也不恢复；页面上 Paper 整块消失，看上去像运行全没了。

## 2. 用户定（2026-10-29）

**方案 B：一个 compose 项目就是整体部署单元；IDE、守护进程和每条运行的容器在同一个 Docker 引擎上平行；只有守护进程能起容器，而且要经一个受限的
Docker API 代理；IDE 不碰 Docker。** 本机和服务器用同一份 compose 文件。

被否掉的：

- **launchd 用户服务**：只管得了 macOS。
- **Docker-in-Docker**：外层容器要 `--privileged`，等于给了宿主机 root；里层引擎另有镜像缓存；外层一重启全部一起倒。
- **守护进程并进 IDE 容器**：IDE 面对浏览器和聊天，不给它 Docker 权限。
- **给运行容器加重启策略，或自写进程管理器**：失败的运行仍停在失败，服务的重启交给 Docker。

## 4. 各部分的理由

### 4.2 Docker API 代理

自己写的校验代理（Go 标准库，`deploy/docker-api/`；用户 2026-11-07 选定，取代 HAProxy）：HAProxy 看不到请求体；Tecnativa 和 linuxserver 的
通用代理把 `timeout server` 写死成 10 分钟，挂不住对账 3600 秒的 attach。它转发的是校验过的字段重新编码的结果，不是原始字节，因为引擎的 JSON
解析不分大小写。容器里跑什么不校验，它管的是容器够得到什么。

**残余风险**（它不是完整的边界）：

- **符号链接竞争（实测 2026-11-07，Docker Desktop）**：bind 挂载在 start 时才发生，守护进程又能写那些目录。代理在 create 和 start 各解析一次，
  先建好再替换的 5 轮 5 次被拒；但一个容器不停地在目录和指向 `/etc` 的链接之间翻转时，40 次 start 里有 7 次真的挂到了 `/etc`。
- **这时拿到什么**：不是 root。容器仍是部署用户、无 capability、只读根，能读写的是这个用户本来就能读写的宿主机文件。若 engine 的 socket 对这个
  用户可连（在 `docker` 组里，或 Docker Desktop），就能绕过代理，等于回到 root。
- **路径级的放行没变窄**：stop、kill、remove、logs、inspect 可作用于这个 Docker 上的任何容器。

因此真正的边界仍是 IDE 和浏览器够不到 Docker API。主机要开放给不可信的策略作者之前，要换 rootless Docker 或 Podman，代理不能替代这一步。
Live 的凭据挂载不在放行范围内。

### 4.3 在容器里用和宿主机相同的绝对路径挂载

- 运行容器的 bind 源由宿主机的引擎解析，所以守护进程看到的路径必须就是宿主机路径。
- 容器名和标签里的 `ledger_key` 是服务目录加数据库名的哈希；路径一变，守护进程就认不出已在跑的运行。
- 导出缓存等都建在 `tempfile.gettempdir()` 下再挂进回放容器。`TMPDIR` 不存在或不可写时 Python 会悄悄退回容器里才有的 `/tmp`，
  所以守护进程启动时检查它，不对就拒绝启动。
- 服务目录只读挂：`server.pid` 在找不到进程时会被删掉，而容器里看不到宿主机的进程。`home/` 放着 DoltHub 密钥，用空 tmpfs 盖住。
- 挂目录而不是只挂 `service.json`：compose 先建好所有容器再按依赖启动，那时文件还不存在，会被建成目录；命令原子替换文件后，挂目录也能马上看到新文件。

### 4.5 `TRADE_DOLT_HOST` 只给主机、不给端口

每个服务（包括隔离的测试服务）有自己的端口，写死一个端口会让别的服务连到活动账本上；端口取该服务自己的 `service.json`。

## 5. 用户授权（2026-10-29 按推荐批准）

1. `paper serve` 只有在容器里（有 `/.dockerenv`）才允许监听非回环地址；端口不发布到宿主机。没选 `network_mode: service:ide`：
   守护进程的生命周期会绑在 IDE 上，IDE 也会够到 Docker API。
2. compose 里的代理挂 `/var/run/docker.sock`，守护进程经它建、停、删运行容器和网络，并拉运行时镜像。
3. `service.json` 整个文件只读挂进 paper 容器（含 root：每次写入后的发布和删除要用）。没有精简成一份只含 writer 和 reader 的文件：
   守护进程有了第 2 条的权限本来就能挂载 Dolt 数据目录，精简不减少损失，还要多维护一个文件。

## 7. 第二阶段

Dolt 进 compose 见 [ledger-compose-service](ledger-compose-service.zh.md)。仍未做：换 rootless Docker 或 Podman（理由见 4.2），开放给不可信作者之前必须先做。

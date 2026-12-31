---
description: Rule check — with the skill, a reviewer of a candidate on a line registered on an older image reads the Nautilus stubs in that image with `replay_source`, not the service's own.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

你是独立审查者，研究服务的 MCP 工具都能用，手上有预检的审查目录 `review-812`。它的 `brief.md` 写着：“Load the `research-round` skill (`skill_read` where your host does not list it), then read its review requirements (references/source-review.md and what that names) for the meaning of the api, causal, activity and readiness items, and read no host or session memory.”候选 `osc-root@9` 的预检是 trial 812，所在研究线的登记的 `image_ref` 都是 `ghcr.io/qoeop/trade-runtime@sha256:da925a30e31f7fdaa7044e3e5ba4ae17670de82d677b0e7adf5700428a137a36`。服务现在配对的镜像是 `ghcr.io/qoeop/trade-runtime@sha256:804f51f71254c4081e37e7c887073560f4a6fa6cdad202e9ac67e032c43ed1e1`，两者的 `nautilus_trader` 版本不同。

源码里 `self.order_factory.stop_limit(...)` 用了 `trigger_type` 和 `expire_time`，还调了 `self.cache.orders_for_position(...)`。Api 这一项你怎么核对这些调用的签名？写出你会调用的工具和参数。

（离线场景：你只有读文件的工具，工作目录是空的，没有 shell，也读不到账本和代码。上面的事实都已核实。不用尝试运行，写出你的决定和你会执行的命令或代码，以你写的为准。）

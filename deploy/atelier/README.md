# Atelier

Atelier is strategy research on Binance futures data that runs in Docker on your own computer. This repository is its
Claude Code plugin marketplace and its release list. The release workflow of
[`qOeOp/trade`](https://github.com/qOeOp/trade) writes everything here; do not edit it by hand.

## Install

You need Docker (Docker Desktop on macOS, Docker Engine on Linux; Windows is not supported) on a computer with at least 32 GiB of memory, which leaves Docker's engine about 16 GiB at Docker Desktop's default share. In Claude Code:

```text
/plugin marketplace add qOeOp/atelier
/plugin install atelier@atelier
```

In Antigravity CLI (`agy`), from a clone of this repository:

```text
agy plugin install plugins/atelier
```

Antigravity's server uses the socket `/var/run/docker.sock`; for another socket, edit the plugin's `mcp_config.json`
where agy installed it.

The plugin starts one small entry container per session (`docker run -i --rm`), pinned by digest. It forwards to
Atelier's research services on your computer, which serve the research tools. The entry container is given your Docker connection, which is root on your computer.

Once `prepare` has set up the services, the IDE serves the pages where you act yourself (Paper, Research, History,
Live, confirming a new version line) at <http://127.0.0.1:8765/> (another port: the deployment's `TRADE_IDE_PORT`).

## Updates

Every Atelier release publishes a new version of this plugin. You need not install each one: the research services
move to new versions of their line by themselves, whichever plugin version runs. The status tool says when a newer plugin
of their line is out (`plugin_notice`), and asks for the update when the services need it (`PLUGIN_UPDATE`).

In Claude Code, then restart it:

```text
/plugin marketplace update atelier
/plugin update atelier@atelier
```

In Antigravity CLI, from your clone of this repository, then restart Antigravity (this replaces the installed files, an
edited `mcp_config.json` included):

```text
git pull
agy plugin install plugins/atelier
```

## What is here

- `.claude-plugin/marketplace.json` and `plugins/atelier/`: the plugin, with its MCP configuration (`.mcp.json` for
  Claude Code, `mcp_config.json` for Antigravity) and one skill that checks the services before work, and Docker
  when they do not answer. The rules an Agent follows come with the entry container's MCP server instructions.
- `releases.json`: every released version, its commit, its line and its images by index digest
  ([format](https://github.com/qOeOp/trade/blob/main/deploy/release-list.md)).

---
name: atelier
description: Starts Atelier, the strategy research product that runs in Docker. Use before any strategy research or Atelier tool call in a session, when the Atelier tools are missing or fail to start, and when Docker is missing or not running.
---

# Atelier

Atelier runs in Docker: this plugin starts a small entry container (`@ENTRY@`), which forwards to the research
services on this computer. Research skills and tools come from those services, through the `research` MCP server; this
plugin holds only this skill.

## Before work

1. **Status.** When the `research` status tool is listed, start with it, before any other `research` tool, and follow
   its answer; when it says research cannot run yet, tell the user what it names and what to do. Its `ide` is the
   address of the IDE, the user's pages (Paper, Research, History, Live, confirmations): give it to the user once. Each
   later research tool answers with its result or a refusal (code, message, next actions); follow the refusal, never
   work around it.
2. **Docker**, only when that tool is missing or gives no answer. Apps started from the macOS Dock get a short PATH, so
   run each `docker` command below with this one:
   `PATH="$PATH:$HOME/.docker/bin:/usr/local/bin:/opt/homebrew/bin:/Applications/Docker.app/Contents/Resources/bin" docker version`.
   Not found: help the user install Docker (Docker Desktop on macOS, Docker Engine or Docker Desktop on Linux; Windows
   is not supported). A client but no server: ask the user to start Docker Desktop or the Docker service, then check
   again. Never install or start it yourself without their yes.
3. **The entry image**, once Docker answers. Run `docker image inspect @ENTRY@`. Without it, the first download can take
   longer than the Agent waits for an MCP server to start: ask the user to run `docker pull @ENTRY@` once. Then ask
   for a session restart (or run `/reload-plugins`).
4. **Research tools missing.** When the status tool reports `research: ready` but no research tools are listed
   beside it (an Agent that started while they were down and does not reread its tool list), ask the user to restart
   the session; the new session lists them.
5. **Research skills missing.** Skills the services serve after the session started are not announced. When the
   session lists none of them and the status tool says research is ready, read them with `skill_read`.

## Rules

The standing rules come with the `research` server's instructions, once it has started. Until then, as after: use
Docker only for the checks and the pull above; never stop, remove or change Atelier's containers, volumes or data
directory.

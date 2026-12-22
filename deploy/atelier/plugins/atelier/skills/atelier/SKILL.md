---
name: atelier
description: Starts Atelier, the strategy research product that runs in Docker. Use before any strategy research or Atelier tool call in a session, when the Atelier tools are missing or fail to start, and when Docker is missing or not running.
---

# Atelier

Atelier runs in Docker: this plugin starts a small entry container (`@ENTRY@`), which forwards to the research
services on this computer. Research skills and tools come from those services, through the `research` MCP server; this
plugin holds only this skill.

## Before work

1. **Docker.** Run `docker version`. When `docker` is not found, look for it outside your PATH (apps started from the
   macOS Dock get a short one): `/usr/local/bin`, `~/.docker/bin`, `/opt/homebrew/bin`,
   `/Applications/Docker.app/Contents/Resources/bin`; use the one you find. Only without any client, help the user
   install Docker: Docker Desktop on macOS, Docker Engine (or Docker Desktop) on Linux; Windows is not supported.
   With a client but no server, ask the user to start Docker Desktop or the Docker service, then check again. Never install or start it yourself without their yes.
2. **The entry image.** When the `research` tools are missing, run `docker image inspect @ENTRY@`. Without it, the
   first download can take longer than the Agent waits for an MCP server to start: ask the user to run
   `docker pull @ENTRY@` once, then restart the session (or run `/reload-plugins`).
3. **Status.** Call the `research` status tool before any other `research` tool and follow its answer; when it says
   research cannot run yet, tell the user what it names and what to do. Its `ide` is the address of the IDE, the
   user's pages (Paper, Research, History, Live, confirmations): give it to the user once. Each
   later research tool answers with its result or a refusal (code, message, next actions); follow the refusal, never
   work around it.
4. **Research tools missing.** When the status tool reports `research: ready` but no research tools are listed
   beside it (an Agent that started while they were down and does not reread its tool list), ask the user to restart
   the session; the new session lists them.
5. **Research skills missing.** Skills the services serve after the session started are not announced. When the
   session lists none of them and the status tool says research is ready, read them with `skill_read`.

## Rules

The standing rules come with the `research` server's instructions, once it has started. Until then, as after: use
Docker only for the checks and the pull above; never stop, remove or change Atelier's containers, volumes or data
directory.

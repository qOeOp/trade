---
name: atelier
description: Starts Atelier, the strategy research product that runs in Docker, and states its standing rules. Use before any strategy research or Atelier tool call in a session, when the Atelier tools are missing or fail to start, when Docker is missing or not running, and before anything that touches real orders, exchange credentials, publishing the ledger or moving to a new version line.
---

# Atelier

Atelier runs in Docker: this plugin starts a small entry container (`@ENTRY@`), which forwards to the research
services on this computer. Research skills and tools come from those services, through the `atelier` MCP server; this
plugin holds only this skill.

## Before work

1. **Docker.** Run `docker version`. When `docker` is not found, look for it outside your PATH (apps started from the
   macOS Dock get a short one): `/usr/local/bin`, `~/.docker/bin`, `/opt/homebrew/bin`,
   `/Applications/Docker.app/Contents/Resources/bin`; use the one you find. Only without any client, help the user
   install Docker: Docker Desktop on macOS, Docker Engine (or Docker Desktop) on Linux; Windows is not supported. With a client but no server, ask the user to start
   Docker Desktop or the Docker service, then check again. Never install or start it yourself without their yes.
2. **The entry image.** When the `atelier` tools are missing, run `docker image inspect @ENTRY@`. Without it, the
   first download can take longer than the Agent waits for an MCP server to start: ask the user to run
   `docker pull @ENTRY@` once, then restart the session (or run `/reload-plugins`).
3. **Status.** Call the `atelier` status tool before any other `atelier` tool and follow its answer; when it says
   research cannot run yet, tell the user what it names and what to do. Each
   later research tool answers with its result or a refusal (code, message, next actions); follow the refusal, never
   work around it.
4. **Research tools missing.** When the status tool reports `research: ready` but no research tools are listed
   beside it (an Agent that started while they were down and does not reread its tool list), ask the user to restart
   the session; the new session lists them.
5. **Research skills missing.** Skills the services serve after the session started are not announced. When the
   session lists none of them and the status tool says research is ready, read them with `skill_read`.

## Rules

- **Only the user.** These are the user's own acts, confirmed by the user on the IDE's pages, never by a tool call or
  by you: anything on a real exchange account (starting Live, placing, changing or cancelling an order), reading or
  writing an exchange credential, publishing the ledger to DoltHub, moving to a new version line (it ends the current
  line's ledger and Paper runs), creating or resetting the ledger in use. When a tool asks for a confirmation in the
  IDE, tell the user which page and stop.
- **Never act for the user in the IDE.** Do not read the IDE's home page or its token, and do not open, click or call
  its confirmation pages, with a browser or otherwise.
- **The Docker connection is root.** The entry container holds it; use Docker only as this skill says (check it,
  inspect and pull the entry image). Never stop, remove or change Atelier's containers, volumes or data directory.
- **Research goes through the `atelier` tools only.** Never write the research ledger any other way.
- **Outside sources.** Data API keys stay in the user's environment: read one by name inside the command that uses it,
  never print or store it.
- **A product defect** is reported, not fixed: write a short report (what ran, what it answered, what was expected)
  that the user can paste into an issue of `qOeOp/trade`; filing it is the user's decision.

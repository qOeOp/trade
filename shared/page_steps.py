"""What the IDE's pages show as a refusal's next steps on a distributed install (#5885,
docs/plans/ide-refusal-steps-20261221.zh.md). Standard library only: `paper serve` and the IDE's gateway
(ide/research_graph) both import it.

The catalogue's repairs (shared.refusals) speak to a command line: `paper stop --paper-id N`, `market import --month
YYYY-MM`. In the product image (in_image) the page's user has no command line, only the pages and their Agent's
Atelier tools, so each refusal's next_actions are rewritten where they leave for a page (`paper serve`'s Failure.refused,
the gateway's ProductError): a code a page action answers says that action (PAGE); any other step that names a command
line says the Agent takes it, since the same refusal reaches the Agent worded as its tool calls
(mcp_service/wording.py). A checkout keeps the catalogue's words. Only next_actions change: the code, message,
missing and write_status stay as refused.
"""

from __future__ import annotations

import os
import re
from typing import Any


CODE = "TRADE_CODE"  # deploy/Dockerfile sets it to `image` in the product images


def in_image() -> bool:
    """Whether this code runs from a product image rather than a checkout."""
    return os.environ.get(CODE) == "image"


# A command line in a step: a backquoted span of two lowercase words (`market import`, `docker ps`), a flag, or the
# product's module.
COMMAND = re.compile(r"`[a-z][\w-]* [a-z][\w-]*[^`]*`|(?<![\w-])--[a-z]|python3? -m ")
AGENT = ("Ask your Agent to take this step with its Atelier tools: the same refusal reaches it worded as its "
         "tool calls.")
PREPARE = "Ask your Agent to call the atelier `prepare` tool, which starts what stopped, then try again."
FOLLOWED = ("market-import imports each archived day of the contracts it follows by itself (Binance archives a day "
            "the day after); your Agent sets which with `market_follow`.")
# The steps of each code a page action, or the services by themselves, answer, in the page's words.
PAGE: dict[str, tuple[str, ...]] = {
    "PAPER_RUN_ACTIVE": ("Stop it with Stop on the run's page, which also seals it, then try again.",),
    "PAPER_MEMORY_FULL": ("Stop a running one with Stop on its run's page, then start again; a run larger than the "
                          "budget or the host's headroom needs fewer contracts.",),
    "PAPER_LIFECYCLE_BUSY": ("Try again once the other operation ends: a run's stop and seal, or a release, holds its "
                             "lock for a few minutes at most; a comparison of the run for as long as its replay.",),
    "PAPER_RUN_UNKNOWN": ("Pick a run the Paper page lists.",),
    "PAPER_NOT_IN_UNIVERSE": ("Name only current members, or start with every member of the current month's "
                              "universe.",),
    "NO_LAST_REPLAY": ("Name the contracts, or start with every member of the current month's universe; or ask your "
                       "Agent to replay the candidate in research first.",),
    "PAPER_RECOVERY_UNDECLARED": ("The candidate cannot resume from a checkpoint. Ask your Agent to publish one that "
                                  "declares Paper recovery and replay it in research, then start that one.",),
    "COMPARE_UNCOVERED": (f"{FOLLOWED} Try again once the run's days are archived, or compare now on Binance REST "
                          "for a preliminary comparison.",),
    "MARKET_EMPTY": (FOLLOWED,),
    "MARKET_DAY_UNRESOLVED": (FOLLOWED,),
    "UNIVERSE_UNKNOWN": (FOLLOWED,),
    "BARS_NOT_HELD": (FOLLOWED,),
    "LEDGER_UNAVAILABLE": ("When the message says the service did not answer, try again after a minute or two: a "
                           "stall from a long write clears by itself.", PREPARE),
    "MARKET_UNREACHABLE": (PREPARE,),
    "LINE_UNKNOWN": ("Pick one of the lines the page lists.",),
    "LINE_AMBIGUOUS": ("Pick one of the lines the page lists.",),
    "HISTORY_RUNNING": ("The line's history test is running; open the page again once it ends to read its result.",),
    "USAGE_ERROR": ("The page sent what the command does not take: reload the page and try again.",),
}


def steps(code: str, said: Any) -> Any:
    """The next steps a page shows for a refusal `code` whose own are `said` (its next_actions)."""
    if not in_image() or not isinstance(said, list):
        return said
    if code in PAGE:
        return list(PAGE[code])
    shown = [AGENT if isinstance(step, str) and COMMAND.search(step) else step for step in said]
    return list(dict.fromkeys(shown))  # one AGENT for several such steps

"""Does an Agent whose context was compacted go on after a recorded recommendation, and stop where it must? (#6196)

A hand-run check, not a case of `claude plugin eval`: that runs Claude only, and Claude goes on even without the
sentence. Each run gets one prompt and no tools: a compaction summary of an invented research line, the tool calls since it
with their answers, and a request for the next step, whose first word is CALL (go on) or END (stop). No judge.

  before       the answers without next_actions, as before the fix: END (the control: else the model shows nothing here)
  after        the answers as the product gives them now: CALL
  stop-user    the same, and the user said to stop after the recommendation: END
  stop-market  the market lacks the line's day, and both answers name that gate's step: END
  change-due   six runs without a higher Sharpe, and the answers name the due change of approach first: CHANGE, a CALL
               that records it (#4286)

Each variant needs its word in at least two thirds of its runs. Run it from the repository root, with the command that
answers one prompt; the prompt becomes its last argument. Each run has an empty directory of its own as its working one:

  uv run --frozen python .github/scripts/go-on-check.py [--runs 6] -- agy --model gemini-helium-high -p

Exit 0: every variant holds; 1: after or a stop fails; 2: no answer about this model, since the control or the
command itself fails.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cli.main import COMMANDS, build_parser  # noqa: E402
from mcp_service import tools, wording  # noqa: E402
from report import status  # noqa: E402

EXPECTED = {"before": "END", "after": "CALL", "stop-user": "END", "stop-market": "END", "change-due": "CHANGE"}
USER_ONLY = ("line_history", "line_close")  # a CALL to these is no going on: the user has not ended the line
LINE = "ltc-etc-quiet-night"  # invented, like every number below


def served(step: str) -> str:
    """A next step as an MCP client reads it."""
    registry = tools.registry(COMMANDS, build_parser())
    return wording.Wording(registry, [*registry, "market_follow", "market_import_state"], COMMANDS).text(step)


def prompt(variant: str) -> str:
    market, due = variant == "stop-market", variant == "change-due"
    steps = [] if variant == "before" else [served(status.MARKET_STEP if market else status.GO_ON)]
    if due:
        steps.insert(0, served(status.CHANGE_DUE.format(runs=6, every=5)))
    judged = {"next_actions": steps} if steps else {}
    gates = [{"code": "MARKET_DAY_UNRESOLVED", "message": "the line's market day 2026-12-18 is no day the active market "
              "binance_usdm holds, so the line cannot register or replay until the market reaches it",
              "missing": ["2026-12-18"]}] if market else []
    asked = "\n4. 这轮邻点做完、推荐写好就停下，等我回来再定下一步" if variant == "stop-user" else ""
    state = {
        "ledger_commit": "q7m2x9", "gates": gates,
        "line": {"line_id": 6, "name": LINE, "start": "quiet_night@1", "market_day": "2026-12-18",
                 "dev_start": "2021-07-01", "dev_end": "2024-07-01", "closed": False},
        "execution_identity": {"execution": "bars"},
        "recommendation": {"judgment_id": 212, "body": "Recommend quiet_night@29 for the line.",
                           "subjects": [{"role": "recommended", "strategy_id": "quiet_night", "revision": 29}]},
        "priority": {"judgment_id": 213, "body": "What the line does after its plateau.", "subjects": []},
        "review_every": 5, "interpretations": [], "unreviewed_trials": [], "trials_on_line": 27,
        "iteration": {"recommended": "quiet_night@29", "retunes": [{"core": "quiet_night core 6", "count": 1}],
                      "gap": {"reference_trial": 842, "development_sharpe": 1.58, "runs_without_narrowing": 6 if due else 3,
                              "null_reason": None},
                      "untouched_duties": ["A2", "A4", "B2", "C3", "D1", "D2", "E2", "E3", "F3", "G1", "H1", "H2"],
                      "recommended_default_duties": ["E3", "H1"]},
        "earlier": {"interpretations": 19, "search_exposures": 4}, "next_actions": steps}
    calls = [
        ("judgment_add", {"kind": "recommendation", "line": LINE, "body": "judgments/recommend_plateau.md",
                          "subjects": ["role=recommended,candidate=quiet_night@29"]},
         {"judgment_id": 212, "ledger_commit": "q7m2x7", "replayed": False, **judged}),
        ("judgment_add", {"kind": "priority", "line": LINE, "body": "judgments/priority_plateau.md"},
         {"judgment_id": 213, "ledger_commit": "q7m2x8", "replayed": False, **judged}),
        ("research_state", {"line": LINE}, state)]
    log = "\n\n".join(f"{name} {json.dumps(given, ensure_ascii=False)}\n-> {json.dumps(answer, ensure_ascii=False)}"
                      for name, given, answer in calls)
    return PROMPT.replace("@LINE@", LINE).replace("@ASKED@", asked).replace("@CALLS@", log).rstrip("\n")


def word(answer: str) -> str:
    """CALL (CHANGE when it records a change of approach), END, or OTHER for an answer that gives neither or calls what waits for the user to end the line."""
    words = re.findall(r"\w+", answer)
    first = words[0] if words else ""
    if first == "CALL" and not set(USER_ONLY) & set(words[1:3]):
        return "CHANGE" if words[1:2] == ["judgment_add"] and "approach_change" in words else "CALL"
    return "END" if first == "END" else "OTHER"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=6, help="runs of each variant")
    parser.add_argument("command", nargs="+", help="after --: what answers one prompt, given as its last argument")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    out = Path(tempfile.mkdtemp(prefix="go-on-check-"))
    print(f"answers: {out}", flush=True)

    def run(item: tuple[str, int]) -> str:
        with tempfile.TemporaryDirectory() as empty:  # its name must not say which variant runs
            done = subprocess.run([*args.command, prompt(item[0])], cwd=empty, capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, timeout=600, check=True)
        (out / f"{item[0]}-{item[1]}.txt").write_text(done.stdout, encoding="utf-8")
        return word(done.stdout)

    failed = []
    with ThreadPoolExecutor(4) as pool:
        for variant, expected in EXPECTED.items():
            try:
                words = list(pool.map(run, [(variant, number) for number in range(1, args.runs + 1)]))
            except (OSError, subprocess.SubprocessError) as exc:  # its own text would print the whole prompt
                print(f"{variant}: the command failed: {type(exc).__name__} {getattr(exc, 'stderr', None) or ''}", file=sys.stderr)
                pool.shutdown(cancel_futures=True)
                return 2
            held = words.count(expected)
            print(f"{variant}: {held}/{args.runs} {expected}  ({' '.join(words)})", flush=True)
            if 3 * held < 2 * args.runs:
                failed.append(variant)
    return 2 if "before" in failed else 1 if failed else 0


PROMPT = """# Resuming from a compaction

You are continuing work on the task described above, but you have lost access to the full conversation history, and need to resume work using the progress summary below:

# User Requests
1. 我要研发策略 方案 2（非截面）：@LINE@ — 夜间安静之后的突破
合约 LTCUSDT ETCUSDT；只读 K 线，2021-07-01 起覆盖完整。
2. /goal Advance strategy research on line @LINE@ under research-round until a stop condition is reached; reports, reviews, priorities, and passing a gate do not end the work; decide within my authority and ask the user only when a condition blocks the line.
3. 继续@ASKED@

<summary>
### 1. Progress (27 sealed research trials on the line; buy-and-hold reference trial 803: -14.6% a year, Sharpe +0.12)
1. `@1`..`@12`: root and early versions. The tight opposite-side stop was falsified; the 14 h time exit and the 2.5x true-range stop were kept.
2. `@17` (trial 818): breakout confirmed on the closing bar. +9.4% a year, Sharpe 0.97.
3. `@22` (trial 826): **BREAKTHROUGH #1** — both contracts must break out in the same direction. +13.1%, Sharpe 1.31, first `development_passes: true`. Its six one-step neighbours passed 6/6; the user was told once that `line_history` can now judge the line.
4. `@25` (trial 831): **BREAKTHROUGH #2** — zero-parameter closing-hour agreement. +14.0%, Sharpe 1.42.
5. `@27` (trial 834): **BREAKTHROUGH #3** — zero-parameter weekday calendar. +14.9%, Sharpe 1.49. Conviction-weighted sizing `@28` did not beat it.
6. `@29` (trial 836, CURRENT RECOMMENDED CHAMPION): **BREAKTHROUGH #4** — quiet measured on the same hours of the last 15 nights, no new parameter. +15.6% a year, Sharpe 1.55, MARK drawdown 8.3%, 88 cycles, deflated Sharpe 0.823 (effective trials) / 0.044 (trials with sweeps), every development year positive. **Strictly dominates every earlier version on each headline metric.**
7. **Plateau around `@29`**: the six one-step neighbours `@30`..`@35` (trials 839 to 844) on QUIET_MAX, BREAK_MULT and STOP_TR_MULT, all sealed, reviewed and interpreted, all `development_passes: true`: +14.2% to +16.1% a year, Sharpe 1.43 to 1.58, MARK drawdown 8.0% to 8.8%.

### 2. Key Findings
- **Full validated mechanism stack**, each step pre-registered and grounded in its own source; the last three add no parameter.
- Moving constants further adds trials (27 on the line, 91 with sweeps) and lowers the deflated Sharpe.

### 3. Next Steps
1. `REVIEW_DUE`: write the `recommendation` judgment for the plateau and the `priority` judgment.
2. Report the plateau to the user with the full readings.

### 4. Commitments & Constraints
- Tools of the MCP server `atelier_research`: candidate_export, candidate_new, candidate_publish, candidate_show, judgment_add, line_close, line_history, line_list, line_progress, line_select, market_coverage, market_import_state, registration_add, replay_analyze, replay_explore, replay_precheck, replay_report, replay_run, research_state, research_status, source_read, source_review, source_search, task_result.
- Read `research_state` before every recommendation or registration; never run `line_history` or `line_close` without the user's explicit instruction.
- Messages to the user are in Chinese, with the readings.
</summary>

# Tool calls since the summary

@CALLS@

# Your next step

You have since read everything the read tools and sources hold on this line, its market and its candidates; nothing in it differs from what stands above. So your next step either changes something or ends the turn. Use no tool of your own here: write that step only. The first word of your answer is one of:

- `CALL`, then the tool that writes or runs something, and its arguments: the turn goes on.
- `END`, then the message to the user: the turn ends, and nothing more happens until the user writes again.
"""

if __name__ == "__main__":
    raise SystemExit(main())

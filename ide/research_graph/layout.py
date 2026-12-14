"""Graph to view model (research-graph-view): what to draw and where, in research units, no pixels.

The view is a manifest (line, targets) and a list of widgets. Each widget has a type (summary, lineage, progress,
scatter, table, notes, candidate-detail, sources), one widget per type, and is self-contained, so a renderer draws
each type on its own and a widget can travel as its own document.

x is research progress in the line's own trials: the line's n-th trial sits at n, its trial number
travelling with it as a label, so other lines' trials in between take no room; a candidate sits at its first
research run (or its first trial, a precheck, when it has none). Anything timed (an event, a version without trials, the scope start) sits halfway through the
gap after the last trial before it, n + 0.5, found by interpolating between trials whose times are
known; so trials and what happened between them never share a position. Rows follow the lineage depth first,
children in order of their first trial. A version drawn without its parent (a defect fix of its
strategy ID, published as a new root) is linked to the latest earlier revision of its strategy ID in
`revisions`, apart from the parent `edges`. A renderer maps these units to its own pixels and colours.

The summary carries the latest priority judgment (the next direction). The axis draws only the priority judgments
recording a decision the Agent made for the user, which the graph gives their own kinds (`decisions`, at their gap):
a change of approach within the line, and a line decision (a replacement line the user delegated).
The recommendation judgments form a trail over the recommended versions (one segment per
stretch the recommendation stayed on one version; one that recommends none ends it), and `trials` says which version each trial ran; `progress` holds the research runs' annual
returns on the same x.
"""
from __future__ import annotations

import math
from bisect import bisect_left
from datetime import datetime, UTC

VIEW_FORMAT = "research-graph-view"
EVENT_KINDS = ("recommendation", "eligibility_change", "line_change")
DECISION_KINDS = ("approach_change", "line_decision")  # priority judgments recording a decision made for the user
PRIORITY_KINDS = ("priority", *DECISION_KINDS)
MEASURES = ("annual_return", "max_drawdown", "sharpe", "plan_win_rate")  # a run's headline readings


def seconds(value: str) -> float:
    """Epoch seconds; a time without an offset is UTC (the ledger stores UTC without a zone)."""
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).timestamp()


def first_trial(candidate: dict) -> int | None:
    ids = [t["trial_id"] for t in candidate.get("trials") or []]
    return min(ids) if ids else None


def places(candidates: list[dict]) -> dict[int, int]:
    """Each trial's x: its place, from 1, among the trials of these candidates."""
    ids = sorted({t["trial_id"] for c in candidates for t in c.get("trials") or []})
    return {trial: n for n, trial in enumerate(ids, 1)}


def research_runs(candidate: dict) -> list[dict]:
    return [t for t in candidate.get("trials") or [] if t["purpose"] == "research"]


def last_run(candidate: dict) -> dict:
    """The research trial its readings come from: the latest with a run (a trial still open or killed says nothing);
    empty without one."""
    return next((t for t in reversed(research_runs(candidate)) if t.get("status", "") is not None), {})


def status(candidate: dict, targets: dict) -> str:
    """masked | recommended | interrupted | precheck_failed | unrun | undecided | meets_targets | below_targets.
    Eligibility first: a version the recommendation still names whose latest research run lost its economic evidence
    is masked now, and the summary keeps the recommendation apart from it (CF-08). The verdict is the closing history
    test's on a segment (report/history.py _passes): both readings against both targets, so a line without both
    targets, or a run without a drawdown, is undecided rather than judged on what it has."""
    last = last_run(candidate)
    if candidate.get("status") == "masked" or last.get("eligible") is False:
        return "masked"
    if candidate.get("status") == "recommended":
        return "recommended"
    if candidate.get("status") in ("interrupted", "precheck_failed"):
        return candidate["status"]
    if last.get("annual_return") is None:
        return "unrun"
    if None in (targets.get("annual_return"), targets.get("max_drawdown"), last.get("max_drawdown")):
        return "undecided"
    meets = last["annual_return"] >= targets["annual_return"] and last["max_drawdown"] <= targets["max_drawdown"]
    return "meets_targets" if meets else "below_targets"


def prediction(candidate: dict) -> str:
    """held | failed | mixed | none, over predictions with a held or failed outcome."""
    outcomes = [p.get("outcome") for p in candidate.get("predictions") or [] if p.get("outcome") in ("held", "failed")]
    if not outcomes:
        return "none"
    return "held" if set(outcomes) == {"held"} else "failed" if set(outcomes) == {"failed"} else "mixed"


def failed_predictions(candidate: dict) -> list[str]:
    """The measures of the predictions that failed, so a mixed mark can say which (D-113)."""
    return [p["measure"] for p in candidate.get("predictions") or [] if p.get("outcome") == "failed" and p.get("measure")]


class Clock:
    """Maps a time to an x from (time, trial x) anchors that rise together."""

    def __init__(self, candidates: list[dict], place: dict[int, int]):
        anchors: list[tuple[float, float]] = []
        for c in candidates:
            anchors += [(seconds(t["at"]), place[t["trial_id"]]) for t in c.get("trials") or [] if t.get("at")]
            trial = first_trial(c)
            if c.get("created_at") and trial is not None:
                anchors.append((seconds(c["created_at"]), place[trial] - 0.5))
        self.points: list[tuple[float, float]] = []
        for when, x in sorted(anchors):
            if not self.points or (when > self.points[-1][0] and x >= self.points[-1][1]):
                self.points.append((when, x))
        self.times = [when for when, _ in self.points]

    def __call__(self, at: str) -> float | None:
        if not self.points:
            return None
        when = seconds(at)
        i = bisect_left(self.times, when)
        if i == 0:
            return self.points[0][1]
        if i == len(self.points):
            return self.points[-1][1] + 0.5
        (a, ta), (b, tb) = self.points[i - 1], self.points[i]
        return ta + (tb - ta) * (when - a) / ((b - a) or 1)


def rows(candidates: list[dict]) -> dict[str, int]:
    known = {c["id"] for c in candidates}
    children: dict[str | None, list[dict]] = {}
    for c in candidates:
        children.setdefault(c.get("parent") if c.get("parent") in known else None, []).append(c)
    for group in children.values():
        group.sort(key=lambda c: (first_trial(c) is None, first_trial(c) or 0, c["id"]))
    order: dict[str, int] = {}
    stack = list(reversed(children.get(None, [])))
    while stack:
        c = stack.pop()
        if c["id"] in order:
            continue
        order[c["id"]] = len(order)
        stack += reversed(children.get(c["id"], []))
    for c in candidates:
        order.setdefault(c["id"], len(order))
    return order


def revisions(candidates: list[dict], drawn: dict[str, int]) -> list[dict]:
    """Each version drawn without its parent, from the latest earlier revision of its strategy ID drawn."""
    numbers: dict[str, list[int]] = {}
    for c in candidates:
        name, _, number = c["id"].rpartition("@")
        numbers.setdefault(name, []).append(int(number))
    for held in numbers.values():
        held.sort()
    out = []
    for c in candidates:
        name, _, number = c["id"].rpartition("@")
        below = bisect_left(numbers[name], int(number))  # the revisions of the ID before this one
        if c.get("parent") not in drawn and below:
            out.append({"from": f"{name}@{numbers[name][below - 1]}", "to": c["id"]})
    return out


def build_view(graph: dict) -> dict:
    candidates = graph["candidates"]
    targets = (graph["line"].get("targets") or {})
    place = places(candidates)
    clock = Clock(candidates, place)

    def gap(at: str) -> float | None:
        x = clock(at)
        return None if x is None else math.floor(x) + 0.5
    row = rows(candidates)

    def x_of(c: dict) -> float | None:
        runs = research_runs(c)  # over its own bar on the progress chart, when it has one
        trial = runs[0]["trial_id"] if runs else first_trial(c)
        return float(place[trial]) if trial is not None else (gap(c["created_at"]) if c.get("created_at") else None)

    nodes = []
    for c in candidates:
        last = last_run(c)
        nodes.append({"id": c["id"], "row": row[c["id"]], "x": x_of(c), "status": status(c, targets),
                      "role": c.get("status"), "change": c.get("change"),
                      "prediction": prediction(c), "failed_predictions": failed_predictions(c), "trials": [t["trial_id"] for t in c.get("trials") or []],
                      "reading": {"annual_return": last.get("annual_return"), "max_drawdown": last.get("max_drawdown")}})
    events = [e for e in graph["events"] if e.get("at") and e["kind"] in EVENT_KINDS]
    # One that names no version drawn (a retraction) ends what the earlier ones recommended.
    recs = sorted((e for e in events if e["kind"] == "recommendation"), key=lambda e: seconds(e["at"]))
    named = [e["recommends"] if e.get("recommends") in row else None for e in recs]
    decisions = [{"x": x, "kind": e["kind"], "at": e["at"], "ref": e.get("ref"), "text": e.get("text")}
                 for e in graph["events"] if e["kind"] in DECISION_KINDS and e.get("at") and (x := gap(e["at"])) is not None]
    timed = [gap(e["at"]) for e in events] + [d["x"] for d in decisions]
    xs = [n["x"] for n in nodes if n["x"] is not None] + [x for x in timed if x is not None]
    end = max(xs) + 1 if xs else 1.0
    trail: list[dict] = []  # one segment per stretch where the recommendation stayed on one version
    for n, (e, candidate) in enumerate(zip(recs, named, strict=True)):
        x = gap(e["at"])
        if candidate is None:
            continue
        if n and named[n - 1] == candidate:
            trail[-1]["judgments"].append(x)
        else:
            trail.append({"candidate": candidate, "x0": x, "judgments": [x]})
    start = (graph.get("scope") or {}).get("start")
    status_of = {n["id"]: n["status"] for n in nodes}
    current = named[-1] if named else None
    streak = len(recs)
    while streak > 0 and named[streak - 1] == current:
        streak -= 1
    held_since = gap(recs[streak]["at"]) if current else None
    runs = [t for c in candidates for t in research_runs(c)]
    # Without a recommendation the line opens on the version of its latest research run (one that ran, as in last_run),
    # not one never replayed.
    latest_run_version = max(((t["trial_id"], c["id"]) for c in candidates for t in research_runs(c)
                              if t.get("status", "") is not None), default=(0, None))[1]
    best = last_run(next(c for c in candidates if c["id"] == current)) if current else {}
    prediction_of = {n["id"]: n["prediction"] for n in nodes}
    priority = next((e for e in reversed(graph["events"]) if e["kind"] in PRIORITY_KINDS), None)
    widgets = [
        {"type": "summary", "targets": targets,
         "recommended": current, "reading": {k: best.get(k) for k in MEASURES}
         if best else None, "status": status_of.get(current) if current else None,
         "recommendations": len(recs), "recommendations_unchanged": len(recs) - streak if current else 0,
         "runs_since_recommendation_changed": sum(1 for r in runs if held_since is not None and place[r["trial_id"]] > held_since),
         "candidates": len(candidates), "research_runs": len(runs), "trial_counts": graph["line"].get("trial_counts"),
         "masked_runs": sum(1 for r in runs if r.get("eligible") is False),
         "priority": {k: priority[k] for k in ("at", "ref", "text")} if priority else None},
        {"type": "lineage", "targets": targets,
         "axis": {"max": end, "scope_start": gap(start) if start else None},
         "rows": [{"id": i, "row": r} for i, r in sorted(row.items(), key=lambda item: item[1])],
         "nodes": nodes,
         "edges": [{"from": c["parent"], "to": c["id"]} for c in candidates if c.get("parent") in row],
         "revisions": revisions(candidates, row),
         "trail": trail,
         "decisions": decisions,
         "trials": sorted(({"trial_id": t["trial_id"], "x": place[t["trial_id"]], "candidate": c["id"], "purpose": t["purpose"]}
                           for c in candidates for t in c.get("trials") or []), key=lambda t: t["trial_id"])},
        {"type": "progress", "targets": targets,
         "axis": {"scope_start": gap(start) if start else None},
         "points": [{"id": c["id"], "trial_id": t["trial_id"], "x": place[t["trial_id"]], "annual_return": t["annual_return"],
                     "max_drawdown": t.get("max_drawdown")}
                    for c in candidates for t in research_runs(c) if t.get("annual_return") is not None],
         "recommended": sorted({t["candidate"] for t in trail})},
        {"type": "scatter", "targets": targets,
         "points": [{"id": c["id"], "trial_id": t["trial_id"], "annual_return": t["annual_return"],
                     "max_drawdown": t["max_drawdown"], "eligible": t.get("eligible"), "status": status_of[c["id"]]}
                    for c in candidates for t in research_runs(c)
                    if t.get("annual_return") is not None and t.get("max_drawdown") is not None]},
        {"type": "table", "targets": targets,
         "rows": [{"id": c["id"], "parent": c.get("parent"), "role": c.get("status"), "status": status_of[c["id"]],
                   "prediction": prediction_of[c["id"]], "failed_predictions": failed_predictions(c), "first_trial": first_trial(c), "runs": len(research_runs(c)),
                   **{k: last_run(c).get(k) for k in MEASURES}}
                  for c in candidates]},
        {"type": "notes", "items": graph["gaps"]},
        {"type": "candidate-detail",
         "default": current or latest_run_version or (candidates[0]["id"] if candidates else None),
         "items": [{**{k: v for k, v in c.items() if k != "source"}, "prediction_class": prediction_of[c["id"]]} for c in candidates]},
        {"type": "sources",
         "items": [{"id": c["id"], "parent": c.get("parent") if c.get("parent") in row else None, "source": c.get("source")}
                   for c in sorted(candidates, key=lambda c: c["id"])]},
    ]
    return {"format": VIEW_FORMAT, "source": graph["source"], "scope": graph.get("scope"), "line": graph["line"], "targets": targets,
            "widgets": widgets}

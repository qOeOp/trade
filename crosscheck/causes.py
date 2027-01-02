"""Why an order group of a run differs from its replay's (crosscheck.comparison, whose module text gives the causes and
their order): what the product knows of the group's own span (attribute), then, for a bar the run missed or received
with other values, a second replay on the bars it received (judged), and, of what follows a late bar in a Paper run, one
that has each bar when the run did (followed)."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping, Sequence
from decimal import Decimal

from crosscheck import fed
from crosscheck.equity import MILLISECOND_NS, MINUTE_NS, text
from crosscheck.rows import Sent
from engine.config import symbol_of, utc_text
from engine.kline_events import LATE_NS


ON_TIME_NS = MINUTE_NS  # a decision or fill within one bar of its counterpart is on time
CAUSES = ("settlement", "late_bar", "late_aggregate", *fed.VALUES, "warmup", "contract_terms",
          "window_end", "entry_gate", "held", "unbooked_funding", "missing_bar", "bar_mismatch")  # in this order, those of judged() last
OWN_CAUSES = ("settlement", "window_end", "entry_gate", "unbooked_funding")  # read from the group's own orders, not from what lies near it
# A contract's bar evidence kinds, each counted as `<kind>_bars` in this order (the summary's). Each is a list or dict of
# bars(), except `published_late`: the live bars Binance sent more than LATE_NS after their close (its `sent`).
BAR_KINDS = ("missing", "late", "late_aggregate", "unknown", "side_down", "published_late", "early", "differing")
CAUSAL_BAR_KINDS = ("missing", "late", "late_aggregate", "differing")  # the bar kinds a group's cause and `first` read
STAGES = ("decision", "fill", "fee", "funding")  # a group's first difference is looked for in this order
WARMED_NS = 3 * MINUTE_NS  # after a resume, at the latest: its warm-up ends at one of the next minute boundaries
TRAIL_TERMS = ("trail", "activation", "trailing_offset", "trailing_offset_type")  # of an order's view (_view)


# A group's own times

def times(item: Mapping) -> list[int]:
    return [value for side in (item["run"], item["replay"]) if side
            for value in (side["init_ns"], (side["fill"] or {}).get("ts_ns")) if value is not None]


def span(group: Mapping) -> tuple[int, int]:
    """The first and last time a group's orders were sent or filled, on either side."""
    found = [value for item in group["orders"] for value in times(item)] or [group["at_ns"]]
    return min(found), max(found)


def arose(group: Mapping) -> int:
    """When a group's sides first parted: the earliest time of an order, or a fill, in which a pair differs. An order both
    sent and one side alone filled parts at that fill, not when it was sent; a fee alone (Live's own rates) parts nothing."""
    found = [at for item in group["orders"] if item["stage"] in ("decision", "fill") for side in (item["run"], item["replay"]) if side
             for at in [side["init_ns"] if item["stage"] == "decision" else (side["fill"] or {}).get("ts_ns")]
             if at is not None]
    return min(found, default=group["at_ns"])


def alone(group: Mapping, sides: tuple[str, ...]) -> bool:
    """The group's first difference is something only one of `sides` ("run_only", "replay_only") did."""
    if group["class"] in sides:
        return True
    first = group["first"]
    return first is not None and group["orders"][first]["class"] in sides


# Causes

def _within(closes: Sequence[int], since: int, until: int) -> Sequence[int]:
    """The sorted `closes` in (since, until]."""
    return closes[bisect_right(closes, since):bisect_right(closes, until)]


def _gated(group: Mapping, gate: Mapping) -> bool:
    """An entry gate, Live's (engine.live_connection) or Paper's (engine.paper_terms), changed this group: its run entry was sent after a hold, withdrawn
    or denied at a closed gate, decided as the replay's and filled otherwise, or the replay alone decided an entry Paper
    did not send (gate: {released, withdrawn, denied: run client order IDs; unsent: (instrument ID, decision time) of Paper's; withheld: client
    order IDs of the entries Paper ended unsent for the contract's halt, scheduled delisting or pool, or a contract's first data missing since the start, which it may have
    decided alone; missing: those of the entries it ended unsent while a longer kline had not come (engine.paper_klines); klines: the stamps of all that had
    not). Of the last only what not sending it explains, or waiting for a kline first: the replay decided within a minute from
    the stamp of one, and Paper later than the replay by no more than the minute of waiting and ON_TIME_NS, with the same size
    and prices."""
    entry = next((row for row in group["orders"] if row["run"] and row["run"]["order"] in gate.get("missing", ())), None)
    if entry is not None:
        if entry["class"] == "run_only" or entry["stage"] == "fill":
            return True
        run, replay = entry["run"], entry["replay"]
        return (entry["class"] == "time" and any(at <= replay["init_ns"] < at + MINUTE_NS for at in gate["klines"])
                and 0 < run["init_ns"] - replay["init_ns"] <= MINUTE_NS + ON_TIME_NS
                and all(run.get(term) == replay.get(term) for term in (
                    "qty", "price", "trigger", *(() if entry.get("trail_unknown") else TRAIL_TERMS))))
    gated = {*gate.get("withheld", ()), *gate.get("released", ()), *gate.get("withdrawn", ()), *gate.get("denied", ())}
    entry = next((row for row in group["orders"] if row["run"] and row["run"]["order"] in gated), None)
    if entry is not None:
        # Decided as the replay did, filled otherwise; what follows is its consequence.
        return entry["stage"] == "fill" or entry["class"] == "run_only" and entry["run"]["order"] in gate.get("withheld", ())
    return group["class"] == "replay_only" and any(
        abs(decided - row["replay"]["init_ns"]) <= ON_TIME_NS
        for row in group["orders"] if row["replay"]
        for instrument, decided in gate.get("unsent", ()) if instrument == group["instrument"])


def _settled(group: Mapping, delisted: Mapping[str, int]) -> bool:
    """Binance's settlement closed this group's run position, and the group agreed until its contract's delisting time:
    a replay closes the position then, by an order of its own, and the run some minutes later."""
    at = next((delisted[row["run"]["order"]] for row in group["orders"]
               if row["run"] and row["run"]["order"] in delisted), None)
    return (at is not None and group.get("first") is not None
            and min(times(group["orders"][group["first"]])) >= at - ON_TIME_NS)


def _unbooked_size(group: Mapping, unbooked: Iterable[Mapping], step: Decimal | None) -> Decimal | None:
    """The funding the run's account did not book before the group's entry was decided (settlements: {settlement_ns,
    funding}), when the group's first difference is that entry's quantity and differs the way that funding moves an
    equity-sized entry: larger on the run's side after a cost (negative funding), smaller after income, by no more
    notional than an entry of at most ENTRY_EQUITY_MULTIPLE times equity moves with it, plus one quantity step of
    rounding (`step`, the contract's size increment; unknown, None). Else None."""
    from engine.order_rules import ENTRY_EQUITY_MULTIPLE  # Nautilus, as late_aggregates
    row = group["orders"][group["first"]] if group["stage"] == "decision" and group.get("first") is not None else None
    if (row is None or step is None or row["class"] != "quantity" or row["role"] != "entry"
            or None in (row["run"]["qty"], row["replay"]["qty"])):
        return None
    owed = sum((item["funding"] for item in unbooked
                if item.get("funding") is not None and item["settlement_ns"] <= row["run"]["init_ns"]), Decimal(0))
    run_qty, replay_qty = Decimal(row["run"]["qty"]), Decimal(row["replay"]["qty"])
    price = Decimal(row["run"]["price"] or row["run"]["trigger"] or 0)
    within = abs(run_qty - replay_qty) * price <= ENTRY_EQUITY_MULTIPLE * abs(owed) + step * price
    return owed if owed != 0 and (run_qty > replay_qty) == (owed < 0) and price > 0 and within else None


def awaited(missing: Iterable[int], live: Iterable[int], paused: Iterable[tuple[int, int]]) -> dict[int, tuple[int, int]]:
    """The `missing` closes a contract's run was down in, each with when it had them, as `late` (comparison.bars): a resumed
    source is warmed on Binance's klines up to a minute boundary right after the resume (engine.paper_session), so it had
    them by its first live bar after it, WARMED_NS after the resume at most (`paused`: each [pause, resume]). A later one it never received."""
    ordered = sorted(live)
    found: dict[int, tuple[int, int]] = {}
    for pause, resume in paused:
        index = bisect_right(ordered, resume)
        came = min(ordered[index:index + 1] + [resume + WARMED_NS])
        found |= {close: (came, came) for close in missing if pause <= close < came}
    return found


def _waited(group: Mapping, bars: Mapping[int, tuple[int, int]]) -> bool:
    """A bar (close: when it came by the run's clock and by Binance's) was still on its way when the group's sides first
    parted, or came right before: when the first order in which they differ was decided, or filled when only that differs (an
    order it delayed can also miss what filled the other side's within the next bar; later both rest alike). It brings
    what the replay had at its close, so from then on the source knows the same: it moves what happens while it is missing, and no trade hours later (#6813)."""
    parted = [(time, clock, side["init_ns"]) for item in group["orders"] if item["stage"] in ("decision", "fill")
              for clock, side in enumerate((item["run"], item["replay"])) if side
              for time in [side["init_ns"] if item["stage"] == "decision" else (side["fill"] or {}).get("ts_ns")] if time is not None]
    if not parted:
        return False
    at, clock, sent = min(parted, key=lambda item: item[0])
    return any(close <= at <= came[clock] + LATE_NS or close <= sent <= came[clock] + LATE_NS and at <= came[clock] + ON_TIME_NS
               for close, came in bars.items())


def attribute(compared: list[dict], found: Mapping[str, dict], warmed: Mapping[str, dict],
              contract: Mapping[str, dict], start: int, end: int, gate: Mapping | None = None,
              received_rows: Mapping[str, Mapping[str, dict]] | None = None, held: int | None = None,
              interrupted: Mapping[str, list[tuple[int, int]]] | None = None,
              unbooked: Iterable[Mapping] = (), steps: Mapping[str, Decimal] | None = None,
              delisted: Mapping[str, int] | None = None) -> list[dict]:
    """Each group pair with its cause when it differs (CAUSES, in order; else unexplained), whether it is a
    look-ahead suspect, or the earlier difference it follows. `held`: when a Paper run of a source without the
    recovery protocol was first held (engine.paper_session; its first `resumed`): from then on it sent no entry and
    withdrew those it had, so a group that reaches past it may differ for that. `interrupted`: per contract, the
    [from, to) of the interruptions it was held over (paper.compare.parts); for a group reaching past `held`,
    the bars missing there are the hold's, not evidence (every resume misses at least one). A missing or different bar is evidence
    here and no cause (judged gives those), but for one the run was down in (`down`: awaited), which it had once resumed.
    `unbooked`: the settlements a Paper run's account did not book, `steps` its contracts' size increments
    (_unbooked_size)."""
    unbooked = list(unbooked)
    gate = gate or {}
    # The entries a gate ended, and those denied alone after Binance refused them, excused on purpose (#6845, #6873); not one withdrawn
    # after its venue had it, which could refuse it as the replay's did (#7055).
    gated = {*gate.get("denied", ()), *gate.get("withheld", ()), *gate.get("missing", ()), *({*gate.get("withdrawn", ())} - {*gate.get("sent", ())})}
    agreed: dict[str, int] = {}  # the decision of the contract's latest agreeing group
    parted: dict[str, int] = {}  # the contract's first difference since its previous agreeing group
    # Its first group since a whole agreement that differs in a fee or its funding alone: what was traded agrees, and only
    # an entry's quantity can follow from it, sized from the equity it moved (#6944).
    paid: dict[str, int] = {}
    empty: dict = dict.fromkeys((*BAR_KINDS, "sent"), ())
    sorted_closes: dict[tuple[str, bool], tuple[dict, ...]] = {}  # each contract's closes sorted once, for _within
    for group in compared:
        symbol = symbol_of(group["instrument"])
        first, last = span(group)
        for row in group["orders"]:
            if row.get("refused_alone") and row["run"]["order"] in gated:
                del row["refused_alone"]  # its entry gate (_gated) ended it
        if group["class"] == "same":
            agreed[symbol] = max(first, agreed.get(symbol, start))
            parted.pop(symbol, None)
            paid.pop(symbol, None)
            continue
        follows = parted.get(symbol, paid.get(symbol) if traded_alike(group) or size_alone(group) else None)
        since = agreed.get(symbol, start)
        if traded_alike(group):
            agreed[symbol] = max(first, since)
            parted.pop(symbol, None)
            paid.setdefault(symbol, first)
        if follows is not None:
            group |= {"cause": "consequence", "follows": utc_text(follows), "look_ahead_suspect": False}
            continue
        if not traded_alike(group):
            parted[symbol] = first
        # The inputs since the previous agreeing group was decided: that it agreed later, while still open (a
        # concurrent position), shows nothing about the inputs this group's decision read.
        inputs = found.get(symbol) or empty
        rows = {name: (received_rows or {}).get(name, {}).get(symbol) or empty for name in fed.VALUES}
        after = held is not None and last >= held
        if (symbol, after) not in sorted_closes:
            spans = (interrupted or {}).get(symbol, ()) if after else ()
            listed_in = {**inputs, "late_aggregate": [closed for closed, _, _ in inputs["late_aggregate"]],
                         "missing": [close for close in inputs["missing"] if not any(lo <= close < hi for lo, hi in spans)]}
            sorted_closes[symbol, after] = tuple(
                {kind: item[kind].closes if isinstance(item[kind], Sent) else sorted(item[kind]) for kind in kinds}
                for item, kinds in ((listed_in, ("missing", "late", "late_aggregate", "unknown", "side_down", "early", "differing", "sent")),
                                    *((item, fed.KINDS) for item in rows.values())))
        bars, *others = sorted_closes[symbol, after]
        evidence: dict = {f"{kind}_bars": len(_within(bars[kind], since, last)) for kind in CAUSAL_BAR_KINDS}
        evidence |= {f"{kind}_{name}": len(_within(item[kind], since, last))
                     for name, item in zip(fed.VALUES, others, strict=True) for kind in fed.KINDS}
        listed = [at for item, kinds in ((bars, CAUSAL_BAR_KINDS), *((item, fed.KINDS) for item in others)) for kind in kinds
                  for at in _within(item[kind], since, last)]
        evidence["first"] = utc_text(min(listed)) if listed else None
        warm = warmed.get(symbol)
        evidence["warmup"] = bool(warm and not warm["same"] and first < start + warm["reach_ns"])
        item = contract.get(symbol) or {"differs": [], "fees": []}
        evidence["terms"] = item["differs"] + (item["fees"] if group["stage"] == "fee" else [])
        owed = _unbooked_size(group, unbooked, (steps or {}).get(symbol))
        evidence["unbooked_funding"] = text(owed)
        known = {"settlement": _settled(group, delisted or {}), "late_bar": _waited(group, inputs["late"] or {}),
                 "late_aggregate": evidence["late_aggregate_bars"] > 0,
                 **{name: any(evidence[f"{kind}_{name}"] for kind in fed.KINDS) for name in fed.VALUES},
                 "warmup": evidence["warmup"],
                 "contract_terms": bool(evidence["terms"]),
                 "window_end": alone(group, ("run_only", "replay_only")) and arose(group) >= end - MINUTE_NS, "entry_gate": _gated(group, gate),
                 "held": held is not None and last >= held, "unbooked_funding": owed is not None,
                 "missing_bar": _waited(group, inputs.get("down") or {})}
        cause = next((name for name in CAUSES if known.get(name)), "unexplained")
        if cause == "entry_gate" and group["class"] == "run_only" and not any(row["run"]["fill"] for row in group["orders"]):
            del parted[symbol]  # an entry the run alone decided and never sent changed nothing that a later difference could follow
        early = [inputs["early"][close] for close in _within(bars["early"], since, last)]
        evidence |= {"early_bars": len(early), "early_lead_ms": text(Decimal(max(early)) / MILLISECOND_NS) if early else None}
        published = [inputs["sent"][close] for close in _within(bars["sent"], since, last)]
        down = [inputs["side_down"][close] for close in _within(bars["side_down"], since, last)]
        evidence |= {"unknown_bars": len(_within(bars["unknown"], since, last)),
                     "side_down_bars": len(down), "side_down_reasons": sorted(set(down)),
                     "published_late_bars": sum(delay > LATE_NS for delay in published),
                     "publication_delay_ms": text(Decimal(max(published)) / MILLISECOND_NS) if published else None}
        group |= {"cause": cause, "evidence": evidence,
                  "look_ahead_suspect": cause == "unexplained" and alone(group, ("replay_only",))}
    return compared


def received(item: Mapping, arrivals: bool = False) -> dict[int, dict | None]:
    """What a contract's bars (comparison.bars) were to the run where they were not the archive's: {close: its values of the
    fields that differ, None for a minute it never received}; not those it was down in (awaited), which its warm-up gave it.
    `arrivals`: with when each that came late did, on Binance's clock (`came`, ns)."""
    changed = {close: {name: live for name, (live, _) in fields.items()} for close, fields in item["differing"].items()}
    if arrivals:
        for close, came in item["behind"].items():
            changed[close] = {**changed.get(close, {}), "came": came}
    never = (close for close in item["missing"] if close not in item.get("down", ()))
    return dict(sorted({**dict.fromkeys(never), **changed}.items()))


def _run_orders(group: Mapping) -> set[str]:
    return {row["run"]["order"] for row in group["orders"] if row["run"]}


def _same_trade(a: Mapping, b: Mapping) -> bool:
    """Of two comparisons of one run: by the run's orders, or, of the replay's alone, by side and time."""
    if _run_orders(a) or _run_orders(b):
        return bool(_run_orders(a) & _run_orders(b))
    return (a["side"], a["at_ns"]) == (b["side"], b["at_ns"])


def judged(compared: list[dict], found: Mapping[str, dict], again: Callable[[], list[dict] | None]) -> None:
    """Give an unexplained group its contract's missing or different bars as its cause (`missing_bar`, `bar_mismatch`) when
    they produced it: `again()`, the run's groups against its replay on the bars it received, attributed as these were
    (None: that replay gave none), then agrees with the run on that contract, from the first such bar until the sides agree
    again, a group open then included. No group may differ there in a decision, nor in a fill when the group's own
    difference is a fill, nor have an order or a fill of one side only, unless another cause explains it there. The group
    itself only OWN_CAUSES explain there, or a late bar when just a fill still differs, and one that agreed before nothing does: the bars made it differ.
    A bar's presence shows nothing (#6813), nor does an agreeing group after it: a longer indicator may still hold what the
    bar changed (#6622). Bars before the last agreeing group alone ask only when every one was missing: the owner allowed
    them for lost minutes."""
    asked = False
    groups: list[dict] | None = None
    for index, group in enumerate(compared):
        item = found.get(symbol_of(group["instrument"]))
        changed = received(item) if item else {}
        first = next(iter(changed), None)
        if group.get("cause") != "unexplained" or group["stage"] not in ("decision", "fill") or first is None:
            continue
        before = [values is None for close, values in changed.items() if close <= span(group)[1]]
        if not (group["evidence"]["missing_bars"] or group["evidence"]["differing_bars"] or all(before)) or not before:
            continue
        if not asked:
            asked, groups = True, again()
            agreed = {order for one in compared if traded_alike(one) for order in _run_orders(one)}
            left: dict[str, bool] = {}  # what follows from a difference is left unexplained as that one is
            for other in groups or ():
                undone = not traded_alike(other) and bool(agreed & _run_orders(other))
                if other["class"] != "same" and (undone or other["cause"] != "consequence"):
                    left[other["instrument"]] = undone or other["cause"] == "unexplained"
                other["left"] = other["class"] != "same" and left[other["instrument"]]
        if groups is None:
            return
        until = next((other["at_ns"] for other in compared[index + 1:]
                      if other["instrument"] == group["instrument"] and traded_alike(other)), None)
        own: list[dict] = []
        rest: list[dict] = []
        for other in groups:
            if other["instrument"] == group["instrument"]:
                (own if _same_trade(group, other) else rest).append(other)
        those = [other for other in own if other["class"] != "same" and other["cause"] not in OWN_CAUSES
                 and (other["cause"], other["stage"]) != ("late_bar", "fill")]
        those += [other for other in rest if other["left"] and first <= span(other)[1]
                  and (until is None or other["at_ns"] <= until)]
        stages = STAGES[:STAGES.index(group["stage"]) + 1]
        if not any(other["stage"] in stages or any(row["class"] in ("run_only", "replay_only") for row in other["orders"]) for other in those):
            group |= {"cause": "missing_bar" if any(before) else "bar_mismatch", "look_ahead_suspect": False}
            group["evidence"]["first"] = utc_text(first)


def traded_alike(group: Mapping) -> bool:
    """Whether the sides of `group` decided and filled the same: what differs, if anything, is a fee or its funding."""
    return group["class"] == "same" or group["stage"] in ("fee", "funding")


def size_alone(group: Mapping) -> bool:
    """Whether what `group` first differs in is an entry's quantity alone. Contracts share one account, so one sized from
    equity can differ for what another contract's difference left in it."""
    entry = group["orders"][group["first"]] if group.get("first") is not None else {}
    return entry.get("class") == "quantity" and group["stage"] == "decision" and entry["role"] == "entry" and all(
        entry["run"].get(term) == entry["replay"].get(term) for term in ("price", "trigger", *(() if entry.get("trail_unknown") else TRAIL_TERMS)))


def followed(compared: list[dict], again: Callable[[], list[dict] | None]) -> None:
    """Leave unexplained what a late bar did not bring about among the consequences of the difference it did (#6875).
    `again()`: the run's groups against its replay with each late bar when the run had it, attributed as these were (None:
    that replay gave none). Once it agrees with the run on the late bar's own difference, the source's kept state is the
    run's too, so the first difference it leaves on that contract, before the sides agree again, is no consequence; what
    comes after that one follows from it. It says nothing, and the consequences stand, where until then it still differs on
    the late bar's own trade, or undoes the group that agreed last before it (bars that came together can fill an order
    otherwise), and where that first one has a known cause or may follow another contract's difference (size_alone)."""
    chains: list[list[dict]] = []
    open_: dict[str, list[dict]] = {}
    ends: dict[int, int] = {}  # a chain's id -> when its sides agreed again
    since: dict[int, int] = {}  # and when they last had before it
    agreed_at: dict[str, int] = {}
    for group in compared:
        chain = open_.get(group["instrument"])
        if group.get("cause") == "consequence" and chain is not None:
            chain.append(group)
            continue
        if chain is not None:
            ends[id(chain)] = group["at_ns"]
            del open_[group["instrument"]]
        if traded_alike(group):
            agreed_at[group["instrument"]] = group["at_ns"]
        if group.get("cause") == "late_bar":
            chains.append(open_.setdefault(group["instrument"], [group]))
            since[id(chains[-1])] = agreed_at.get(group["instrument"], 0)
    chains = [chain for chain in chains if len(chain) > 1]
    if not chains or (groups := again()) is None:
        return
    agreed = {order for group in compared if traded_alike(group) for order in _run_orders(group)}
    for chain in chains:
        opener, *rest = chain
        until = ends.get(id(chain))
        those = [other for other in groups if other["instrument"] == opener["instrument"] and not traded_alike(other)
                 and since[id(chain)] <= other["at_ns"] and (until is None or other["at_ns"] <= until)]
        left = next((other for other in those if other["at_ns"] >= opener["at_ns"]), None)
        if left is None or left["cause"] != "unexplained" or any(
                _same_trade(opener, other) or other["at_ns"] <= left["at_ns"] and agreed & _run_orders(other) for other in those):
            continue
        if size_alone(left) and any(other["instrument"] != left["instrument"] and other["class"] != "same"
                                    and other["at_ns"] < left["at_ns"] for other in groups):
            continue
        index = next((i for i, group in enumerate(rest) if _same_trade(group, left)), None)
        if index is None:  # that replay's alone: the first replay's trade from then on stands for it
            index = next((i for i, group in enumerate(rest) if group["at_ns"] >= left["at_ns"]), len(rest) - 1)
            rest[index]["look_ahead_suspect"] = alone(rest[index], ("replay_only",))
        else:
            rest[index] |= {name: left[name] for name in ("evidence", "look_ahead_suspect")}
        rest[index]["cause"] = "unexplained"
        del rest[index]["follows"]
        for later in rest[index + 1:]:
            later["follows"] = utc_text(span(rest[index])[0])

// The market-import service's status as `/api/market-import` answers it: the file `market follow` writes
// (market/follow.py, run_round and follow), the time the page's server read it and whether the round in
// progress, else the last one, began over 26 hours ago. The status bar's one line and the table's rows are
// read from it as they are.

export type Refusal = { code: string; message?: string };
export type Entry = {
  state: "caught_up" | "waiting" | "lagging" | "stopped" | "unknown";
  refusal?: Refusal; retry?: Refusal;
  through?: string; missing_from?: string | null; missing_days?: number; next_month?: string; skipped?: string[];
};
type Status = {
  at: string; running_since?: string; next_round?: string; last_closed_day?: string;
  kinds?: Record<string, Record<string, Entry>>;
  round_refusal?: Refusal | null;
  /** "scope" while no range is set ($TRADE_DATA/market-scope): the service waits, healthy, and runs no round. */
  waiting_for?: "scope";
  /** The range file cannot be read: rounds keep the last good range, and the healthcheck fails. */
  scope_refusal?: Refusal | null;
};
export type Reply = { read_at: string; stale: boolean; status: Status };
type Tone = "fail" | "misses" | null;
export type Row = { kind: string; contract: string; entry: Entry };

const KINDS = ["bars", "klines", "metrics", "trades", "kline_flow", "metrics_history", "premium_index", "index_price"];
// The order a waiting or lagging entry is named in: a month of trades before a day; what klines lack
// besides, the pool's older metrics, the premium index and the index price (FILLED), whose first fill is years of every contract, come last.
const FILLED = ["kline_flow", "metrics_history", "premium_index", "index_price"];
const NAMED = ["trades", "metrics", "klines", "bars", ...FILLED];

export function rows(status?: Status | null): Row[] {
  const kinds = status?.kinds ?? {};
  return [...KINDS, ...Object.keys(kinds).filter((k) => !KINDS.includes(k))].flatMap((kind) =>
    Object.entries(kinds[kind] ?? {}).sort(([a], [b]) => a.localeCompare(b)).map(([contract, entry]) => ({ kind, contract, entry })));
}

/** The day before an ISO date: the last day an exclusive end holds. */
const dayBefore = (day: string) => new Date(Date.parse(`${day}T00:00:00Z`) - 86_400_000).toISOString().slice(0, 10);

/** Where an entry is: the next month of trades, the first missing day of metrics or klines, the last day of
 *  bars held (the status's `through` is the exclusive end, as every import's is). */
export function position(entry: Entry): string {
  if (entry.next_month) return entry.next_month;
  if (entry.missing_from) return `from ${entry.missing_from}${entry.missing_days ? ` · ${entry.missing_days} d` : ""}`;
  return entry.through ? `through ${dayBefore(entry.through)}` : "";
}

const codes = (refusals: (Refusal | undefined)[]) => {
  const found = [...new Set(refusals.flatMap((r) => (r?.code ? [r.code] : [])))];
  return found.length ? `${found[0]}${found.length > 1 ? ` +${found.length - 1}` : ""}` : "";
};

function first(all: Row[], state: Entry["state"]): string {
  const row = all.filter((r) => r.entry.state === state)
    .sort((a, b) => NAMED.indexOf(a.kind) - NAMED.indexOf(b.kind) || position(a.entry).localeCompare(position(b.entry)))[0];
  return row ? `${row.kind} ${position(row.entry)}`.trim() : "";
}

/** The status bar's line: the first of no round for a day, an unreadable range file, stopped, unknown,
 *  lagging, waiting, waiting for a range and caught up that holds, with whether a round is running. Skipped months are not
 *  named here, as the healthcheck does not count them. */
export function summary(reply: Reply): { text: string; tone: Tone; running: boolean } {
  const status = reply?.status ?? ({ at: "" } as Status), all = rows(status), running = !!status.running_since;
  const has = (state: Entry["state"]) => all.some((r) => r.entry.state === state);
  if (reply.stale) {
    const hours = Math.floor((Date.parse(reply.read_at) - Date.parse(status.at)) / 3600_000);
    return { text: `Market: no round for ${hours} h`, tone: "fail", running };
  }
  if (status.scope_refusal) return { text: `Market: range unreadable — ${status.scope_refusal.code}`, tone: "fail", running };
  if (has("stopped")) return { text: `Market: stopped — ${codes(all.filter((r) => r.entry.state === "stopped").map((r) => r.entry.refusal))}`, tone: "fail", running };
  if (has("unknown")) return { text: `Market: unknown — ${status.round_refusal?.code ?? "NO_LISTING"}`, tone: "fail", running };
  if (has("lagging")) return { text: `Market: lagging ${first(all, "lagging")}`, tone: "misses", running };
  if (has("waiting")) {
    const next = first(all, "waiting");
    return { text: FILLED.includes(next) ? `Market: filling ${next}` : `Market: waiting ${next} (archive not out)`, tone: null, running };
  }
  if (status.waiting_for === "scope") return { text: "Market: waiting for a range", tone: null, running };
  return { text: all.length ? "Market: caught up" : running ? "Market: first round" : "Market: no contracts", tone: null, running };
}

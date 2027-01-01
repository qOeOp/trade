// The paper runs the Runs page draws besides the stream it follows (paperStream.ts): the earlier runs of
// the shown run's chain (model/chain.ts), for it to join before the run it follows (model/joined.ts), and
// every run of the version's other chains that trade the contract (stretches.ts). A sealed run's stream sends
// everything once and then `end`: it is read once a run and contract (null: the Account view's, with every
// contract's closes) and kept for the page's life, never asked again. A run still going is read as far as its
// first readings (its stream would never end) and kept as it was then, until it is sealed and read again whole.
// A stream nobody on the page still wants is closed; one that fails is opened again RETRY_MS later while it is
// still wanted (a chain whose earlier run is never read never joins, #4910), unless the sign-in expired.
import { useEffect, useMemo } from "react";
import { runKey, streamUrl, type PaperRun } from "../lib/paperApi";
import type { JournalLine } from "../lib/journal";
import { signedOut } from "../lib/transport";
import type { Piece } from "../model/joined";
import { atom, useAtom } from "./atom";

const loaded = new Map<string, Piece>();
const open = new Map<string, { events: EventSource; wanted: number }>();
const done = atom(0);  // counts the runs read, so the page reads again as each arrives
const RETRY_MS = 15_000;
const key = (run: PaperRun, symbol: string | null) => `${runKey(run)}:${symbol ?? ""}:${run.state === "sealed" ? "sealed" : "going"}`;
const close = (k: string) => { open.get(k)?.events.close(); open.delete(k); };

/** Opens `run`'s stream of `symbol` for the want under `k`; a failed stream is closed and opened again
 *  RETRY_MS later while that want stands and the run is still unread (no other stream is asked again). */
function stream(run: PaperRun, symbol: string | null, k: string): EventSource {
  const id = runKey(run), events = new EventSource(streamUrl(id, symbol));
  let piece: Piece;
  const data = <T,>(event: Event) => JSON.parse((event as MessageEvent).data) as T;
  const keep = (found: Piece) => { close(k); loaded.set(k, found); done.set(done.get() + 1); };
  // A reconnect sends it all again.
  events.onopen = () => { piece = { key: id, lines: [], bars: [], closes: {}, readings: null, seal: null, failures: [] }; };
  events.onerror = () => {
    const mine = open.get(k);
    if (mine?.events !== events) return;
    events.close();
    window.setTimeout(() => {
      if (open.get(k) === mine && mine.wanted > 0 && !loaded.has(k) && !signedOut()) mine.events = stream(run, symbol, k);
    }, RETRY_MS);
  };
  events.addEventListener("lines", (e) => { for (const l of data<JournalLine[]>(e)) (l.kind === "bar" ? piece.bars : piece.lines).push(l); });
  events.addEventListener("closes", (e) => { for (const [s, found] of Object.entries(data<Piece["closes"]>(e))) piece.closes[s] = [...(piece.closes[s] ?? []), ...found]; });
  events.addEventListener("failures", (e) => { piece.failures = data(e); });
  // A stream's first readings carry the whole equity path (equity_from 0); a going run is read no further.
  events.addEventListener("readings", (e) => { piece.readings = data(e); if (run.state !== "sealed") keep(piece); });
  events.addEventListener("end", (e) => keep({ ...piece, seal: data(e) }));
  return events;
}

/** Reads `run`'s stream of `symbol` unless it is read or being read; returns the release of this want, which
 *  closes the stream when it was the last one (exported for the tests). */
export function load(run: PaperRun, symbol: string | null): () => void {
  const k = key(run, symbol);
  if (loaded.has(k)) return () => {};
  const reading = open.get(k);
  if (reading) reading.wanted += 1;
  else open.set(k, { events: stream(run, symbol, k), wanted: 1 });
  const mine = open.get(k)!;
  let released = false;
  return () => {
    if (released) return;
    released = true;
    if (open.get(k) === mine && --mine.wanted === 0) close(k);
  };
}

/** The runs of `runs` read so far as their streams of `symbol` give them, by identity (runKey). */
export function usePieces(runs: readonly PaperRun[], symbol: string | null): ReadonlyMap<string, Piece> {
  const n = useAtom(done), keys = runs.map((r) => key(r, symbol)).join();
  useEffect(() => {
    const releases = runs.map((r) => load(r, symbol));
    return () => { for (const release of releases) release(); };
  }, [keys]);
  return useMemo(() => new Map(runs.flatMap((r) => { const p = loaded.get(key(r, symbol)); return p ? [[runKey(r), p] as const] : []; })), [n, keys]);
}

/** The runs `runs` (oldest first) as their streams of `symbol` give them, once every one is read; null
 *  until then, so the page shows its own run alone meanwhile, never part of the chain. */
export function useEarlier(runs: readonly PaperRun[], symbol: string | null): Piece[] | null {
  const found = usePieces(runs, symbol);
  return useMemo(() => (runs.every((r) => found.has(runKey(r))) ? runs.map((r) => found.get(runKey(r))!) : null), [found]);
}

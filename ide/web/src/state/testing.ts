// The drawn line's multiple-testing reading and its runs' deflated Sharpe ranges (`research multiple-testing`, from the
// page's own server under /api/testing), read at the view's ledger commit while a backtest's reliability shows: they move
// with every overlapping trial, so the sealed report leaves them out. While a newer commit is read the line's last
// answer stays.
import { useEffect, useMemo } from "react";
import { getJson, type Unread } from "../lib/transport";
import type { Gate } from "../model/semantics";
import { useView } from "../model/view";
import { atom, useAtom } from "./atom";

export type Testing = {
  multiple_testing: { effective_trials: number | null; trials_with_sweeps: number } | null;
  /** By trial ID: the probability that the run's Sharpe is above the best of that many trials, at each count, and the
   *  closing rule's development gate on the effective-trials end (null, undecided, when it cannot be computed). */
  deflated_sharpe: Record<string, { effective_trials: number | null; trials_with_sweeps: number | null; development_passes: boolean | null } | null>;
};
export type TestingRead = { kind: "reading" } | { kind: "ready"; testing: Testing; newer: boolean /* a later commit is being read */ } | Unread;

type Held = { at: string; read: TestingRead };
const reads = atom<ReadonlyMap<string, Held>>(new Map());
const put = (line: string, held: Held) => reads.set(new Map(reads.get()).set(line, held));

async function read(line: string, at: string): Promise<void> {
  const had = reads.get().get(line);
  // A refused or failed read is read again when the cards open again; a ready or running one is not.
  if (had?.at === at && (had.read.kind === "ready" || had.read.kind === "reading")) return;
  put(line, { at, read: had?.read.kind === "ready" ? { ...had.read, newer: true } : { kind: "reading" } });
  const found = await getJson<Testing>(`/api/testing?${new URLSearchParams({ line, at })}`);
  if (reads.get().get(line)?.at === at) put(line, { at, read: found.kind === "ready" ? { kind: "ready", testing: found.body, newer: false } : found });
}

/** The drawn line's reading, read while the calling component is mounted. */
export function useTesting(): TestingRead {
  const { line, scope } = useView(), at = scope?.ledger_commit ?? null, all = useAtom(reads);
  useEffect(() => { if (line.name && at) void read(line.name, at); }, [line.name, at]);
  return all.get(line.name)?.read ?? { kind: "reading" };
}

/** The development gate (model/semantics.ts Gate) of the newest of `trials` the drawn line's reading covers, read by
 *  no call here: a version or run shows a verdict only once something on the page has read the reading (useTesting),
 *  and only while it is the view's commit's. */
export function useGates(): (trials: readonly number[]) => Gate {
  const { line, scope } = useView(), at = scope?.ledger_commit ?? null, held = useAtom(reads).get(line.name);
  const ranges = held?.at === at && held.read.kind === "ready" && !held.read.newer ? held.read.testing.deflated_sharpe : null;
  return useMemo(() => (trials: readonly number[]): Gate => {
    if (!ranges) return undefined;
    const trial = [...trials].reverse().find((t) => ranges[String(t)]);
    return trial === undefined ? undefined : ranges[String(trial)]!.development_passes;
  }, [ranges]);
}

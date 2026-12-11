/** Live's Runs data owner. Views receive observations/actions; mounting only reads the chosen run. */
import { useEffect, useState } from "react";
import type { LiveEvidenceRead, LiveHistoryRead, LivePaperRead, LiveRun, LiveSource, LiveTradingActions, LiveTradingView } from "../model/liveTrading";
import { liveEvidencePresentation, liveSourcePresentation } from "../model/liveTradingMap";
import type { LineageWidget, Targets } from "../model/types";
import { useView, useWidget } from "../model/view";
import { lineOf } from "../lib/lines";
import { liveApi, LiveApiError } from "../lib/liveTradingApi";
import type { LiveCandidateDto, LiveEvidenceReadDto, LiveHistoryReadDto, LivePaperReadDto } from "../lib/liveTradingDto";
import { polled } from "../lib/polled";
import { useResearchLines } from "./researchLines";
import { useLineReadings } from "./researchReadings";
import { useAtom } from "./atom";
import { useLiveTrading } from "./liveTrading";
import { useLiveDraft } from "./liveWorkspace";
import { usePaperRuns } from "./paper";
import { useShown } from "./shown";
import { choices, choiceOf } from "./stage";

export type LiveRunView = { run: LiveRun | null; view: LiveTradingView; actions: LiveTradingActions };
export type LiveCanvasView = LiveRunView & {
  version: string | null; first: boolean; backtestAvailable: boolean; paperAvailable: boolean;
};

export function useLiveRunView(): LiveRunView {
  const { liveRun: run } = useShown(), { view, actions } = useLiveTrading();
  return { run, view, actions };
}

export function useLiveCanvas(): LiveCanvasView {
  const { liveRun: run, version, trial } = useShown(), { view, actions } = useLiveTrading(), draft = useLiveDraft();
  // The launch page is drawn even where Live cannot take a run, greyed, saying why.
  const first = !run || draft?.version === version;
  const paper = usePaperRuns()?.runs ?? [], choice = choiceOf(useAtom(choices), version);
  useEffect(() => { if (run && actions.inspect) void actions.inspect(run.id); }, [run?.id, actions.inspect]);
  const paperAvailable = paper.some((item) => version ? item.candidate === version : item.paper_id === choice.run);
  return { run, version, view, actions, first, backtestAvailable: trial !== null, paperAvailable };
}

/** A Live candidate's research reading and the targets of its line, as the drawn research graph has them, or with no
 *  graph the line list's reading of a recommended version (null where neither has one), for the launch page's target rows. */
export function useLaunchReading(candidate: string | null): { reading: { annual_return: number | null; max_drawdown: number | null } | null; targets: Targets | null } {
  const view = useView(), lineage = useWidget<LineageWidget>("lineage"), { lines } = useResearchLines(), { lines: readings } = useLineReadings();
  // Without a graph drawn (an execution-plane Web), a line's recommended version has its reading from the line list.
  const recommended = candidate && !lineage ? Object.values(readings).find((r) => r?.recommended === candidate) ?? null : null;
  const reading = candidate ? lineage?.nodes.find((node) => node.id === candidate)?.reading
    ?? (recommended && { annual_return: recommended.annual_return, max_drawdown: recommended.max_drawdown }) ?? null : null;
  const targets = (candidate ? lineOf(lines, candidate)?.targets : null) ?? (reading ? lineage?.targets ?? view.targets : null) ?? null;
  return { reading, targets };
}

/** A version the Live control can read: strategy_id@revision (live/configuration.py CANDIDATE). */
const REF = /^([A-Za-z0-9][A-Za-z0-9_.-]{0,99})@([1-9][0-9]{0,8})$/;
const candidatePath = (candidate: string) => { const [, id, revision] = REF.exec(candidate)!; return `/candidates/${encodeURIComponent(id!)}/${revision}`; };
const CHECKING_MS = 3000, UNKNOWN_MS = 30_000, UNRECONCILED_MS = 60_000;

/** What `ask` answered for `key`, asked when `key` is set and again when `next` says from the answer; undefined until
 *  it answered for this key, so an answer for an earlier key is never given for a later one. */
function usePolledByKey<T>(key: string | null, ask: () => Promise<T>, next: (value: T) => number | null): T | undefined {
  const [found, setFound] = useState<{ key: string; value: T } | null>(null);
  useEffect(() => { if (key) return polled(ask, next, (value) => setFound({ key, value })).stop; }, [key]);
  return key && found?.key === key ? found.value : undefined;
}

/** The launch page's candidate, the version selected in the research graph, as the Live control reads it at the
 *  research head (live/control.py candidate): read once per version, again after a while when Live did not answer,
 *  but not on an IDE served without Live (`LIVE_NOT_CONFIGURED`, which does not change until a reload). */
export function useLiveSource(version: string | null): LiveSource | null {
  const candidate = version && REF.test(version) ? version : null;
  const found = usePolledByKey(candidate, () => liveApi<LiveCandidateDto>(candidatePath(candidate!)).catch((error): "absent" | "unknown" | "no-live" =>
    !(error instanceof LiveApiError) ? "unknown" : error.code === "LIVE_SOURCE_MISSING" ? "absent" : error.code === "LIVE_NOT_CONFIGURED" ? "no-live" : "unknown"),
  (read) => read === "unknown" ? UNKNOWN_MS : null);
  if (!version) return null;
  // A version Live cannot name is no candidate it can run; one not read yet is still being read.
  return liveSourcePresentation(version, !candidate ? "absent" : found === "no-live" ? "unknown" : found ?? "reading", null);
}

/** The candidate's closing history test at the research head (live/control.py history_view), asked of the Live
 *  control once per found candidate, again after a while when it did not answer. Null until a candidate is found. */
export function useLiveHistory(source: LiveSource | null): LiveHistoryRead | null {
  const candidate = source?.read === "found" ? source.candidate : null;
  const found = usePolledByKey(candidate, () => liveApi<LiveHistoryReadDto>(`${candidatePath(candidate!)}/history`).then((read): LiveHistoryRead => ({
    state: read.state, line: read.line, judgedOn: read.judged_on, falsifiedBy: read.falsified_by, missing: read.missing }),
  (): LiveHistoryRead => ({ state: "unknown", line: null, judgedOn: null, falsifiedBy: [], missing: [] })), (read) => read.state === "unknown" ? UNKNOWN_MS : null);
  return !candidate ? null : found ?? { state: "checking", line: null, judgedOn: null, falsifiedBy: [], missing: [] };
}

/** The candidate's replay evidence on `symbols` at `leverage` at the research head, asked of the serving Live control
 *  and asked again while it is checking, replaying from a wallet, or did not answer; null until a found candidate, valid
 *  contracts and a valid leverage are given. Only replays at the run's leverage back it (live/runs.py _evidence).
 *  `replay` asks once (a POST: only this page starts one) for a replay from that wallet balance (live/wallet_replay.py); `n` asks again for the same one. */
export function useLiveEvidence(source: LiveSource | null, symbols: readonly string[] | null, leverage: string | null,
  replay: { wallet: string; n: number } | null = null): LiveEvidenceRead | null {
  const candidate = source?.read === "found" ? source.candidate : null;
  const base = candidate && symbols && leverage ? `${candidate}/${leverage}/${symbols.join(",")}` : null;
  const key = base && replay ? `${base}/wallet/${replay.wallet}#${replay.n}` : base;
  // Only the ask of the render that set a new key is polled, so `wallet` and `refusal` belong to that key's poll.
  const path = key ? `${candidatePath(candidate!)}/evidence/${leverage}/${symbols!.join(",")}` : "";
  let wallet = replay?.wallet ?? null, refusal: string | null = null;
  const found = usePolledByKey(key, async (): Promise<LiveEvidenceRead> => {
    if (wallet !== null) {
      const at = wallet;
      wallet = null;  // asked once: later asks only read how it goes
      try { return liveEvidencePresentation(await liveApi<LiveEvidenceReadDto>(`${path}/wallet/${at}`, { body: {} }), refusal); } catch (error) { refusal = error instanceof LiveApiError ? error.code : "LIVE_RECORD_UNAVAILABLE"; }
    }
    const read = await liveApi<LiveEvidenceReadDto>(path).catch(() => null);
    return read ? liveEvidencePresentation(read, refusal) : { state: "unknown", replays: [], tolerance: "0", walletRefusal: refusal };
  }, (read) => read.state === "checking" || read.wallet?.some((item) => item.state === "replaying") ? CHECKING_MS : read.state === "unknown" ? UNKNOWN_MS : null);
  return found ?? (key ? { state: "checking", replays: [], tolerance: "0" } : null);
}

/** The candidate's Paper reconciliation on `symbols` (live/control.py paper_view), asked of the serving Live control:
 *  every few seconds while it compares, every minute while no run matches (a run sealed later counts), until one does.
 *  An answer for another source than the one read is still being compared. Null until `useLiveEvidence` has a key. */
export function useLivePaper(source: LiveSource | null, symbols: readonly string[] | null): LivePaperRead | null {
  const candidate = source?.read === "found" ? source.candidate : null, hash = source?.sourceHash ?? null;
  const key = candidate && symbols ? `${candidate}/${symbols.join(",")}/${hash}` : null;
  const found = usePolledByKey(key, () => liveApi<LivePaperReadDto>(`${candidatePath(candidate!)}/paper/${symbols!.join(",")}`).then((read): LivePaperRead =>
    read.source_sha256 !== hash ? { state: "checking", paperId: null, reasons: [] } : { state: read.state, paperId: read.paper_id, reasons: read.reasons },
  (): LivePaperRead => ({ state: "unknown", paperId: null, reasons: [] })),
  (read) => read.state === "checking" ? CHECKING_MS : read.state === "unknown" ? UNKNOWN_MS : read.state === "unreconciled" || read.state === "failed" ? UNRECONCILED_MS : null);
  return found ?? (key ? { state: "checking", paperId: null, reasons: [] } : null);
}

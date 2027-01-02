/** Live's Runs data owner. Views receive observations/actions, those of the chosen run's own machine; mounting only
 *  reads the chosen run. */
import { runKey } from "../lib/paperApi";
import { placeOf } from "../lib/place";
import { useEffect, useState } from "react";
import type { LiveEvidenceRead, LiveHistoryRead, LivePaperRead, LiveRun, LiveSource, LiveTradingActions, LiveTradingView } from "../model/liveTrading";
import { liveEvidencePresentation, liveSourcePresentation } from "../model/liveTradingMap";
import type { LineageWidget } from "../model/types";
import { useWidget } from "../model/view";
import { LiveApiError, researchApi } from "../lib/liveTradingApi";
import type { LiveCandidateDto, LiveEvidenceReadDto, LiveHistoryReadDto, LivePaperReadDto } from "../lib/liveTradingDto";
import { polled } from "../lib/polled";
import { useLineReadings } from "./researchReadings";
import { useAtom } from "./atom";
import { liveAt } from "../model/livePlaces";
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
  const { liveRun: run } = useShown(), state = useLiveTrading(), { view, actions } = run ? liveAt(state, placeOf(run.id).machine) : state;
  return { run, view, actions };
}

/** Whether the Live stage would be the launch page: no run to show, or a draft of this version over it. It is drawn even where
 *  Live cannot take a run, greyed, saying why. */
export const useLaunching = (): boolean => {
  const { version, liveRun } = useShown(), draft = useLiveDraft();
  return !liveRun || draft?.version === version;
};

export function useLiveCanvas(): LiveCanvasView {
  const { version, trial } = useShown(), { run, view, actions } = useLiveRunView(), first = useLaunching();
  const paper = usePaperRuns()?.runs ?? [], choice = choiceOf(useAtom(choices), version);
  useEffect(() => { if (run && actions.inspect) void actions.inspect(run.id); }, [run?.id, actions.inspect]);
  const paperAvailable = paper.some((item) => version ? item.candidate === version : runKey(item) === choice.run);
  return { run, version, view, actions, first, backtestAvailable: trial !== null, paperAvailable };
}

/** A Live candidate's research reading, as the drawn research graph has it, or with no graph the line list's reading
 *  of a recommended version (null where neither has one), for the launch page's reading rows. */
export function useLaunchReading(candidate: string | null): { annual_return: number | null; max_drawdown: number | null } | null {
  const lineage = useWidget<LineageWidget>("lineage"), { lines: readings } = useLineReadings();
  // Without a graph drawn (an execution-plane Web), a line's recommended version has its reading from the line list.
  const recommended = candidate && !lineage ? Object.values(readings).find((r) => r?.recommended === candidate) ?? null : null;
  const reading = candidate ? lineage?.nodes.find((node) => node.id === candidate)?.reading
    ?? (recommended && { annual_return: recommended.annual_return, max_drawdown: recommended.max_drawdown }) ?? null : null;
  return reading;
}

/** A version the Live control can read: strategy_id@revision (live/configuration.py CANDIDATE). */
const REF = /^([A-Za-z0-9][A-Za-z0-9_.-]{0,99})@([1-9][0-9]{0,8})$/;
const candidatePath = (candidate: string) => { const [, id, revision] = REF.exec(candidate)!; return `/candidates/${encodeURIComponent(id!)}/${revision}`; };
const CHECKING_MS = 3000, UNKNOWN_MS = 30_000, UNRECONCILED_MS = 60_000;

/** What `ask` answered for `key`, asked when `key` is set and again when `next` says from the answer, and whether it is
 *  being asked now; undefined until it answered for this key, so an answer for an earlier key is never given for a later
 *  one, unless both ask about the same thing (`of`), whose last answer stands meanwhile. */
function usePolledByKey<T>(key: string | null, ask: () => Promise<T>, next: (value: T) => number | null, of = key): { found: T | undefined; asking: boolean } {
  const [last, setLast] = useState<{ of: string | null; value: T } | null>(null), [asking, setAsking] = useState(false);
  useEffect(() => { if (key) return polled(() => { setAsking(true); return ask(); }, next, (value) => { setLast({ of, value }); setAsking(false); }).stop; }, [key]);
  return { found: key && last?.of === of ? last.value : undefined, asking: key !== null && asking };
}

/** The launch page's candidate, the version selected in the research graph, as the Live control reads it at the
 *  research head (live/control.py candidate): read once per version, again after a while when Live did not answer,
 *  but not on an IDE served without Live (`LIVE_NOT_CONFIGURED`, which does not change until a reload). */
export function useLiveSource(version: string | null): LiveSource | null {
  const candidate = version && REF.test(version) ? version : null;
  const { found, asking } = usePolledByKey(candidate, () => researchApi<LiveCandidateDto>(candidatePath(candidate!)).catch((error): "absent" | "unknown" | "no-live" =>
    !(error instanceof LiveApiError) ? "unknown" : error.code === "LIVE_SOURCE_MISSING" ? "absent" : error.code === "LIVE_NOT_CONFIGURED" ? "no-live" : "unknown"),
  (read) => read === "unknown" ? UNKNOWN_MS : null);
  if (!version) return null;
  // A version Live cannot name is no candidate it can run; one not read yet is still being read.
  return { ...liveSourcePresentation(version, !candidate ? "absent" : found === "no-live" ? "unknown" : found ?? "reading", null), asking };
}

/** The candidate's closing history test at the research head (live/control.py history_view), asked of the Live
 *  control once per found candidate, again after a while when it did not answer. Null until a candidate is found. */
export function useLiveHistory(source: LiveSource | null): LiveHistoryRead | null {
  const candidate = source?.read === "found" ? source.candidate : null;
  const { found, asking } = usePolledByKey(candidate, () => researchApi<LiveHistoryReadDto>(`${candidatePath(candidate!)}/history`).then((read): LiveHistoryRead => ({
    state: read.state, line: read.line, judgedOn: read.judged_on, missing: read.missing }),
  (): LiveHistoryRead => ({ state: "unknown", line: null, judgedOn: null, missing: [] })), (read) => read.state === "unknown" ? UNKNOWN_MS : null);
  return !candidate ? null : found ? { ...found, asking } : { state: "checking", line: null, judgedOn: null, missing: [] };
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
  const { found, asking } = usePolledByKey(key, async (): Promise<LiveEvidenceRead> => {
    if (wallet !== null) {
      const at = wallet;
      wallet = null;  // asked once: later asks only read how it goes
      try { return liveEvidencePresentation(await researchApi<LiveEvidenceReadDto>(`${path}/wallet/${at}`, { body: {} }), refusal); } catch (error) { refusal = error instanceof LiveApiError ? error.code : "LIVE_RECORD_UNAVAILABLE"; }
    }
    const read = await researchApi<LiveEvidenceReadDto>(path).catch(() => null);
    return read ? liveEvidencePresentation(read, refusal) : { state: "unknown", replays: [], tolerance: "0", walletRefusal: refusal };
  }, (read) => read.state === "checking" || read.wallet?.some((item) => item.state === "replaying") ? CHECKING_MS : read.state === "unknown" ? UNKNOWN_MS : null, base);
  return found ? { ...found, asking } : (key ? { state: "checking", replays: [], tolerance: "0" } : null);
}

/** The candidate's Paper reconciliation on `symbols` (live/control.py paper_view), asked of the serving Live control:
 *  every few seconds while it compares, every minute while no run matches (a run sealed later counts), until one does.
 *  An answer for another source than the one read is still being compared. Null until `useLiveEvidence` has a key. */
export function useLivePaper(source: LiveSource | null, symbols: readonly string[] | null): LivePaperRead | null {
  const candidate = source?.read === "found" ? source.candidate : null, hash = source?.sourceHash ?? null;
  const key = candidate && symbols ? `${candidate}/${symbols.join(",")}/${hash}` : null;
  const { found, asking } = usePolledByKey(key, () => researchApi<LivePaperReadDto>(`${candidatePath(candidate!)}/paper/${symbols!.join(",")}`).then((read): LivePaperRead =>
    read.source_sha256 !== hash ? { state: "checking", paperId: null, reasons: [] } : { state: read.state, paperId: read.paper_id, reasons: read.reasons },
  (): LivePaperRead => ({ state: "unknown", paperId: null, reasons: [] })),
  (read) => read.state === "checking" ? CHECKING_MS : read.state === "unknown" ? UNKNOWN_MS : read.state === "unreconciled" || read.state === "failed" ? UNRECONCILED_MS : null);
  return found ? { ...found, asking } : (key ? { state: "checking", paperId: null, reasons: [] } : null);
}

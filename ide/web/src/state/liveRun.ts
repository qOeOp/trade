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

/** A Live candidate's research reading and the targets of its line, as the drawn research graph has them (null where
 *  it does not draw the candidate), for the launch page's target rows. */
export function useLaunchReading(candidate: string | null): { reading: { annual_return: number | null; max_drawdown: number | null } | null; targets: Targets | null } {
  const view = useView(), lineage = useWidget<LineageWidget>("lineage"), { lines } = useResearchLines();
  const reading = candidate ? lineage?.nodes.find((node) => node.id === candidate)?.reading ?? null : null;
  const targets = (candidate ? lineOf(lines, candidate)?.targets : null) ?? (reading ? lineage?.targets ?? view.targets : null) ?? null;
  return { reading, targets };
}

/** A version the Live control can read: strategy_id@revision (live/configuration.py CANDIDATE). */
const REF = /^([A-Za-z0-9][A-Za-z0-9_.-]{0,99})@([1-9][0-9]{0,8})$/;
const candidatePath = (candidate: string) => { const [, id, revision] = REF.exec(candidate)!; return `/candidates/${encodeURIComponent(id!)}/${revision}`; };
const CHECKING_MS = 3000, UNKNOWN_MS = 30_000, UNRECONCILED_MS = 60_000;

/** The launch page's candidate, the version selected in the research graph, as the Live control reads it at the
 *  research head (live/control.py candidate): read once per version, again after a while when Live did not answer. */
export function useLiveSource(version: string | null): LiveSource | null {
  const candidate = version && REF.test(version) ? version : null;
  const [read, setRead] = useState<{ candidate: string; found: LiveCandidateDto | "absent" | "unknown" } | null>(null);
  useEffect(() => {
    if (!candidate) return;
    const ask = () => liveApi<LiveCandidateDto>(candidatePath(candidate)).catch((error): "absent" | "unknown" =>
      error instanceof LiveApiError && error.code === "LIVE_SOURCE_MISSING" ? "absent" : "unknown");
    return polled(ask, (found) => found === "unknown" ? UNKNOWN_MS : null, (found) => setRead({ candidate, found })).stop;
  }, [candidate]);
  if (!version) return null;
  // A version Live cannot name is no candidate it can run; one not read yet is still being read.
  return liveSourcePresentation(version, !candidate ? "absent" : read?.candidate === candidate ? read.found : "reading", null);
}

/** The candidate's closing history test at the research head (live/control.py history_view), asked of the Live
 *  control once per found candidate, again after a while when it did not answer. Null until a candidate is found. */
export function useLiveHistory(source: LiveSource | null): LiveHistoryRead | null {
  const candidate = source?.read === "found" ? source.candidate : null;
  const [found, setFound] = useState<{ candidate: string; history: LiveHistoryRead } | null>(null);
  useEffect(() => {
    if (!candidate) return;
    const ask = () => liveApi<LiveHistoryReadDto>(`${candidatePath(candidate)}/history`).then((read): LiveHistoryRead => ({
      state: read.state, line: read.line, judgedOn: read.judged_on, missing: read.missing }),
    (): LiveHistoryRead => ({ state: "unknown", line: null, judgedOn: null, missing: [] }));
    return polled(ask, (read) => read.state === "unknown" ? UNKNOWN_MS : null, (history) => setFound({ candidate, history })).stop;
  }, [candidate]);
  return !candidate ? null : found?.candidate === candidate ? found.history
    : { state: "checking", line: null, judgedOn: null, missing: [] };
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
  const [found, setFound] = useState<{ key: string; evidence: LiveEvidenceRead } | null>(null);
  useEffect(() => {
    if (!key || !base || !candidate || !symbols || !leverage) return;
    const path = `${candidatePath(candidate)}/evidence/${leverage}/${symbols.join(",")}`;
    let wallet = replay?.wallet ?? null, refusal: string | null = null;
    const ask = async (): Promise<LiveEvidenceReadDto | null> => {
      if (wallet !== null) {
        const at = wallet;
        wallet = null;  // asked once: later asks only read how it goes
        try { return await liveApi<LiveEvidenceReadDto>(`${path}/wallet/${at}`, { body: {} }); } catch (error) { refusal = error instanceof LiveApiError ? error.code : "LIVE_RECORD_UNAVAILABLE"; }
      }
      return liveApi<LiveEvidenceReadDto>(path).catch(() => null);
    };
    return polled(ask, (read) => read?.state === "checking" || read?.wallet_replays?.some((item) => item.state === "replaying") ? CHECKING_MS
      : !read || read.state === "unknown" ? UNKNOWN_MS : null,
      (read) => setFound({ key, evidence: read ? liveEvidencePresentation(read, refusal) : { state: "unknown", replays: [], tolerance: "0", walletRefusal: refusal } })).stop;
  }, [key]);
  return key && found?.key === key ? found.evidence : key ? { state: "checking", replays: [], tolerance: "0" } : null;
}

/** The candidate's Paper reconciliation on `symbols` (live/control.py paper_view), asked of the serving Live control:
 *  every few seconds while it compares, every minute while no run matches (a run sealed later counts), until one does.
 *  An answer for another source than the one read is still being compared. Null until `useLiveEvidence` has a key. */
export function useLivePaper(source: LiveSource | null, symbols: readonly string[] | null): LivePaperRead | null {
  const candidate = source?.read === "found" ? source.candidate : null, hash = source?.sourceHash ?? null;
  const key = candidate && symbols ? `${candidate}/${symbols.join(",")}/${hash}` : null;
  const [found, setFound] = useState<{ key: string; paper: LivePaperRead } | null>(null);
  useEffect(() => {
    if (!key || !candidate || !symbols) return;
    const ask = () => liveApi<LivePaperReadDto>(`${candidatePath(candidate)}/paper/${symbols.join(",")}`).then((read): LivePaperRead =>
      read.source_sha256 !== hash ? { state: "checking", paperId: null, reasons: [] } : { state: read.state, paperId: read.paper_id, reasons: read.reasons },
      (): LivePaperRead => ({ state: "unknown", paperId: null, reasons: [] }));
    return polled(ask, (read) => read.state === "checking" ? CHECKING_MS : read.state === "unknown" ? UNKNOWN_MS : read.state === "unreconciled" || read.state === "failed" ? UNRECONCILED_MS : null,
      (paper) => setFound({ key, paper })).stop;
  }, [key]);
  return key && found?.key === key ? found.paper : key ? { state: "checking", paperId: null, reasons: [] } : null;
}

import { useEffect, useRef, useState } from "react";
import { besides } from "../../model/livePlaces";
import { FormButton } from "../../ui/Field";
import { LiveActionFailure, useLiveAction } from "./LiveActionState";
import { LiveLaunchColumn } from "./LiveLaunchColumn";
import { LiveLaunchStart } from "./LiveLaunchStart";
import { LiveNoReply } from "./LiveNoReply";
import { TextButton } from "../../ui/TextButton";
import { checkBlocker, startBlocker, launchColumns, launchLeverage, launchSymbols, launchValues, ready, refusalText, unavailableReason } from "../../model/liveLaunch";
import { preparedWith, type LiveRequest, type LivePaperRead } from "../../model/liveTrading";
import { useLaunchReading, useLiveEvidence, useLiveHistory, useLivePaper, useLiveSource } from "../../state/liveRun";
import { FRESH_DRAFT, liveDraft, openLiveCredentials, showLiveRun, useLiveDraft, useLiveEnvironment, useLivePlace, type LiveDraft } from "../../state/liveWorkspace";
import { useLiveTrading } from "../../state/liveTrading";
import { LiveRunOn } from "./LiveRunOn";
import { LiveEnvironmentSwitch } from "./LiveEnvironment";
import { evidenceKey, replayBalance, UNTRADED, walletAction, paperAction } from "../../model/liveLaunchRows";
import { activeRun, useListingAt, startPaper, usePaperService, useStartBlocked, useStarting } from "../../state/paper";
import type { PaperRun } from "../../lib/paperApi";
import { chooseRun } from "../../state/stage";
import { showRunsPage } from "../../state/shell";

// The rows of Limits & start that Reset limits puts back.
const LIMITS = ["drawdown_brake", "duration_seconds"];

/** Starting a Live run, inline in the Live stage: three columns of rows (model/liveLaunch.ts), Strategy, Account and
 *  Limits & start, most of them greyed values with the ones the user may change among them. The candidate is the
 *  version selected (the research graph, or the release host's version picker); its contracts and leverage are typed in Strategy. Check account prepares
 *  the run and reads the account read-only; Start opens only once every row passes, and asks once more in place.
 *  The page scrolls as one, with both of those controls below it.
 *  Where Live cannot take a run the columns are still drawn, greyed, each row saying why. */
export function LiveLaunch({ version }: { version: string | null }) {
  const { machine, view, actions } = useLivePlace(), { places } = useLiveTrading();
  const held = useLiveDraft(), draft = held?.version === version ? held : null;
  const { edits, preparedId, backed } = draft ?? FRESH_DRAFT;
  const update = (change: (draft: LiveDraft) => Partial<LiveDraft>) => {
    const base = draft ?? { ...FRESH_DRAFT, version };
    liveDraft.set({ ...base, ...change(base) });
  };
  const read = useLiveSource(version), symbols = launchSymbols(read, edits);
  // A replay from the wallet the account check read, asked from the Replay at wallet row (live/wallet_replay.py).
  // It belongs to the version, contracts and leverage it was asked for: another choice asks nothing.
  const leverage = launchLeverage(view, read, edits), asking = `${read?.candidate}/${leverage}/${symbols?.join()}`;
  const [replay, setReplay] = useState<{ wallet: string; n: number; asking: string } | null>(null);
  const history = useLiveHistory(read), paper = useLivePaper(read, symbols);
  const evidence = useLiveEvidence(read, symbols, leverage, replay?.asking === asking ? replay : null);
  // This version's unsealed Paper run, which the Paper reconciliation row offers to open instead of starting one.
  const paperListing = useListingAt(null), unsealed = read?.read === "found" ? activeRun(paperListing, read.candidate) : undefined;
  const paperActive = unsealed ? { paperId: unsealed.paper_id, same: symbols !== null && unsealed.symbols.join() === symbols.join() } : null;
  const source = read && { ...read, evidence, paper, history, paperActive };
  const checked = view.runs.find((run) => run.id === preparedId) ?? null;
  const reading = useLaunchReading(source?.candidate ?? null);
  const environment = useLiveEnvironment();
  // The other machines may trade the same account: their runs, and those that do not answer until the user says of each
  // that it trades nothing on it (asked again for another start).
  const others = besides(places, machine), { unread } = others;
  const [excused, setExcused] = useState<readonly string[]>([]), trusted = excused.filter((name) => unread.includes(name));
  useEffect(() => setExcused((names) => names.filter((name) => unread.includes(name))), [unread.join()]);  // it answered: a later silence is asked again
  const checking = useLiveAction(), starting = useLiveAction();
  const input = { view, source, edits, checked, checking: checking.busy, reading, environment, ...others, excused: trusted };
  const columns = launchColumns(input), values = launchValues(view, source, edits);
  // Said once: a chosen machine that was not read says why in its line of Run on.
  const closed = unavailableReason(view) !== null, above = machine === null || view.availability === "ready" ? unavailableReason(view) : null;
  const canStart = ready(columns) && Boolean(actions.prepare && actions.start);
  const unmet = (row: (typeof columns)[number]["rows"][number]) => row.required && !(row.value !== null && (row.mark === "pass" || row.mark === "shown"));
  const waiting = columns.filter((column) => column.rows.some(unmet)).map((column) => column.title);
  // A refusal is said at the control that met it: the account check's under Check account, the start's under Start.
  const [armed, setArmed] = useState(false), [said, say] = useState<{ text: string; at: "check" | "start" } | null>(null);
  // The check's or start's request that had no reply, while it has none: its card offers Send again.
  const [unanswered, setUnanswered] = useState<string | null>(null);
  const unknown = view.requests.find((request) => request.request_id === unanswered && request.outcome === "no_reply") ?? null;
  const shape = JSON.stringify([source?.candidate, symbols, values, environment, machine]);
  useEffect(() => { setArmed(false); say(null); }, [shape]);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);

  const answer = (receipt: LiveRequest | null | void, at: "check" | "start") => {
    if (!mounted.current || !receipt) return;
    if (receipt.outcome === "refused") say({ text: refusalText(receipt.code, receipt.message), at });
    else if (receipt.outcome === "no_reply") {
      setUnanswered(receipt.request_id);
      if (receipt.message) say({ text: refusalText(receipt.code, receipt.message), at });  // a Send again that did not reach Live
    }
  };
  /** Send again from the card: a preparation Live then answers becomes the run this page checks. */
  const sendAgain = async (id: string) => {
    say(null);
    const receipt = await actions.resend?.(id), run = receipt?.outcome === "effect_recorded" && receipt.action === "prepare" ? receipt.target.run_id : null;
    if (run) update(() => ({ preparedId: run, backed: evidenceKey(source?.evidence) })); else answer(receipt, receipt?.action === "start" ? "start" : "check");
  };
  /** The run to check or start: the one this page prepared, while it has not traded and holds this candidate, these
   *  contracts and settings, or a new one prepared now (local only: it freezes the candidate at the research head, the
   *  contracts, key and settings, and connects to nothing). */
  const prepared = async (at: "check" | "start"): Promise<string | null> => {
    if (!source || source.read !== "found" || !symbols || !actions.prepare) return null;
    // A run records the replays found when it was prepared: once others are found (a replay from the wallet), prepare anew.
    const evidence = evidenceKey(source.evidence);
    if (checked && UNTRADED.has(checked.hostState ?? "") && preparedWith(checked, source.candidate, symbols, environment, values) && backed === evidence) return checked.id;
    const receipt = await actions.prepare({ candidate: source.candidate, symbols, environment, values });
    const id = receipt.outcome === "effect_recorded" ? receipt.target.run_id ?? null : null;
    if (id) update(() => ({ preparedId: id, backed: evidence })); else answer(receipt, at);
    return id;
  };
  const begin = () => { say(null); setUnanswered(null); };
  const check = () => void checking.submit(async () => {
    begin();
    const id = await prepared("check");
    if (id && actions.preflight) { const receipt = await actions.preflight(id); if (receipt && receipt.outcome !== "effect_recorded") answer(receipt, "check"); }
  });
  const start = () => void starting.submit(async () => {
    begin();
    const id = await prepared("start");
    if (!id || !source?.sourceHash || !actions.start) return;
    const receipt = await actions.start(id, source.sourceHash, trusted);
    if (!receipt || receipt.outcome === "refused") { answer(receipt, "start"); if (mounted.current) setArmed(false); return; }  // none: its passphrase was not given
    showLiveRun(id);
  });
  /** A value back at its default (the Live settings', or the last research replay's contracts) is no edit, so Reset
   *  limits shows only while a limit differs from it. A leverage typed stays one: a later read must not replace it. */
  const edit = (id: string, value: string) => update((base) => {
    const { [id]: _was, ...rest } = base.edits;
    const standard = id === "leverage" ? null : id === "contracts" ? source?.lastSymbols?.join(", ") : view.planFields.find((field) => field.id === id)?.value;
    return { edits: value === standard ? rest : { ...rest, [id]: value } };
  });
  const limitsEdited = LIMITS.some((id) => id in edits);

  const blocker = checkBlocker(input, Boolean(actions.prepare && actions.preflight));
  const running = checked?.accountCheck?.state === "running";
  const wallet = checked?.venue?.wallet ?? null;
  const busy = checking.busy || starting.busy;
  return <section aria-label="New live run" className="@container flex h-full min-h-0 flex-col text-dense">
    {(unknown || checking.failed || starting.failed) && <div role="status" className="shrink-0 space-y-2 border-b border-line px-3 py-2">
      <LiveActionFailure failed={checking.failed || starting.failed} />
      {unknown && <LiveNoReply request={unknown} view={view} resend={actions.resend && sendAgain} />}
    </div>}
    <div className="relative min-h-0 flex-1 overflow-y-auto [scrollbar-gutter:stable]">
      <LiveRunOn className="border-b border-line px-3 py-2" disabled={busy || running} />
      {/* under the machines, so that they stay in place once one is chosen */}
      {above && <p role="status" className="border-b border-line px-3 py-2 text-fg">{above} Each row below says what it needs.</p>}
      <div className="grid grid-cols-1 @3xl:grid-cols-3">
        <LiveLaunchColumn column={columns[0]!} index={0} closed={closed} edit={busy ? undefined : edit}
          actions={{ paper: <LivePaperAction candidate={source?.candidate ?? null} symbols={symbols} paper={paper} unsealed={unsealed ?? null} /> }} />
        <LiveLaunchColumn column={columns[1]!} index={1} closed={closed}
          actions={{ near: wallet !== null && walletAction(source?.evidence ?? null, wallet) && <TextButton size="form" disabled={busy || running || evidence?.asking}
            onClick={() => setReplay({ wallet: replayBalance(wallet), n: (replay?.n ?? 0) + 1, asking })}>Replay from {replayBalance(wallet)} USDT</TextButton> }} />
        <LiveLaunchColumn column={columns[2]!} index={2} closed={closed} edit={busy ? undefined : edit}
          actions={{ alone: environment === "live" && unread.map((name) => <label key={name} className="flex items-center gap-2 text-small">
            <input type="checkbox" disabled={busy} checked={trusted.includes(name)} onChange={(event) => setExcused(event.target.checked ? [...trusted, name] : trusted.filter((n) => n !== name))} />
            {name} trades nothing on this account</label>) }} />
      </div>
    </div>
    {/* The check, then the start, each under its column: outside the scroll, so neither leaves the page, with its
        scrollbar's width kept free, so they line up. */}
    <footer className="grid shrink-0 grid-cols-1 overflow-hidden border-t border-line [scrollbar-gutter:stable] @3xl:grid-cols-3">
      <div className="min-w-0 space-y-1 border-line px-3 py-2 @3xl:col-start-2 @3xl:border-l">
        <div className="flex flex-wrap items-center gap-2">
          <LiveEnvironmentSwitch disabled={busy || running} />
          <FormButton disabled={blocker !== null || busy || running} onClick={check}>
            {checking.busy ? "Checking…" : running ? "Checking the account…" : checked?.accountCheck ? "Check again" : "Check account"}</FormButton>
          <TextButton size="form" className="-mx-1" onClick={openLiveCredentials}>Manage keys…</TextButton>
        </div>
        {said?.at === "check" ? <p role="alert" className="text-small text-fail-fg">{said.text}</p>
          : blocker && !closed && <p className="text-small text-fg-faint">{blocker}</p>}
      </div>
      <div className="min-w-0 space-y-1 border-line px-3 py-2 @3xl:border-l">
        <LiveLaunchStart machine={machine} demo={environment === "demo"} ready={canStart} waiting={closed ? null : waiting} blocker={startBlocker(input)} armed={armed} busy={starting.busy} sourceHash={source?.sourceHash ?? null}
          refused={said?.at === "start" ? said.text : null}
          reset={limitsEdited && !busy ? () => update((base) => ({ edits: Object.fromEntries(Object.entries(base.edits).filter(([id]) => !LIMITS.includes(id))) })) : null}
          arm={() => { say(null); setArmed(true); }} disarm={() => setArmed(false)} start={start} />
      </div>
    </footer>
  </section>;
}

/** The Paper reconciliation row's action (model/liveLaunchRows.ts paperAction): open this version's unsealed Paper run, or
 *  start one on the contracts typed here through the Paper service, as the Runs page would, off while a start could only be
 *  refused (state/paper.ts useStartBlocked); nothing once it reconciles. */
export function LivePaperAction({ candidate, symbols, paper, unsealed }: {
  candidate: string | null; symbols: string[] | null; paper: LivePaperRead | null; unsealed: PaperRun | null;
}) {
  const service = usePaperService(), pending = useStarting(candidate ?? ""), blocked = useStartBlocked(candidate ?? "");
  const action = candidate && symbols ? paperAction(paper, unsealed && { paperId: unsealed.paper_id, same: true }) : null;
  if (!action || !candidate || !symbols) return null;
  if (action === "open" && unsealed) return <TextButton size="form" onClick={() => { chooseRun(unsealed); showRunsPage(); }}>Open Paper run {unsealed.paper_id}</TextButton>;
  const absent = service !== "present", why = service === "absent" ? "Paper runs are not served by this IDE." : service === "offline" ? "The Paper service is not answering." : pending ? null : blocked;
  return <>
    <TextButton size="form" disabled={absent || pending || blocked !== null} onClick={() => void startPaper(candidate, { symbols })}>
      {pending ? "Starting in Paper…" : "Run in Paper on these contracts"}</TextButton>
    {why && <span className="self-center text-small text-fg-faint">{why}</span>}
  </>;
}

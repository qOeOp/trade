import { runKey } from "../../lib/paperApi";
import { useState } from "react";
import { PhonePage } from "../../ui/PhoneBar";
import { TextButton } from "../../ui/TextButton";
import { PhoneHeading, PhoneNotice } from "../../ui/PhoneParts";
import { useNow } from "../../ui/hooks/useNow";
import { ACTIVE } from "../../model/chain";
import { liveStatus } from "../../model/runSnapshot";
import type { LiveRun } from "../../model/liveTrading";
import { useLiveTrading } from "../../state/liveTrading";
import { awayText, useMachines } from "../../state/machines";
import { useListingAt, usePaperRuns, usePaperService } from "../../state/paper";
import { usePhoneRun } from "../../state/phone";
import { useTimeZone } from "../../state/timeZone";
import { nsMilliseconds } from "../../lib/time";
import { clock, LiveCard, PaperCard, UnresolvedNotice } from "./RunCards";
import { allListed } from "../../model/livePlaces";
import { LivePage } from "./LivePage";
import { PaperPage } from "./PaperPage";
import { RunPaperSheet } from "./RunPaperSheet";
import { PhoneTop } from "./PhoneTop";

const count = (n: number, what: string) => `${n} ${what}`;

/** The Live runs a phone shows: those not ended, else the last one. */
function shownLive(runs: readonly LiveRun[]): LiveRun[] {
  const open = runs.filter((r) => !r.ended);
  return open.length ? open : runs.slice(-1);
}

/** What needs a look before anything else: a Live run left unresolved (what it left open and where to deal with it),
 *  Telegram failing, a service not answering. */
function Notices() {
  const { view, places } = useLiveTrading(), own = useListingAt(null), paper = usePaperService(), machines = useMachines(), zone = useTimeZone();
  const unresolved = view.runs.filter((r) => liveStatus(r).word === "Unresolved");
  const failed = view.notify?.lastError, at = nsMilliseconds(failed?.atNs);
  return (
    <div className="space-y-2 px-3 pt-3 empty:hidden">
      {unresolved.map((r) => <UnresolvedNotice key={r.id} run={r} />)}
      {failed && <PhoneNotice tone="misses">Telegram failed{at !== null ? ` at ${clock(at, zone)}` : ""} ({failed.code}). Alerts are not reaching you.</PhoneNotice>}
      {places.filter((p) => p.read && p.view.availability === "unavailable" && (p.view.runs.length > 0 || (p.machine !== null && p.view.reason !== "EXEC_LIVE_ABSENT"))).map((p) =>
        <PhoneNotice key={p.machine} tone="misses">{p.machine ? `Live on ${p.machine}` : "Live"} is not answering.{p.view.runs.length ? " These are its last facts." : ""}</PhoneNotice>)}
      {machines.map((m) => m.paper.error && <PhoneNotice key={m.name} tone="misses">Paper: {m.name} {awayText(m.paper.error)}.{m.paper.value ? " These are its last facts." : ""}</PhoneNotice>)}
      {paper === "offline" && <PhoneNotice tone="misses">Paper is not answering.{own ? " These are its last facts." : ""}</PhoneNotice>}
    </div>
  );
}

/** The Runs tab, the phone's front page: every Live run and paper run still going as a card, each opening its page,
 *  and Run paper… to start another (stopping one stays the desktop's). */
function Home() {
  const state = useLiveTrading(), { view, read } = state, listing = usePaperRuns(), own = useListingAt(null), service = usePaperService(), now = useNow(5000);
  const [picking, setPicking] = useState(false), offer = service === "present";
  const run = <TextButton size="form" className="-mx-1" onClick={() => setPicking(true)}>Run paper…</TextButton>;
  const live = shownLive(view.runs), runs = listing?.runs ?? [];
  const going = runs.filter((r) => ACTIVE.has(r.state)), sealed = runs.length - going.length;
  // "None" is said only once every computer has listed its runs.
  const machines = useMachines(), known = own !== null && machines.every((m) => m.paper.value && !m.paper.error);
  const running = view.runs.filter((r) => r.running).length, listed = allListed(state);
  return (
    <>
      <PhoneTop title="Runs" />
      <PhonePage>
        <Notices />
        <PhoneHeading title="Live" aside={!read ? "Reading" : view.availability === "unavailable" && !view.runs.length ? view.reason === "LIVE_NOT_CONFIGURED" ? "Not on this IDE" : "Not connected" : !listed && !live.length ? "Not known" : count(running, "running")} />
        <div className="space-y-2 px-3">
          {live.map((r) => <LiveCard key={r.id} run={r} now={now} />)}
          {listed && !live.length && <p className="text-dense text-fg-faint">No Live run. A run starts from the desktop.</p>}
        </div>
        <PhoneHeading title="Paper" aside={service === "absent" ? "Not served" : !own ? (service === "offline" ? "Not connected" : "Reading") : !known && !going.length ? (machines.some((m) => m.paper.error) ? "Not known" : "Reading") : `${count(going.length, "running")} · ${count(sealed, "sealed")}`} />
        <div className="space-y-2 px-3 pb-4">
          {going.map((r) => <PaperCard key={runKey(r)} run={r} now={now} />)}
          {known && !going.length && <p className="flex items-center gap-1 text-dense text-fg-faint">No paper run{offer && <> · {run}</>}</p>}
          {offer && listing && going.length > 0 && <p className="text-dense">{run}</p>}
        </div>
        {offer && <RunPaperSheet open={picking} onClose={() => setPicking(false)} />}
      </PhonePage>
    </>
  );
}

/** The Runs tab: its cards, or the page of the run one opened. */
export function RunsTab() {
  const run = usePhoneRun();
  if (run?.kind === "live") return <LivePage id={run.id} />;
  if (run?.kind === "paper") return <PaperPage id={run.id} />;
  return <Home />;
}

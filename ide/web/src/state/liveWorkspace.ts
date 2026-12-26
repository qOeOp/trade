/** Live's Settings dialog and the launch page's choices. This state contains no credentials or command payloads. */
import { atom, useAtom } from "./atom";
import type { LiveEnvironment } from "../model/liveTrading";
import { liveAt, type LivePlace } from "../model/livePlaces";
import { liveTrading, useLiveTrading } from "./liveTrading";
import type { Place } from "../lib/place";
import { phoneTab } from "./phone";
import { showRunsPage } from "./shell";
import { selection } from "./selection";
import { chooseLiveRun, chooseStage } from "./stage";

const credentialsOpen = atom(false);
export const useLiveCredentialsOpen = () => useAtom(credentialsOpen);
export const openLiveCredentials = () => credentialsOpen.set(true);
export const closeLiveCredentials = () => credentialsOpen.set(false);

/** The Binance environment the Live page works in (the Demo/Live switch): whose saved keys Settings shows, saves and
 *  removes, and where a run the launch page prepares trades. Each environment keeps its own keys. Not stored. */
export const liveEnvironment = atom<LiveEnvironment>("live");
export const useLiveEnvironment = () => useAtom(liveEnvironment);

/** The remote machine the launch page and the Live settings work with, once chosen. Not stored. */
export const liveMachine = atom<Place>(null);
/** The place those work with: this page's own server, the only machine, or the one chosen among several. */
export function useLivePlace(): LivePlace {
  const state = useLiveTrading(), chosen = useAtom(liveMachine);
  return liveAt(state, state.places.length === 1 ? state.places[0]!.machine : chosen);
}

/** The Live launch page's own choices (widgets/live/LiveLaunch.tsx): the version it was begun on, the contracts and
 *  settings changed, and the run it prepared to check the account, kept across stage and page changes until a run
 *  starts, another run is chosen or it is discarded. Null until the user touches the page. No credential or command
 *  payload is held. */
/** `backed`: the replay evidence found when `preparedId` was prepared (model/liveLaunchRows.ts evidenceKey): a run records
 *  only the replays found then, so one found later needs a new preparation. */
export type LiveDraft = { version: string | null; edits: Readonly<Record<string, string>>; preparedId: string | null; backed: string };
export const FRESH_DRAFT: LiveDraft = { version: null, edits: {}, preparedId: null, backed: "" };
export const liveDraft = atom<LiveDraft | null>(null);
export const useLiveDraft = () => useAtom(liveDraft);

/** Only selection/navigation: opening a retained run never submits an operation. */
export function showLiveRun(runId: string): void {
  liveDraft.set(null);
  const run = liveTrading.get().view.runs.find((item) => item.id === runId);
  chooseLiveRun(runId, run?.candidate ?? null);
  showRunsPage();
  phoneTab.set("runs");
}

/** Runs → Live with the launch page in its canvas, over the version's own runs, keeping a draft begun on this
 *  version. Only navigation; nothing is submitted. */
export function openLiveLaunch(): void {
  const version = selection.get();
  if (liveDraft.get()?.version !== version) liveDraft.set({ ...FRESH_DRAFT, version });
  chooseStage("live");
  showRunsPage();
}

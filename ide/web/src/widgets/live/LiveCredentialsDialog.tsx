import { useId, useState } from "react";
import type { LiveTradingActions, LiveTradingView, LiveCredential, LiveEnvironment, LiveRequest, LiveRun } from "../../model/liveTrading";
import { holding } from "../../model/liveLaunchRows";
import { keyOnHost } from "../../model/liveLaunchText";
import { placedText } from "../../lib/place";
import { LiveRunOn } from "./LiveRunOn";
import { FormButton, TextField } from "../../ui/Field";
import { LiveActionFailure, useLiveAction } from "./LiveActionState";
import { LiveDialogFrame } from "./LiveDialogFrame";
import { LiveNoReplies } from "./LiveNoReply";
import { LiveNotifications } from "./LiveNotifications";
import { LiveEnvironmentSwitch } from "./LiveEnvironment";
import { useLiveEnvironment } from "../../state/liveWorkspace";
import { dateTime, nsMilliseconds } from "../../lib/time";
import { useTimeZone } from "../../state/timeZone";
import { KeyValues } from "../../ui/KeyValues";

/** A key or secret Live saves: nonempty, with no space or line break at either end (live/credentials.py). */
const typed = (value: string) => value !== "" && value === value.trim();
/** Live's refusal of a key request, as it said it; null for any other answer. */
const refusalOf = (request: LiveRequest) => request.outcome === "refused" ? `${request.code ?? "Refused"} · ${request.message ?? ""}` : null;
/** Why a key cannot be saved or removed now: the runs that hold `environment`'s keys, as Live refuses with
 *  LIVE_CREDENTIAL_BUSY while one is running or unresolved (a run whose environment is unknown may hold them too). */
const busyText = (runs: readonly LiveRun[]) => runs.length
  ? `Wait until ${runs.length === 1 ? "this run ends" : "these runs end"}: ${runs.map((run) => placedText(run.id)).join(", ")} ${runs.length === 1 ? "is" : "are"} still running or unresolved and ${runs.length === 1 ? "needs" : "need"} its key.`
  : null;

/** This component unmounts when closed; secrets live only in this form and its explicit save call, which keeps them in
 *  memory only until Live replies, so Send again can repeat that save (lib/liveTradingCommands.ts). */
export function LiveCredentialsDialog({ view, actions, close }: {
  view: LiveTradingView; actions: LiveTradingActions; close: () => void;
}) {
  const form = useId(), action = useLiveAction(), environment = useLiveEnvironment(), demo = environment === "demo";
  const versions = view.credentials[environment];
  const inUse = holding(view.runs, null).filter((run) => run.environment === environment || run.environment === null);
  const [refused, setRefused] = useState<string | null>(null), [resent, setResent] = useState<string | null>(null);
  const [editing, edit] = useState(versions.length === 0), [key, setKey] = useState(""), [secret, setSecret] = useState("");
  const clear = () => { setKey(""); setSecret(""); };
  // Switching environment drops what was typed: a key is saved only under the environment it was typed for.
  const [typedFor, setTypedFor] = useState(environment);
  if (typedFor !== environment) { setTypedFor(environment); clear(); setRefused(null); edit(versions.length === 0); }
  // What was typed stays until Live answers: a refusal keeps it to send again once the run ends; any other answer
  // drops it (one with no reply keeps its body in memory only, for Send again).
  const save = () => {
    if (!actions.saveCredentials) return;
    const input = { environment, api_key: key, api_secret: secret };
    setRefused(null);
    void action.submit(async () => {
      const answered = await actions.saveCredentials!(input), refusal = refusalOf(answered);
      setRefused(refusal);
      if (!refusal) clear();
    });
  };
  return <LiveDialogFrame notice={view.notice} open close={close} narrow title="Live settings" description="Exchange API keys for your Live runs, and where Live sends its notifications."
    footer={editing && !view.keysOnHost ? <><FormButton onClick={() => { clear(); edit(false); }}>Cancel editing</FormButton>
      <FormButton primary type="submit" form={form} disabled={!actions.saveCredentials || action.busy || inUse.length > 0 || !typed(key) || !typed(secret)}>{action.busy ? "Submitting…" : "Save credentials"}</FormButton></>
      : <FormButton onClick={close}>Done</FormButton>}>
    <div className="space-y-4">
      <LiveRunOn disabled={action.busy} />
      <LiveNoReplies view={view} actions={actions} which={(request) => request.action === "credential_save" || request.action === "credential_remove"}
        answered={(request) => setResent(refusalOf(request) && `${request.action === "credential_save" ? "Not saved" : "Not removed"}: ${refusalOf(request)}`)} />
      {resent && <p role="alert" className="text-dense text-fail-fg">{resent}</p>}
      <div className="space-y-2">
        <LiveEnvironmentSwitch disabled={action.busy} />
        <p className="text-small text-fg-muted">{demo
          ? "Binance Demo Trading keys, from binance.com demo trading (API Management). A demo run trades its own account and prices, never the real one."
          : "Keys of your real Binance Futures account. Turn withdrawals off and restrict the key to this server's IP."}</p>
      </div>
      <LiveCredentialVersions demo={demo} credentials={versions} inUse={inUse} onHost={view.keysOnHost ? environment : null} remove={actions.removeCredential && ((ref) => actions.removeCredential!(ref, environment))} />
      {view.keysOnHost ? <p className="border-t border-line pt-4 text-dense text-fg-muted">{keyOnHost(environment)}</p> : editing ? <form id={form} className="space-y-4 border-t border-line pt-4" onSubmit={(event) => { event.preventDefault(); save(); }}>
        <TextField label="API key" type="password" autoComplete="off" spellCheck={false} value={key} onValue={setKey} disabled={!actions.saveCredentials || action.busy} />
        <TextField label="API secret" type="password" autoComplete="new-password" spellCheck={false} value={secret} onValue={setSecret} disabled={!actions.saveCredentials || action.busy} />
        <p className="text-small text-fg-muted">Saving creates a local private version. It does not connect to the exchange or check the account. Saved secrets are never shown here.</p>
        {inUse.length > 0 && <p className="text-small text-misses-fg">{busyText(inUse)}</p>}
        {refused && <p role="alert" className="text-dense text-fail-fg">Not saved: {refused}</p>}
        <LiveActionFailure failed={action.failed} />
      </form> : <FormButton onClick={() => edit(true)}>{demo ? "Add or replace demo credentials…" : "Add or replace live credentials…"}</FormButton>}
      <LiveNotifications notify={view.notify} actions={actions} />
    </div>
  </LiveDialogFrame>;
}

function LiveCredentialVersions({ demo, credentials, inUse, onHost, remove }: {
  demo: boolean; onHost: LiveEnvironment | null; credentials: readonly LiveCredential[]; inUse: readonly LiveRun[]; remove?: (ref: string) => Promise<LiveRequest>;
}) {
  const zone = useTimeZone(), using = (credential: LiveCredential) => inUse.filter((run) => credential.runIds.includes(run.id));
  return <div className="space-y-3">
    {credentials.length === 0 ? <p className="text-fg-muted">No {demo ? "demo" : "live"} credential version is available.</p> : credentials.map((credential) => {
      const saved = dateTime(nsMilliseconds(credential.savedAt), zone, "millisecond");
      return <div key={credential.ref} className="space-y-3 rounded-control border border-line p-3 [&_dd]:wrap-anywhere">
        <div className="flex flex-wrap items-baseline gap-2"><p className="font-semibold">{demo ? "Binance Demo Trading" : "Binance Futures"}</p>
          <span className="text-small text-fg-muted">{credential.selected ? "Selected" : "Saved version"}</span></div>
        <KeyValues items={[["Saved", saved], ["Local copy", credential.available === null ? "Unknown" : credential.available ? "Available" : "Unavailable"],
          ["Used by", credential.runIds.length ? `${credential.runIds.length} retained run${credential.runIds.length === 1 ? "" : "s"}` : "No runs"]]} />
        <details className="text-small text-fg-faint"><summary className="cursor-pointer">Version details</summary>
          <div className="mt-2 space-y-1 break-all font-mono"><p>{credential.ref}</p>{credential.runIds.map((id) => <p key={id}>{id}</p>)}</div>
        </details>
        {credential.removed ? <p className="text-small text-fg-faint">Local copy removed · history retained</p> : onHost ? <p className="text-small text-fg-muted">{busyText(using(credential))} {keyOnHost(onHost, credential.ref)}</p> : <LiveCredentialRemove credentialRef={credential.ref} remove={remove}
          inUse={using(credential)} />}
      </div>;
    })}
  </div>;
}

/** `inUse`: the runs still running or unresolved that use this version. */
function LiveCredentialRemove({ credentialRef, remove, inUse }: {
  credentialRef: string; remove?: (ref: string) => Promise<LiveRequest>; inUse: readonly LiveRun[];
}) {
  const [open, setOpen] = useState(false), [refused, setRefused] = useState<string | null>(null), action = useLiveAction();
  const busy = busyText(inUse);
  const submit = () => {
    if (!remove) return;
    setRefused(null);
    void action.submit(async () => { const refusal = refusalOf(await remove(credentialRef)); setRefused(refusal); if (!refusal) setOpen(false); });
  };
  return open ? <div className="space-y-3 border-t border-line pt-3">
        <p className="font-semibold">Remove this local credential copy?</p>
        <p className="text-small text-fg-muted">The service checks whether this version can be removed. Removing it keeps non-secret history and does not revoke the key at the exchange. An older version is not selected automatically.</p>
        {busy && <p className="text-small text-misses-fg">{busy}</p>}
        {refused && <p role="alert" className="text-dense text-fail-fg">Not removed: {refused}</p>}
        <LiveActionFailure failed={action.failed} />
        <div className="flex flex-wrap justify-end gap-2">
          <FormButton onClick={() => { setRefused(null); setOpen(false); }}>Cancel</FormButton>
          <FormButton primary disabled={!remove || action.busy || !!busy} onClick={submit}>{action.busy ? "Submitting…" : "Remove local copy"}</FormButton>
        </div>
  </div> : <div className="space-y-2">
    {busy && <p className="text-small text-misses-fg">{busy}</p>}
    <FormButton disabled={!remove || action.busy || !!busy} onClick={() => setOpen(true)}>Remove local copy…</FormButton>
  </div>;
}

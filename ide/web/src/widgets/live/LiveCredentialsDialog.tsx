import { useId, useState } from "react";
import type { LiveTradingActions, LiveTradingView, LiveCredential } from "../../model/liveTrading";
import { FormButton, TextField } from "../../ui/chat/Field";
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

/** This component unmounts when closed; secrets live only in this form and its explicit save call, which keeps them in
 *  memory only until Live replies, so Send again can repeat that save (lib/liveTradingCommands.ts). */
export function LiveCredentialsDialog({ view, actions, close }: {
  view: LiveTradingView; actions: LiveTradingActions; close: () => void;
}) {
  const form = useId(), action = useLiveAction(), environment = useLiveEnvironment(), demo = environment === "demo";
  const versions = view.credentials[environment];
  const [editing, edit] = useState(versions.length === 0), [key, setKey] = useState(""), [secret, setSecret] = useState("");
  const clear = () => { setKey(""); setSecret(""); };
  // Switching environment drops what was typed: a key is saved only under the environment it was typed for.
  const [typedFor, setTypedFor] = useState(environment);
  if (typedFor !== environment) { setTypedFor(environment); clear(); edit(versions.length === 0); }
  const save = () => {
    if (!actions.saveCredentials) return;
    const input = { environment, api_key: key, api_secret: secret };
    clear();
    void action.submit(() => actions.saveCredentials!(input));
  };
  return <LiveDialogFrame notice={view.notice} open close={close} narrow title="Live settings" description="Exchange API keys for your Live runs, and where Live sends its notifications."
    footer={editing ? <><FormButton onClick={() => { clear(); edit(false); }}>Cancel editing</FormButton>
      <FormButton primary type="submit" form={form} disabled={!actions.saveCredentials || action.busy || !typed(key) || !typed(secret)}>{action.busy ? "Submitting…" : "Save credentials"}</FormButton></>
      : <FormButton onClick={close}>Done</FormButton>}>
    <div className="space-y-4">
      <LiveNoReplies view={view} actions={actions} which={(request) => request.action === "credential_save" || request.action === "credential_remove"} />
      <div className="space-y-2">
        <LiveEnvironmentSwitch disabled={action.busy} />
        <p className="text-small text-fg-muted">{demo
          ? "Binance Demo Trading keys, from binance.com demo trading (API Management). A demo run trades its own account and prices, never the real one."
          : "Keys of your real Binance Futures account. Turn withdrawals off and restrict the key to this server's IP."}</p>
      </div>
      <LiveCredentialVersions demo={demo} credentials={versions} remove={actions.removeCredential && ((ref) => actions.removeCredential!(ref, environment))} />
      {editing ? <form id={form} className="space-y-4 border-t border-line pt-4" onSubmit={(event) => { event.preventDefault(); save(); }}>
        <TextField label="API key" type="password" autoComplete="off" spellCheck={false} value={key} onValue={setKey} disabled={!actions.saveCredentials || action.busy} />
        <TextField label="API secret" type="password" autoComplete="new-password" spellCheck={false} value={secret} onValue={setSecret} disabled={!actions.saveCredentials || action.busy} />
        <p className="text-small text-fg-muted">Saving creates a local private version. It does not connect to the exchange or check the account. Saved secrets are never shown here.</p>
        <LiveActionFailure failed={action.failed} />
      </form> : <FormButton onClick={() => edit(true)}>{demo ? "Add or replace demo credentials…" : "Add or replace live credentials…"}</FormButton>}
      <LiveNotifications notify={view.notify} actions={actions} />
    </div>
  </LiveDialogFrame>;
}

function LiveCredentialVersions({ demo, credentials, remove }: {
  demo: boolean; credentials: readonly LiveCredential[]; remove?: (ref: string) => void | Promise<void>;
}) {
  const zone = useTimeZone();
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
        {credential.removed ? <p className="text-small text-fg-faint">Local copy removed · history retained</p> : <LiveCredentialRemove credentialRef={credential.ref} remove={remove} />}
      </div>;
    })}
  </div>;
}

function LiveCredentialRemove({ credentialRef, remove }: { credentialRef: string; remove?: (ref: string) => void | Promise<void> }) {
  const [open, setOpen] = useState(false), action = useLiveAction();
  return open ? <div className="space-y-3 border-t border-line pt-3">
        <p className="font-semibold">Remove this local credential copy?</p>
        <p className="text-small text-fg-muted">The service checks whether this version can be removed. Removing it keeps non-secret history and does not revoke the key at the exchange. An older version is not selected automatically.</p>
        <LiveActionFailure failed={action.failed} />
        <div className="flex flex-wrap justify-end gap-2">
          <FormButton onClick={() => setOpen(false)}>Cancel</FormButton>
          <FormButton primary disabled={!remove || action.busy} onClick={() => { if (remove) void action.submit(async () => { await remove(credentialRef); setOpen(false); }); }}>{action.busy ? "Submitting…" : "Remove local copy"}</FormButton>
        </div>
  </div> : <FormButton disabled={!remove || action.busy} onClick={() => setOpen(true)}>Remove local copy…</FormButton>;
}

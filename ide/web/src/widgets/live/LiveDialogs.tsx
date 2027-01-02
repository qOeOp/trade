import { useLiveCredentialsOpen, useLivePlace, closeLiveCredentials } from "../../state/liveWorkspace";
import { toldByLine } from "../../model/liveLaunchText";
import { LiveCredentialsDialog } from "./LiveCredentialsDialog";

/** Mounted once in App. Overlay forms unmount on close. A new run starts inline on the Live page, never here. */
export function LiveDialogs() {
  const { machine, view, actions } = useLivePlace();
  // Why a machine takes no run stands once, in its line of Run on.
  const said = machine !== null && toldByLine(view) ? { ...view, notice: null } : view;
  return useLiveCredentialsOpen() ? <LiveCredentialsDialog key={machine} view={said} actions={actions} close={closeLiveCredentials} /> : null;
}

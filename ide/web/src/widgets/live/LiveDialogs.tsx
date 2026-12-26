import { useLiveCredentialsOpen, useLivePlace, closeLiveCredentials } from "../../state/liveWorkspace";
import { LiveCredentialsDialog } from "./LiveCredentialsDialog";

/** Mounted once in App. Overlay forms unmount on close. A new run starts inline on the Live page, never here. */
export function LiveDialogs() {
  const { machine, view, actions } = useLivePlace();
  return useLiveCredentialsOpen() ? <LiveCredentialsDialog key={machine} view={view} actions={actions} close={closeLiveCredentials} /> : null;
}

import { useLiveTrading } from "../../state/liveTrading";
import { useLiveCredentialsOpen, closeLiveCredentials } from "../../state/liveWorkspace";
import { LiveCredentialsDialog } from "./LiveCredentialsDialog";

/** Mounted once in App. Overlay forms unmount on close. A new run starts inline on the Live page, never here. */
export function LiveDialogs() {
  const { view, actions } = useLiveTrading();
  return useLiveCredentialsOpen() ? <LiveCredentialsDialog view={view} actions={actions} close={closeLiveCredentials} /> : null;
}

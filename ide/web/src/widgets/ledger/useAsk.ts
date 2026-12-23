import { useState } from "react";
import type { RunningLedger, SetupRefusal } from "../../lib/setupApi";

/** One request at a time from a page of the ledger's: `asking` while it is out, its answer to `done`, or why it was
 *  refused, shown until a later one is not. */
export function useAsk(done: (ledger: RunningLedger) => void) {
  const [refusal, setRefusal] = useState<SetupRefusal | null>(null), [asking, setAsking] = useState(false);
  const ask = async (call: () => Promise<RunningLedger | SetupRefusal>) => {
    setAsking(true);
    const answer = await call();
    setAsking(false);
    if ("code" in answer) setRefusal(answer); else { setRefusal(null); done(answer); }
  };
  return { refusal, asking, ask };
}

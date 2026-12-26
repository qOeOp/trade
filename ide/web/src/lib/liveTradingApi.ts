import { remoteLive } from "./plane";
import { getJson, pageFetch } from "./transport";
import type { LiveReply } from "./liveTradingDto";

export class LiveApiError extends Error {
  constructor(readonly code: string, message: string, readonly requestId?: string) { super(message); }
}
export type LiveApi = <T>(path: string, input?: { body?: unknown }) => Promise<T>;

/** Where a page whose Live is remote sends `path`: a candidate's research to this computer, the rest to the one
 *  registered machine (paper/machines.py). With several it sends nothing: a request must not reach another one. */
async function remoteBase(path: string): Promise<string> {
  if (path.startsWith("/candidates/")) return "/api/exec/live";
  const found = await getJson<{ machines: { name: string }[] }>("/api/exec/machines");
  if (found.kind !== "ready") throw new LiveApiError("LIVE_UNAVAILABLE", "No reply from Live.");
  const [machine, another] = found.body.machines;
  if (!machine) throw new LiveApiError("EXEC_REMOTE_UNCONFIGURED", "No remote machine is registered.");
  if (another) throw new LiveApiError("EXEC_MACHINE_CHOICE", "Several remote machines are registered.");
  return `/api/exec/remote/${machine.name}/live`;
}

/** Only pageFetch's proved pre-forward nonce renewal repeats a POST by itself; any other repeat is the user's Send again. */
export const liveApi: LiveApi = async <T,>(path: string, input: { body?: unknown } = {}): Promise<T> => {
  const live = remoteLive() ? await remoteBase(path) : "/api/live";
  let response: Response;
  try {
    response = await pageFetch(`${live}${path}`, {
      method: input.body === undefined ? "GET" : "POST", cache: "no-store",
      headers: input.body === undefined ? undefined : { "content-type": "application/json" },
      body: input.body === undefined ? undefined : JSON.stringify(input.body),
    });
  } catch { throw new LiveApiError("LIVE_UNAVAILABLE", "No reply from Live."); }
  if (response.status === 401) throw new LiveApiError("AUTH_REQUIRED", "Sign in again. Active runs continue on the server.");
  let reply: LiveReply<T>;
  try { reply = await response.json(); }
  catch { throw new LiveApiError("LIVE_RESPONSE_UNKNOWN", "The Live service did not return a readable reply."); }
  if (reply?.ok === true && response.ok) return reply.data;
  if (reply?.ok === false && typeof reply.error?.code === "string" && typeof reply.error.message === "string") {
    // HTTP failure does not establish whether the operation already produced partial effects.
    throw new LiveApiError(reply.error.code, reply.error.message, reply.request_id);
  }
  throw new LiveApiError("LIVE_RESPONSE_UNKNOWN", "The Live service reply could not be confirmed.");
};

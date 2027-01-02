// A deployment's first start (`ledger service run --setup`, forwarded by the page's server under /api/setup/).
import { pageFetch } from "./transport";

export type SetupRefusal = { code: string; message: string };
export type Setup = {
  state: "waiting" | "running" | "done" | "blocked";
  repository: string | null;
  /** The ledger is kept on this computer only, with no DoltHub repository (yet). */
  local: boolean;
  public_key: string | null;
  /** Why no key could be made, which refuses only a DoltHub repository. */
  key_refusal: SetupRefusal | null;
  step: string | null;
  refusal: SetupRefusal | null;
};

const URL = "/api/setup/";
const isSetup = (value: unknown): value is Setup => typeof (value as Setup | null)?.state === "string";

/** One request under `path`: the answer `is` knows, or why it was refused or none came. */
async function post<T extends object>(path: string, body: object, is: (value: unknown) => value is T): Promise<T | SetupRefusal> {
  const failed = (message: string) => ({ code: "SETUP_UNAVAILABLE", message });
  try {
    const response = await pageFetch(`${URL}${path}`, {
      method: "POST", cache: "no-store", headers: { "content-type": "application/json" }, body: JSON.stringify(body),
    });
    if (response.status === 401) return { code: "AUTH_REQUIRED", message: "Your session expired: sign in, then ask again." };  // the sign-in's page, not JSON
    const answer = await response.json() as T | SetupRefusal;
    return is(answer) || "code" in answer ? answer : failed(`${response.status}`);
  } catch (error) {
    return failed(String(error));
  }
}

/** Where the first start stands; "none" with no setup port behind this page; "down" when none answers now, which
 *  is also how a service that has its ledger and never opened the port looks. */
export async function readSetup(): Promise<Setup | "none" | "down"> {
  try {
    const response = await pageFetch(URL, { cache: "no-store" });
    if (response.status === 404) return "none";
    const body: unknown = await response.json();
    return response.ok && isSetup(body) ? body : "down";
  } catch {
    return "down";
  }
}

/** Starts the first start with `repository`, or with no repository when it is `local`; what the service answered, or
 *  why it refused. */
export const askSetup = (repository: string | { local: true }): Promise<Setup | SetupRefusal> =>
  post("", typeof repository === "string" ? { repository } : repository, isSetup);

/** Refusals of the repository: the page goes back to asking for it. */
const OF_REPOSITORY = new Set(["BOOTSTRAP_FAILED", "REMOTE_INVALID", "SERVICE_CHECK_FAILED", "ISOLATION_BREACH", "USAGE_ERROR"]);
export const refusesRepository = (refusal: SetupRefusal | null) => refusal !== null && OF_REPOSITORY.has(refusal.code);
export const refusesKey = (refusal: SetupRefusal | null) => refusal?.code === "DOLTHUB_CREDENTIALS";

/** A question the page is asking. A repository the deployment already names is not asked for, unless it failed or
 *  the operator went back to change it. */
export const question = (setup: Setup, refusal: SetupRefusal | null, repository: string | null, changing: boolean): "repository" | "key" =>
  changing || refusesRepository(refusal) || !(repository ?? setup.repository) ? "repository" : "key";

/** What the page's field may hold before it is worth asking, as the service reads it (ledger/first_run.py origin_of). */
export const namesRepository = (text: string) =>
  /^(?:(?:https?:\/\/)?(?:www\.)?dolthub\.com\/repositories\/[\w-]+\/[\w-]+(?:[/?#].*)?|(?:https:\/\/doltremoteapi\.dolthub\.com\/)?[\w-]+\/[\w-]+\/?)$/.test(text.trim());

/** A step of the bootstrap, as the page shows it. */
export function stepLine(step: string | null): string {
  const text = (step ?? "starting").replace("https://doltremoteapi.dolthub.com/", "");
  return `${text[0]!.toUpperCase()}${text.slice(1)}…`;
}

/** What the running ledger's page answers (`ledger.running_page`) once the first start is done. */
export type Connect = { state: "idle" | "running" | "done" | "failed"; step: string | null; refusal: SetupRefusal | null };
export type RunningLedger = {
  state: "done";
  /** No remote: the research is on this computer only. */
  local: boolean;
  repository: string | null;
  public_key: string | null;
  connect: Connect;
  /** Why the ledger could not be read just now (its server restarting, say). */
  refusal: SetupRefusal | null;
  /** A ledger kept here: its backup beside it and the second location the user named; null once published. */
  backups: Backups | null;
  /** The ledger's version line, and the move to a later line the user confirmed that has not happened yet. */
  line: string;
  cutover: { version: string; line: string; from_line: string; confirmed_at: string } | null;
};
export type Backups = {
  first: { path: string | null; synced_at: string | null };
  second: { path: string; available: boolean; synced_at: string | null; error: string | null } | null;
  /** The directory removable disks are mounted under, shared with the ledger; null when none is. */
  media: string | null;
};
const isRunning = (value: unknown): value is RunningLedger => typeof (value as RunningLedger | null)?.connect === "object";

/** The running ledger's page, or null when none answers (no setup port behind this page, or the ledger is down). */
export async function readLedger(): Promise<RunningLedger | null> {
  try {
    const response = await pageFetch(URL, { cache: "no-store" });
    const body: unknown = response.ok ? await response.json() : null;
    return isRunning(body) ? body : null;
  } catch {
    return null;
  }
}

const ask = (path: string, body: object) => post(path, body, isRunning);

/** Makes the DoltHub key (only into an empty key directory) and answers with its public half. */
export const makeKey = () => ask("key", {});
/** The user's confirmation of the move to `version`, of a later line, for the setup container to make; or taken back. */
export const confirmCutover = (version: string) => ask("cutover", { version });
export const withdrawCutover = () => ask("cutover", { withdraw: true });
/** Names `path` the second backup location of the ledger kept here, synced at once and in the service's rounds. */
export const addBackup = (path: string) => ask("backup", { path });
/** Connects the ledger kept here to `repository`: checked idle, restarted with the key, published. */
export const connectDoltHub = (repository: string) => ask("connect", { repository });

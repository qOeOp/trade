// How the page reaches its own server, which forwards to the product and the services behind it. Their refusals
// are { code, message }, as the product's are. Live parses its own reply envelope (lib/liveTradingApi.ts).

export class ApiError extends Error {
  readonly code: string;
  /** What the refusal says to do next (`next_actions`), none when it names none. */
  readonly next: string[];

  constructor(code: string, message: string, next: string[] = []) {
    super(message);
    this.code = code;
    this.next = next;
  }
}

/** `name`_UNAVAILABLE when the page's own server did not answer at all (stopped, network down), as against the server
 *  answering that its service is unavailable: the first says nothing about the service behind the server. */
export class NoAnswer extends ApiError {}

/** An error in one line: a refusal as `CODE: message`. */
export const errorText = (e: unknown) => (e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));

/** The page's token for Paper, setup and Live writes; empty when none of them is configured. */
const paperToken = () => document.querySelector<HTMLMetaElement>('meta[name="trade-paper-token"]')?.content ?? "";

// An expired sign-in: OAuth2 Proxy in front of a deployment answers every /api request 401 once its session cookie
// lapses, and keeps doing so until the operator signs in again, which reloads the page. From the first 401 the page
// stops asking (lib/polled.ts checks signedOut) and says to sign in (state/session.ts).
let expired = false;
let onExpired: () => void = () => {};
/** What the page says in place of the graph when it cannot read it for an expired sign-in. */
export const SIGN_IN = "Sign in again to read the ledger.";
/** Whether an answer of the page's server has said its sign-in expired. */
export const signedOut = () => expired;
/** What to do once when the sign-in expires. */
export const whenSignedOut = (act: () => void) => { onExpired = act; if (expired) act(); };

/** Any request to the page's own server. A write refused before forwarding after a release can renew its nonce and
 *  retry exactly once. */
export async function pageFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const writing = !["GET", "HEAD"].includes((init.method ?? "GET").toUpperCase());
  const send = () => {
    if (!writing) return fetch(url, init);
    const headers = new Headers(init.headers);
    headers.set("x-trade-paper-token", paperToken());
    return fetch(url, { ...init, headers });
  };
  let response = await send();
  const renewed = writing && response.status === 403 ? response.headers.get("x-trade-paper-token") : null;
  const meta = renewed && document.querySelector<HTMLMetaElement>('meta[name="trade-paper-token"]');
  if (meta && renewed) { meta.content = renewed; response = await send(); }
  if (response.status === 401 && !expired) { expired = true; onExpired(); }
  return response;
}

/** A refusal's `next_actions` as the page shows them: its strings, none when it names none. */
const steps = (found: unknown): string[] =>
  Array.isArray(found) ? found.filter((step): step is string => typeof step === "string") : [];

/** One JSON request to the service `name` (PAPER) under `url`; throws its refusal as an ApiError, `name`_UNAVAILABLE
 *  when nothing answered and `name`_FAILED when the answer is not JSON. `signIn`, when given, is what a 401 says. */
export async function serviceApi<T>(name: string, url: string, init: { method?: string; body?: unknown } = {}, signIn?: string): Promise<T> {
  let response: Response;
  try {
    response = await pageFetch(url, {
      method: init.method ?? "GET", cache: "no-store",
      headers: init.body === undefined ? undefined : { "content-type": "application/json" },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    });
  } catch (error) {
    throw new NoAnswer(`${name}_UNAVAILABLE`, String(error));
  }
  if (signIn && response.status === 401) throw new ApiError("AUTH_REQUIRED", signIn);
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => ({ code: `${name}_FAILED`, message: `${response.status} ${response.statusText}` }));
  if (!response.ok) {
    const refused = body.error ?? body;  // the page's server wraps its own refusals of /api/exec (live_proxy.py failure)
    throw new ApiError(refused.code ?? `${name}_FAILED`, refused.message ?? "", steps(refused.next_actions));
  }
  return body as T;
}

/** A read the page's server did not answer with its JSON: the product's refusal with the steps it names
 *  (`next_actions`, none when it names none), or why there is none (no such route, the product did not answer, the
 *  page offline). */
export type Unread = { kind: "refused"; code: string; message: string; next: string[] } | { kind: "absent"; message: string };

// The page's server's own failures, as against the product's refusals.
const SERVED = new Set(["PRODUCT_UNAVAILABLE", "PRODUCT_FAILED", "BAD_REQUEST", "NOT_FOUND"]);

/** One GET of the page's server: its JSON answer, or why there is none. */
export async function getJson<T>(url: string): Promise<{ kind: "ready"; body: T } | Unread> {
  try {
    const response = await pageFetch(url, { cache: "no-store" });
    const body = await response.json().catch(() => null) as (T & { code?: string; message?: string; next_actions?: unknown }) | null;
    if (response.ok && body) return { kind: "ready", body };
    if (body?.code && !SERVED.has(body.code)) {
      return { kind: "refused", code: body.code, message: body.message ?? "", next: steps(body.next_actions) };
    }
    if (body?.code === "NOT_FOUND") return { kind: "absent", message: `${body.message} is not served by this IDE` };
    return { kind: "absent", message: body?.message ?? (response.ok ? "the answer is not JSON" : `HTTP ${response.status}`) };
  } catch (error) {
    return { kind: "absent", message: String(error) };
  }
}

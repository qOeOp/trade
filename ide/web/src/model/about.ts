// What `/api/about` answers (ide/research_graph/serve.py) and how the About panel names it.

type Refusal = { code: string; message?: string };
export type About = {
  version: string | null;
  build: string;
  /** The product's newest released version, or null while it is unknown. */
  released: string | null;
  /** This version was withdrawn and its line has no newer one: its services start no research. */
  withdrawn: boolean;
  ledger: {
    running: boolean; remote: string | null; unpublished: boolean; commit: string | null;
    behind_seconds: number | null; diverged: boolean;
  } | null;
  refusal?: Refusal;
};
export type PaperHealth = { memory_budget: number; runtime: string | null };
type Place = { name: string; href: string | null };

const DOLTHUB = "https://doltremoteapi.dolthub.com/";
const PRODUCT = "https://github.com/qOeOp/trade";

export const commitHref = (build: string) => `${PRODUCT}/commit/${build}`;
export const releaseHref = (version: string) => `${PRODUCT}/releases/tag/v${version}`;
export const guideHref = (path: string) => `${PRODUCT}/blob/main/${path}`;

/** Where the ledger is published: a DoltHub repository by its name and page, any other remote as it is. */
export function placeOf(remote: string): Place {
  if (!remote.startsWith(DOLTHUB)) return { name: remote, href: null };
  const name = remote.slice(DOLTHUB.length);
  return { name, href: `https://www.dolthub.com/repositories/${name}` };
}

/** The ledger's line when it has no place to name: the reason, or that it is published nowhere. */
export function ledgerGap(about: About): string | null {
  if (about.refusal) return about.refusal.code;
  if (!about.ledger?.running) return "Not readable";
  return about.ledger.remote ? null : "Not published";
}

// A write publishes itself within seconds, a replay's early commits within the service's 5-minute retry.
const LAG_SECONDS = 15 * 60;
const ageOf = (seconds: number) => seconds < 7200 ? `${Math.floor(seconds / 60)} min`
  : seconds < 172800 ? `${Math.floor(seconds / 3600)} h` : `${Math.floor(seconds / 86400)} d`;

/** The public copy's fault, when it has one: changed elsewhere, or behind for longer than publishing takes. The short
 *  text is the status bar's, the long one the About panel's. */
export function publicCopyFault(about: About): { short: string; long: string } | null {
  const ledger = about.ledger;
  if (!ledger?.unpublished) return null;
  if (ledger.diverged) return {
    short: "Public copy: changed elsewhere",
    long: "Its history changed elsewhere, so publishing is refused and nothing reaches it until you decide.",
  };
  if (ledger.behind_seconds !== null && ledger.behind_seconds < LAG_SECONDS) return null;
  const age = ledger.behind_seconds === null ? "" : ` ${ageOf(ledger.behind_seconds)}`;
  return {
    short: `Public copy: behind${age}`,
    long: `Behind this ledger${age && ` by${age}`}: publishing keeps failing. The ledger service retries every 5 minutes; ledger publish shows why.`,
  };
}

const parts = (version: string) => version.split(".").map(Number);
const newer = (a: string, b: string) => {
  const [x, y] = [parts(a), parts(b)];
  const at = x.findIndex((n, i) => n !== y[i]);
  return at >= 0 && x[at]! > (y[at] ?? 0);
};

/** A newer version than this deployment runs, when one is released: a machine set up by the atelier plugin moves by
 *  itself, the release host at its next release tick. The short text is the status bar's,
 *  the long one the About panel's. */
export function releaseBehind(about: About): { short: string; long: string } | null {
  if (!about.version || !about.released || !newer(about.released, about.version)) return null;
  return {
    short: `Behind v${about.released}`,
    long: `Version ${about.released} is released and this deployment runs ${about.version}. Set up by the atelier plugin, `
      + "the services move to a newer release of their line by themselves once no task runs, and to a later line once you "
      + "confirm it on the page your Agent's status links. The "
      + "release host moves at its next release tick.",
  };
}

/** The paper daemon's line: the memory its runs may reserve together. */
export const paperLine = (health: PaperHealth) => `Runs reserve up to ${(health.memory_budget / 1024).toFixed(1)} GiB`;

/** The runtime image by the start of its digest, or as it is named when it has none. */
export const runtimeDigest = (runtime: string) => runtime.match(/sha256:[0-9a-f]{8}/)?.[0] ?? runtime;

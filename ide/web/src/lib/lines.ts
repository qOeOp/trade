/** A line change retains a pinned ledger snapshot, but drops the previous graph's scope and selection. */
export function lineHref(href: string, line: string): string {
  const url = new URL(href);
  url.searchParams.set("line", line);
  url.searchParams.delete("since");
  url.hash = "";
  return `${url.pathname}${url.search}`;
}

/** This page without the address's `names` (and its selected version): `at` and `since` to follow the ledger's head,
 *  `line` to draw the line the ledger opens on. */
export function withoutHref(href: string, ...names: string[]): string {
  const url = new URL(href);
  for (const name of names) url.searchParams.delete(name);
  url.hash = "";
  return `${url.pathname}${url.search}`;
}

/** This page on line `line` with `version` selected and no run, stage or replay named. A page opened without
 *  a line has none in its address, and which line it draws changes with the open ones, so a link names it. */
export function versionHref(href: string, line: string, version: string): string {
  const url = new URL(href);
  url.searchParams.set("line", line);
  for (const other of ["live", "run", "stage", "trial"]) url.searchParams.delete(other);
  url.hash = encodeURI(version);
  return url.href;
}

/** The page on line `line` with `version` selected and, on the Runs page, paper run `run` picked
 *  (`run=`, which the page drops once it has picked it), and `stage` shown of it (`stage=`, the same). */
export function runHref(href: string, line: string, version: string, run: number, stage?: string): string {
  const url = new URL(lineHref(href, line), href);
  url.searchParams.set("run", String(run));
  if (stage) url.searchParams.set("stage", stage);
  return `${url.pathname}${url.search}#${encodeURI(version)}`;
}

/** The page on line `line` with `version` selected and the backtest of its replay `trial` shown (`trial=`, which the
 *  page drops once it has picked it). */
export function trialHref(href: string, line: string, version: string, trial: number): string {
  const url = new URL(lineHref(href, line), href);
  url.searchParams.set("trial", String(trial));
  return `${url.pathname}${url.search}#${encodeURI(version)}`;
}

/** A line as `line list --all --full` gives it: `name`, its start version, its development period (`dev_start` to
 *  `dev_end`, UTC days), `candidates`, the candidates its research graph draws, and a closed line's closing `summary`. */
export type ResearchLine = {
  name: string; start: string; dev_start: string; dev_end: string; closed: boolean; candidates: string[]; summary?: string | null;
  targets?: { max_drawdown?: number | null; annual_return?: number | null } | null;
};

/** A line's versions in the order the version pickers offer them (a phone's Run paper, the release host's toolbar): its recommended one first, then the newest first. */
export const offered = (line: ResearchLine, recommended: string | null | undefined) => {
  const newest = [...line.candidates].reverse();
  return recommended && newest.includes(recommended) ? [recommended, ...newest.filter((c) => c !== recommended)] : newest;
};

/** The line whose graph draws `version`: the newest open one, else the newest. */
export function lineOf(lines: readonly ResearchLine[], version: string): ResearchLine | null {
  const holding = lines.filter((l) => l.candidates.includes(version));
  return holding.filter((l) => !l.closed).at(-1) ?? holding.at(-1) ?? null;
}

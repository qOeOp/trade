// The comparison of the version a page opens, read once per version, commit and build (the commit its graph was drawn
// at, so a graph kept across a head that does not reach it keeps its answers): the bootstrap behind it
// runs only for a version somebody looks at, and an answer stays in the browser. A failure is shown but kept by
// neither, so the next time the version is opened it is asked again (CF-30). A version
// compares its registration's last research run when that run passed, as the graph does; any other has nothing to ask for.
import { keep, readKept } from "../lib/storage";
import { getJson } from "../lib/transport";
import { lastRun } from "../model/stage";
import type { Candidate } from "../model/types";
import { useView } from "../model/view";
import { reads, type Read } from "./reads";

/** `research comparison` of the version, as the page's own server gives it under /api/comparison: null when it has none. */
type Compared = { comparison: NonNullable<Candidate["comparison"]> | null };
const KIND = "comparison", KEPT = 512;
const { useRead } = reads<Compared>(async (url, key) => {
  const kept = await readKept<Compared>(KIND, key);
  if (kept) return { kind: "ready", body: kept };
  const found = await getJson<Partial<Compared>>(url);
  if (found.kind !== "ready") return found;
  const body = { comparison: found.body.comparison ?? null };
  void keep(KIND, key, body, KEPT);
  return { kind: "ready", body };
});

/** What the graph would have compared for this version: its registration and last research run, if that passed. */
function job(c: Candidate): { registration: string; trial: number } | null {
  const last = lastRun(c);
  return c.registration && last?.status === "passed" ? { registration: c.registration, trial: last.trial_id } : null;
}

export function useComparison(c: Candidate): Read<Compared> {
  const scope = useView().scope, at = scope?.drawn_commit ?? scope?.ledger_commit ?? null, wanted = job(c);
  const key = wanted && at && `${scope?.build ?? ""} ${wanted.registration} ${wanted.trial} ${at}`;
  const { read } = useRead(key, wanted && at && `/api/comparison?${new URLSearchParams({ registration: wanted.registration, trial_id: String(wanted.trial), at })}`);
  return key ? read : { kind: "ready", body: { comparison: null } };
}

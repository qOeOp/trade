// A line's gates and review readings (`research state`, from the page's own server under /api/state at the commit the
// graph was drawn at): the graph leaves out the market-day gate and the due change of approach, whose
// reading compares the line's latest runs, so they are read only when the line menu opens. A failure is shown and
// asked again the next time the menu opens.
import { getJson } from "../lib/transport";
import { useView } from "../model/view";
import { reads } from "./reads";

type LineState = {
  ledger_commit: string;
  gates: { code: string; message: string }[];
  review_every: number;
  /** The line's research runs since its latest recommendation, of its execution identity. */
  unreviewed_trials: number[];
};
const { useRead } = reads<LineState>(getJson);

/** The line's state at the drawn commit, read when the calling component mounts (the line menu opening). */
export function useLineState(line: string) {
  const scope = useView().scope, at = scope?.drawn_commit ?? scope?.ledger_commit ?? null;
  const url = line && at && `/api/state?${new URLSearchParams({ line, at })}`, { read } = useRead(url, url);
  return url ? read : null;
}

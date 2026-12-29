import { runKey } from "../lib/paperApi";
import { useEffect, useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import { Command } from "cmdk";
import { ACTIVE } from "../model/chain";
import type { LineageWidget } from "../model/types";
import { useAtom } from "../state/atom";
import { useSnapshot } from "../state/market";
import { showCoin, showVersion } from "../state/navigate";
import { useLineReadings } from "../state/researchReadings";
import { useResearchLines } from "../state/researchLines";
import { select, useSelection } from "../state/selection";
import { paletteOpen, showRunsPage } from "../state/shell";
import { isStopping, startDialog, starting, stopDialog, stopping, usePaperRuns, usePaperService } from "../state/paper";
import { offered } from "../lib/lines";
import { executionPlane } from "../lib/plane";
import { machinesDialog, useMachines } from "../state/machines";
import { plural } from "../lib/format";
import { Kbd, SCRIM } from "../ui/primitives";
import { VersionLine, VersionName } from "../widgets/VersionLine";
import type { Action } from "./commands";
import { returnFocus } from "./returnFocus";

const ITEM = "flex cursor-pointer items-center gap-3 rounded-control px-2 py-1";
/** A version the palette offers: by its reading in the graph, or by name on the release host, which draws none. */
type Version = { id: string; value: string; mark: ReactNode; change: string | null; show: () => void };

/** ⌘K: jump to any version by name or by what it changed, to a contract of the Market snapshot already read
 *  (by symbol, base or coin name; none while no snapshot is read), or run a command. Contracts show once
 *  something is typed, above the versions: cmdk keeps its groups in order (it sorts only within one), and a
 *  version's long text matches almost any query loosely. "Run paper…" opens a second
 *  page, as cmdk's nested pages: the versions not running paper to pick from, the selected one first;
 *  Backspace on an empty query goes back. */
export function CommandPalette({ lineage, actions }: { lineage?: LineageWidget; actions: readonly Action[] }) {
  const open = useAtom(paletteOpen), selected = useSelection();
  const [page, setPage] = useState<"paper" | null>(null), [query, setQuery] = useState("");
  useEffect(() => { if (!open) { setPage(null); setQuery(""); } }, [open]);
  useEffect(() => returnFocus(paletteOpen), []);
  const coins = useSnapshot()?.coins ?? [];
  const { lines } = useResearchLines(), { lines: readings } = useLineReadings();
  // The release host's versions are its toolbar's (shell/toolbar/VersionWidget.tsx), and a pick does the same.
  const versions = useMemo((): Version[] => executionPlane()
    ? [...lines].reverse().filter((l) => !l.closed).flatMap((l) => offered(l, readings[l.name]?.recommended).map((id) => (
      { id, value: `${id} ${l.name}`, mark: <VersionName version={id} />, change: l.name, show: () => { select(id); showRunsPage(); } })))
    : [...(lineage?.nodes ?? [])].sort((a, b) => (b.x ?? -1) - (a.x ?? -1)).map((n) => (
      { id: n.id, value: `${n.id} ${n.trials.join(" ")} ${n.change ?? ""}`, mark: <VersionLine node={n} />, change: n.change ?? null, show: () => showVersion(n.id) })),
  [lineage, lines, readings]);
  const close = (run: () => void) => () => { paletteOpen.set(false); run(); };
  const paper = usePaperService() === "present";
  const listing = usePaperRuns(), runs = listing?.runs.filter((r) => ACTIVE.has(r.state)) ?? [];
  const asked = useAtom(stopping), stoppable = runs.filter((r) => !isStopping(r, asked));
  // With a remote machine registered a running version can still start elsewhere: the dialog says where.
  const own = useAtom(starting), several = useMachines().length > 0, busy = new Set(several ? [] : [...runs.map((r) => r.candidate), ...own.keys(), ...(listing?.starting ?? [])]);
  const idle = versions.filter((n) => !busy.has(n.id)), first = idle.find((n) => n.id === selected);
  const pickable = first ? [first, ...idle.filter((n) => n !== first)] : idle;
  const back = (e: KeyboardEvent) => { if (page && !query && e.key === "Backspace") { e.preventDefault(); setPage(null); } };
  return (
    <Command.Dialog open={open} onOpenChange={paletteOpen.set} label="Go to a version or run a command" onKeyDown={back}
                    overlayClassName={SCRIM}
                    contentClassName="fixed left-1/2 top-[14%] z-50 w-[640px] max-w-[calc(100vw-32px)] -translate-x-1/2 overflow-hidden rounded-popup border border-popup-border bg-popup shadow-popup">
      <Command.Input value={query} onValueChange={setQuery} placeholder={page ? "Run paper on which version…" : coins.length ? "Version, contract or command…" : "Version, change or command…"} autoFocus
                     className="w-full border-b border-line bg-transparent px-3 py-2 text-ui outline-none" />
      <Command.List className="max-h-96 overflow-auto p-1 text-dense">
        {page === "paper" ? (<>
          <Command.Empty className="px-3 py-6 text-center text-fg-faint">No matching version that is not running paper</Command.Empty>
          <Command.Group heading="Run paper on">
            {pickable.map((n) => (
              <Command.Item key={n.value} value={n.value} onSelect={close(() => startDialog.set(n.id))} className={ITEM}>
                {n.mark}
                <span className="min-w-0 flex-1 truncate text-small text-fg-faint">{n === first && <span className="text-fg-muted">Selected · </span>}{n.change}</span>
              </Command.Item>
            ))}
          </Command.Group>
        </>) : (<>
        <Command.Empty className="px-3 py-6 text-center text-fg-faint">No matching {coins.length ? "version, contract" : "version"} or command</Command.Empty>
        <Command.Group heading="Commands">
          {actions.filter((a) => a.id !== "palette").map((a) => (
            <Command.Item key={a.id} onSelect={close(a.run)} className="flex cursor-pointer items-center rounded-control px-2 py-1.5 text-fg-muted">
              {a.label}{a.keys && <span className="ml-auto"><Kbd>{a.keys}</Kbd></span>}
            </Command.Item>
          ))}
        </Command.Group>
        {paper && (
          <Command.Group heading="Paper">
            {stoppable.map((r) => (
              <Command.Item key={`stop:${runKey(r)}`} value={`Stop paper: ${r.candidate} ${r.machine ?? ""}`} onSelect={close(() => stopDialog.set(r))}
                            className="flex cursor-pointer items-center rounded-control px-2 py-1.5 text-fg-muted">Stop paper: {r.candidate}{r.machine && ` on ${r.machine}`}</Command.Item>
            ))}
            {idle.length > 0 && (
              <Command.Item key="run" value="Run paper…" onSelect={() => { setPage("paper"); setQuery(""); }}
                            className="flex cursor-pointer items-center rounded-control px-2 py-1.5 text-fg-muted">
                Run paper…<span className="ml-auto text-small text-fg-faint">{plural(idle.length, "version")}{!several && " not running"}</span>
              </Command.Item>
            )}
            {!executionPlane() && <Command.Item key="machines" onSelect={close(() => machinesDialog.set({ page: "list" }))}
                          className="flex cursor-pointer items-center rounded-control px-2 py-1.5 text-fg-muted">Remote machines…</Command.Item>}
          </Command.Group>
        )}
        {query && coins.length > 0 && (
          <Command.Group heading={`Contracts · ${coins.length}`}>
            {coins.map((c) => (
              <Command.Item key={c.symbol} value={`${c.symbol} ${c.base} ${c.name}`} onSelect={close(() => showCoin(c.symbol))} className={ITEM}>
                <span className="shrink-0">{c.base}</span>
                <span className="min-w-0 flex-1 truncate text-small text-fg-faint">{c.name}</span>
                <span className="shrink-0 text-small text-fg-faint">{c.symbol}</span>
              </Command.Item>
            ))}
          </Command.Group>
        )}
        <Command.Group heading={`Versions · ${versions.length}`}>
          {versions.map((n) => (
            <Command.Item key={n.value} value={n.value} onSelect={close(n.show)} className={ITEM}>
              {n.mark}
              <span className="min-w-0 flex-1 truncate text-small text-fg-faint">{n.change}</span>
            </Command.Item>
          ))}
        </Command.Group>
        </>)}
      </Command.List>
    </Command.Dialog>
  );
}

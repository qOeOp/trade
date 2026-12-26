import type { ReactNode } from "react";
import { copyText } from "../../lib/clipboard";
import { versionHref } from "../../lib/lines";
import { runKey } from "../../lib/paperApi";
import { useAtom } from "../../state/atom";
import { useView } from "../../model/view";
import { locate, openSource } from "../../state/editors";
import { select } from "../../state/selection";
import { useMachines } from "../../state/machines";
import { ACTIVE } from "../../model/chain";
import { isStopping, startDialog, stopping, stopDialog, usePaperRuns, usePaperService, useStarting } from "../../state/paper";
import { showRunsPage, showToolWindow } from "../../state/shell";
import { Menu, MenuItem, MenuSeparator } from "../../ui/ContextMenu";

/** The right-click menu of a version, the same wherever the version appears. */
export function VersionMenu({ id, children }: { id: string; children: ReactNode }) {
  const { line } = useView();
  const paper = usePaperService() === "present";
  const listing = usePaperRuns(), running = (listing?.runs ?? []).filter((r) => r.candidate === id && ACTIVE.has(r.state));
  const pending = useStarting(id), asked = useAtom(stopping), several = useMachines().length > 0;
  const taken = !several && listing?.memory?.full ? " · memory full" : "";
  return (
    <Menu title={id} items={<>
      <MenuItem icon="locate" label="Locate in graph" run={() => locate(id)} />
      <MenuItem icon="tool.inspector" label="Show in details" run={() => { select(id); showToolWindow("inspector", "right"); }} />
      <MenuItem icon="file.python" label="Open source" run={() => openSource(id)} />
      <MenuItem icon="tool.runs" label="Open runs" run={() => { select(id); showRunsPage(); }} />
      {paper && <>
        <MenuSeparator />
        {running.map((run) => {
          const halting = isStopping(run, asked), where = run.machine ? ` on ${run.machine}` : "";
          return <MenuItem key={runKey(run)} icon="stop" label={halting ? `Stopping paper${where}…` : `Stop paper${where}…`} disabled={halting} run={() => stopDialog.set(run)} />;
        })}
        {(several || !running.length) && <MenuItem icon="run" label={pending ? "Starting paper…" : `Run paper…${taken}`} disabled={pending} run={() => startDialog.set(id)} />}
      </>}
      <MenuSeparator />
      <MenuItem icon="copy" label="Copy version name" run={() => void copyText(id)} />
      <MenuItem label="Copy link" run={() => void copyText(versionHref(window.location.href, line.name, id))} />
    </>}>{children}</Menu>
  );
}

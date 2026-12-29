import { Fragment, useEffect } from "react";
import { offered } from "../../lib/lines";
import { RESEARCH_ELSEWHERE } from "../../lib/plane";
import { usePaperBusy } from "../../state/paperBusy";
import { followReadings, useLineReadings } from "../../state/researchReadings";
import { useResearchLines } from "../../state/researchLines";
import { select, useSelection } from "../../state/selection";
import { showRunsPage } from "../../state/shell";
import { VersionName } from "../../widgets/VersionLine";
import { Dropdown, DropdownItem, DropdownLabel, DropdownSeparator } from "../../ui/Dropdown";

/** On an execution-plane Web (the release host), which draws no research graph, the version Paper and Live start:
 *  each open line's versions as a phone's Run paper offers them, the recommended one first, with a run of it not
 *  sealed yet or a start in flight said beside it. A pick opens Runs, where Run paper and Live's launch take it. */
export function VersionWidget() {
  const { lines, loaded, error } = useResearchLines(), { lines: readings } = useLineReadings(), busy = usePaperBusy(), version = useSelection();
  // The lines' recommendations, which also keep the line index at the head (state/researchReadings.ts).
  useEffect(() => { followReadings(true); return () => followReadings(false); }, []);
  const shown = [...lines].reverse().filter((l) => !l.closed && l.candidates.length);
  return (
    <Dropdown label="Version" trigger={version ? <VersionName version={version} /> : <span className="text-fg-muted">Select a version</span>}>
      {shown.map((l, i) => {
        const recommended = readings[l.name]?.recommended;
        return (
          <Fragment key={l.name}>
            {i > 0 && <DropdownSeparator />}
            <DropdownLabel>{l.name}</DropdownLabel>
            {offered(l, recommended).map((v) => (
              <DropdownItem key={v} icon={v === version ? "check" : undefined} onSelect={() => { select(v); showRunsPage(); }}
                hint={busy.get(v) ?? (v === recommended ? "Recommended" : undefined)}>
                <VersionName version={v} />
              </DropdownItem>
            ))}
          </Fragment>
        );
      })}
      {!loaded && <DropdownLabel>{error ?? "Reading the research lines…"}</DropdownLabel>}
      {loaded && !shown.length && <DropdownLabel>No open research line has a version.</DropdownLabel>}
      <DropdownSeparator />
      <p className="w-0 min-w-full px-2 pb-1.5 text-small text-fg-muted">{RESEARCH_ELSEWHERE}</p>
    </Dropdown>
  );
}

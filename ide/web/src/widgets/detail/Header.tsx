import { useTimeZone } from "../../state/timeZone";
import type { ReactNode } from "react";
import type { Candidate } from "../../model/types";
import { PREDICTION, ROLE } from "../../model/semantics";
import { when } from "../../lib/format";
import { Icon } from "../../icons/Icon";
import { openDiff, openSource } from "../../state/editors";
import { select } from "../../state/selection";
import { textClass } from "../../theme/roles";
import { Skeleton } from "../../ui/Missing";
import { TextButton } from "../../ui/TextButton";
import { Tip } from "../../ui/Tip";

/** The selected version's card: its name, role, prediction verdict, when it was published, its
 *  parent and the ways to its source and to its change from the parent's; its readings follow in the same card. */
export function Header({ c, loading = false, children }: { c: Candidate; loading?: boolean; children?: ReactNode }) {
  const zone = useTimeZone();
  const role = c.status ?? null;
  return (
    <header className="rounded-card border border-card-border bg-island-alt px-3 pt-2">
      <h2 className="truncate font-mono text-h1 font-semibold">{c.id || <Skeleton className="w-40" />}</h2>
      <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-dense text-fg-faint">
        {loading ? <><Skeleton className="w-16" /><Skeleton className="w-20" /><Skeleton className="w-28" /></> : <>
          <Tip content={role ? ROLE[role].hint : undefined}><span className="text-fg-muted">{role ? ROLE[role].label : "-"}</span></Tip>
          <span className={textClass(PREDICTION[c.prediction_class].tone)}>{PREDICTION[c.prediction_class].label}</span>
          <span>{when(c.created_at, zone)}</span>
        </>}
        {c.parent && (
          // pulled out by its padding, and its arrow by the glyph's own inset, so the arrow's ink starts at
          // the line's edge where the link wraps to a line of its own, as the words above it do
          <TextButton className="-mx-1 min-w-0 max-w-full font-mono" title={c.parent} onClick={() => { const p = c.parent!; select(p, { reveal: true }); }}>
            <span className="-ml-0.5 flex"><Icon name="arrow-up" size={12} /></span><span className="truncate">{c.parent}</span>
          </TextButton>
        )}
        {c.id && <TextButton className="-mx-1" title="Its whole source" onClick={() => openSource(c.id)}><Icon name="file.python" size={12} />Source</TextButton>}
        {c.parent && (
          <TextButton className="-mx-1" title={`Its source's change from ${c.parent}`} onClick={() => openDiff(c.id)}>
            <Icon name="diff" size={12} />Diff
          </TextButton>
        )}
      </div>
      <div className="mt-2">{children}</div>
    </header>
  );
}

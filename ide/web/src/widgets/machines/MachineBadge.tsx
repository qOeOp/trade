/** The remote machine a run is on, a capsule beside its name; nothing for this computer. `silent`: it does not answer, so
 *  what the page shows of the run is what it last said. */
export function MachineBadge({ name, silent = false }: { name: string | null | undefined; silent?: boolean }) {
  return name ? <span title={`Runs on the remote machine ${name}${silent ? ", which does not answer: these are its last facts" : ""}`}
    className={`inline-flex max-w-44 shrink-0 items-center rounded-badge border px-1.5 text-small leading-4 ${silent ? "border-misses text-misses-fg" : "border-line-strong text-fg-muted"}`}><span className="truncate">{name}{silent && " · no answer"}</span></span> : null;
}

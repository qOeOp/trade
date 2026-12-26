/** The remote machine a run is on, a capsule beside its name; nothing for this computer. */
export function MachineBadge({ name }: { name: string | null | undefined }) {
  return name ? <span title={`Runs on the remote machine ${name}`}
    className="inline-flex max-w-32 shrink-0 items-center rounded-badge border border-line-strong px-1.5 text-small leading-4 text-fg-muted"><span className="truncate">{name}</span></span> : null;
}

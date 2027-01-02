import type { ReactNode } from "react";
import { Icon } from "../../icons/Icon";
import { spanText, type LaunchColumn } from "../../model/liveLaunch";
import type { LaunchRow, Mark } from "../../model/liveTrading";
import { LiveDurationField } from "./LiveDurationField";
import { Contracts } from "../../ui/Contracts";
import { Spinner } from "../../ui/primitives";
import { MISSING } from "../../lib/format";

/** A row's mark before its label, so the answer reads first: a green check or red cross for a start condition, the
 *  amber for a row that does not block starting, nothing for a value with no condition. Without an answer: a turning
 *  ring while it is being read, a warning sign where what would answer does not, else a dashed ring. */
function RowMark({ mark, asked, required }: Pick<LaunchRow, "mark" | "asked" | "required">) {
  if (mark === "shown") return <span aria-hidden="true" className="size-4" />;
  if (mark === "wait") return asked === "reading" ? <Spinner size={16} still="history" className="text-icon" />
    : asked === "silent" ? <Icon name="warning" size={16} tone="misses" />
    : <Icon name="untested" size={16} className="text-fg-faint" />;
  return mark === "pass" ? <Icon name="passed" size={16} tone="meets" />
    : <Icon name="failed" size={16} tone={required ? "fail" : "misses"} />;
}

const SAID: Record<Mark, string> = { pass: "met", fail: "not met", wait: "waiting", shown: "" };
const ASKED = { reading: "being read", silent: "no answer" };

/** One row: its label and value on a line (an editable value on a blue underline, the rest greyed), then where the value
 *  comes from (nothing for a value typed here) and, when it fails or waits, why and who can change that. */
function Row({ row, closed, edit, action }: { row: LaunchRow; closed: boolean; edit?: (id: string, value: string) => void; action?: ReactNode }) {
  const open = row.editable && !closed && edit;
  const tone = closed ? "text-fg-faint" : row.value === null ? "text-fg-faint" : "text-fg-muted";
  const invalid = row.mark === "fail", listed = row.contracts ? (row.value ?? "").split(/[\s,]+/).filter(Boolean) : [];
  const shown = row.span && row.value !== null ? spanText(row.value) ?? row.value : row.value;
  const said = row.mark === "wait" && row.asked ? ASKED[row.asked] : SAID[row.mark];
  return <li className="flex gap-2 border-b border-line py-2 last:border-b-0">
    <span className="flex h-(--form-h) shrink-0 items-center" title={said}>
      <RowMark mark={row.mark} asked={row.asked} required={row.required} />
      {row.mark !== "shown" && <span className="sr-only">{`${row.label}: ${said}${row.required ? "" : ", shown only"}`}</span>}
    </span>
    <div className="min-w-0 flex-1 space-y-0.5">
      <div className="flex min-h-(--form-h) flex-wrap items-center justify-end gap-x-3">
        <span className={`mr-auto flex min-h-(--form-h) items-center gap-1.5 ${closed ? "text-fg-faint" : "text-fg"}`}>{row.label}
          {/* its last answer stays while it is read again */}
          {row.asked === "reading" && row.mark !== "wait" && row.value !== null && <span title="Being read again" className="flex"><Spinner className="text-icon" /></span>}</span>
        {open && row.span ? <LiveDurationField label={row.label} value={row.value ?? ""} invalid={invalid} onValue={(value) => edit(row.id, value)} />
          : row.contracts && (open || row.value) ? <Contracts symbols={listed} from={row.contracts.from} invalid={invalid} edit={open ? {
            offered: row.contracts.offered, onChange: (symbols) => edit(row.id, symbols.join(", ")),
            lists: row.contracts.offered.length ? [{ label: row.contracts.list, active: row.value === row.contracts.offered.join(", "), onPick: () => edit(row.id, row.contracts!.offered.join(", ")) }] : [],
          } : undefined} />
          : open ? <label className="flex items-baseline whitespace-pre">
            <span className="sr-only">{row.label}</span>
            {/* No box: the value sits in the row like the greyed ones, on a blue underline that thickens while editing,
                as wide as its digits (two at least, as the duration's fields). */}
            <input value={row.value ?? ""} inputMode="decimal" spellCheck={false}
              aria-invalid={invalid} onChange={(event) => edit(row.id, event.target.value)} style={{ width: `${Math.max(2, (row.value ?? "").length)}ch` }}
              className={`max-w-full border-0 border-b border-link bg-transparent px-0 pb-px text-right text-fg outline-none hover:bg-hover focus:border-b-2 focus:pb-0 aria-invalid:border-fail tabular-nums`} />
            {row.unit && <span className="text-fg-faint"> {row.unit}</span>}
          </label>
          : <span className={`min-w-0 text-right tabular-nums wrap-anywhere ${tone} ${row.mono ? "font-mono" : ""}`}>
            {shown ?? MISSING}{row.value !== null && row.unit && <span className="text-fg-faint"> {row.unit}</span>}
          </span>}
      </div>
      {(row.source || row.reason) && <p className="text-small text-fg-faint">{row.source}
        {row.reason && <>{row.source && " · "}<span className={invalid && row.required && !closed ? "text-fail-fg" : "text-fg-muted"}>{row.reason}</span></>}</p>}
      {action && !closed && <div className="flex flex-wrap gap-2">{action}</div>}
    </div>
  </li>;
}

/** A column of the launch page: its number and title, how many of its start conditions are met, and its rows, whose
 *  header stays in sight while the page scrolls them; `actions` puts a row's own action under its reason (keyed by the row's id). */
export function LiveLaunchColumn({ column, index, closed, edit, actions }: {
  column: LaunchColumn; index: number; closed: boolean; edit?: (id: string, value: string) => void;
  actions?: Readonly<Record<string, ReactNode>>;
}) {
  const conditions = column.rows.filter((row) => row.required && row.mark !== "shown");
  const met = conditions.filter((row) => row.mark === "pass").length;
  return <section aria-label={column.title} className="min-w-0 border-line [&+&]:border-t @3xl:[&+&]:border-t-0 @3xl:[&+&]:border-l">
    <header className="sticky top-0 z-1 flex h-(--header-h) items-center gap-2 bg-island px-3 text-ui">
      <span className={`grid size-5 shrink-0 place-items-center rounded-full border text-small ${closed ? "border-line text-fg-faint" : "border-line-strong text-fg-muted"}`}>{index + 1}</span>
      <h3 className={`min-w-0 truncate font-semibold ${closed ? "text-fg-muted" : "text-fg"}`}>{column.title}</h3>
      {conditions.length > 0 && <span className="ml-auto shrink-0 text-small text-fg-faint tabular-nums">{met} of {conditions.length} met</span>}
    </header>
    <ul className="px-3">
      {column.rows.map((row) => <Row key={row.id} row={row} closed={closed} edit={edit} action={actions?.[row.id]} />)}
    </ul>
  </section>;
}

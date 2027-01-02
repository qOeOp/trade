import { useMemo } from "react";
import type { LineageWidget, TableRow, TableWidget } from "../model/types";
import { gateWords, ROLE, type Gate } from "../model/semantics";
import { pct, ratio } from "../lib/format";
import { useWidget } from "../model/view";
import { useGates } from "../state/testing";
import { RoleMark } from "../icons/marks";
import { PredictionMark } from "./PredictionMark";
import { requestFocus } from "../state/linking";
import { select, useSelection } from "../state/selection";
import { columns, DataTable, short, type Column } from "../ui/DataTable";
import { Missing } from "../ui/Missing";
import { TextButton } from "../ui/TextButton";
import { fold, unfold, useFoldable, useFolded } from "./useFolded";
import { VersionMenu } from "./runs/VersionMenu";

const col = columns<TableRow>();
type Measure = "annual_return" | "max_drawdown" | "sharpe" | "plan_win_rate";
// Short enough that the eleven columns fit beside Details in a 1440 px window.
const HEADER = { annual_return: short("Annual", "Annual return"), max_drawdown: "Drawdown", sharpe: "Sharpe", plan_win_rate: short("Win rate", "Plan win rate") };

function reading(key: Measure, format: (x: number) => string): Column<TableRow> {
  return col.accessor(key, {
    header: HEADER[key], meta: { numeric: true }, sortUndefined: "last",
    cell: (c) => { const x = c.getValue(); return x == null ? <Missing /> : format(x); },
  }) as Column<TableRow>;
}
const GATE_WORD = (g: Gate) => (g === true ? "Passes" : g === false ? "Fails" : g === null ? "Undecided" : "");

// Every version the lineage shows in one sortable table, like an experiment tracker's runs table: the version
// leads, the readings judge nothing, and the development gate of its research runs shows once the line's testing reading
// is read; clicking a row selects the version and brings it into view.
// The table follows the lineage's fold, so the unrecommended versions the canvas folds are left out here too.
export function VersionTable({ widget }: { widget: TableWidget }) {
  const selected = useSelection(), folded = useFolded();
  const rows = useMemo(() => widget.rows.filter((r) => !folded.has(r.id)), [widget.rows, folded]);
  const gates = useGates(), trials = useWidget<LineageWidget>("lineage")?.nodes;
  const gate = useMemo(() => new Map((trials ?? []).map((n) => [n.id, gates(n.trials)])), [trials, gates]);
  // A cell's function is its component: a new one each render would rebuild every cell.
  const cols = useMemo((): Column<TableRow>[] => [
    col.accessor("id", {
      header: "Version", sortFn: "alphanumeric",
      cell: (c) => <span className="inline-flex items-center gap-1.5"><RoleMark role={c.row.original.role} size={12} />{c.getValue()}</span>,
    }) as Column<TableRow>,
    col.accessor("first_trial", { header: short("Trial", "First trial"), meta: { numeric: true }, sortUndefined: "last", cell: (c) => c.getValue() ?? <Missing /> }) as Column<TableRow>,
    col.accessor("runs", { header: "Runs", meta: { numeric: true } }) as Column<TableRow>,
    reading("annual_return", pct),
    reading("max_drawdown", pct),
    reading("sharpe", ratio),
    reading("plan_win_rate", pct),
    col.accessor((r) => GATE_WORD(gate.get(r.id)), {
      id: "gate", header: "Dev gate",
      cell: (c) => { const g = gate.get(c.row.original.id);
        return g === undefined ? <Missing /> : <span title={gateWords(g) ?? undefined} className={g === true ? "text-meets-fg" : g === false ? "text-misses-fg" : "text-fg-muted"}>{c.getValue()}</span>; },
    }) as Column<TableRow>,
    col.accessor("prediction", {
      header: "Prediction", cell: (c) => c.row.original.prediction === "none" ? <Missing /> : <PredictionMark prediction={c.row.original.prediction} failed={c.row.original.failed_predictions} size={16} />,
    }) as Column<TableRow>,
    col.accessor((r) => (r.role ? ROLE[r.role].label : ""), { id: "role", header: "Role", cell: (c) => c.getValue() || <Missing /> }) as Column<TableRow>,
    col.accessor("parent", { header: "Parent", cell: (c) => c.getValue() ?? <Missing /> }) as Column<TableRow>,
  ], [gate]);
  return (
    <DataTable data={rows} columns={cols} rowId={(r) => r.id} version={(r) => r.id} selected={selected}
               initialSort={[{ id: "first_trial", desc: true }]} onRow={(r) => { select(r.id); requestFocus(r.id); }}
               wrapRow={(r, tr) => <VersionMenu id={r.id}>{tr}</VersionMenu>} />
  );
}

/** The table's header: how many versions the lineage's fold leaves out, and the canvas's own fold controls. */
export function VersionTableTools() {
  const hidden = useFolded().size, foldable = useFoldable();
  if (!foldable) return null;
  return (
    <span className="flex items-center gap-1.5 whitespace-nowrap text-small text-fg-faint">
      {hidden > 0 ? <>{hidden} hidden<TextButton size="text" onClick={unfold} title="Show every version, here and in the lineage">Expand all</TextButton></>
        : <TextButton size="text" onClick={fold} title="Fold the unrecommended versions, here and in the lineage">Fold unrecommended</TextButton>}
    </span>
  );
}

// The named renderers of view-model widgets: a title and a component each. Where each appears (toolbar,
// editor, a tool window) is the shell's business (shell/toolWindows.ts). The view model is unchanged.
import type { ComponentType } from "react";
import type { Widget } from "../model/types";
import { Detail } from "./detail/Detail";
import { Lineage } from "./lineage/Lineage";
import { Notes } from "./Notes";
import { Progress } from "./Progress";
import { Recommendation } from "./Recommendation";
import { Scatter } from "./Scatter";
import { SourceTree } from "./source/SourceTree";
import { VersionTable } from "./VersionTable";
import { VersionTree } from "./VersionTree";

export type Renderer = { title: string; Component: ComponentType<{ widget: Widget }> };
const r = <W extends Widget>(title: string, Component: ComponentType<{ widget: W }>): Renderer =>
  ({ title, Component: Component as ComponentType<{ widget: Widget }> });

export const RENDERERS = {
  summary: r("Recommended", Recommendation),
  lineage: r("Lineage", Lineage),
  tree: r("Versions", VersionTree),
  sources: r("Sources", SourceTree),
  detail: r("Details", Detail),
  progress: r("Progress", Progress),
  scatter: r("Annual return vs drawdown", Scatter),
  table: r("Version table", VersionTable),
  notes: r("Data gaps", Notes),
} as const;

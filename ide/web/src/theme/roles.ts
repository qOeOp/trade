// Colour roles by name. Values live in tokens.css (light and dark); TypeScript only names them, and
// v()/wash() are the only way a colour reaches TSX or SVG.
const SURFACE = ["frame", "island", "island-alt", "popup", "tooltip", "card-border", "hover", "pressed", "row-hover",
  "selection", "selection-inactive", "line", "line-strong", "guide", "scrim", "focus"] as const;
const TEXT = ["fg", "fg-muted", "fg-faint", "fg-ghost", "icon", "recommended-fg", "meets-fg", "misses-fg", "fail-fg"] as const;
const DATA = ["recommended", "meets", "misses", "fail", "masked"] as const;
const CHART = ["edge", "bar", "grid", "axis", "scope", "crosshair", "selected-mark",
  "candle-up", "candle-down", "pnl-up", "pnl-down", "equity", "event", "line-shadow",
  "heat-0", "heat-up-1", "heat-up-2", "heat-up-3", "heat-down-1", "heat-down-2", "heat-down-3",
  "heat-ink", "heat-ink-0", "heat-ink-1", "heat-badge", "heat-badge-0", "heat-badge-1", "heat-badge-edge", "heat-badge-edge-0", "heat-badge-edge-1", "heat-edge"] as const;
const BRAND = ["brand-deepseek", "brand-openai", "brand-anthropic"] as const;

type SurfaceRole = (typeof SURFACE)[number];
export type TextRole = (typeof TEXT)[number];
export type DataRole = (typeof DATA)[number];
type ChartRole = (typeof CHART)[number];
export type BrandRole = (typeof BRAND)[number];
export type ColorRole = SurfaceRole | TextRole | DataRole | ChartRole | BrandRole;

/** The CSS value of a colour role. */
export const v = (role: ColorRole) => `var(--${role})` as const;

/** A colour at `pct` percent mixed into the island: opaque, so a label's halo can match it. */
export const tint = (role: ColorRole, pct: number) => `color-mix(in oklab, var(--${role}) ${pct}%, var(--island))` as const;

/** A data colour at `pct` percent over whatever is beneath it. */
export const wash = (role: DataRole, pct: number) => `color-mix(in srgb, var(--${role}) ${pct}%, transparent)` as const;

/** The Tailwind text-colour class of a text or data role (literal, so Tailwind finds every class). */
const TEXT_CLASS: Record<TextRole | DataRole, string> = {
  fg: "text-fg", "fg-muted": "text-fg-muted", "fg-faint": "text-fg-faint", "fg-ghost": "text-fg-ghost", icon: "text-icon",
  "recommended-fg": "text-recommended-fg", "meets-fg": "text-meets-fg", "misses-fg": "text-misses-fg", "fail-fg": "text-fail-fg",
  recommended: "text-recommended-fg", meets: "text-meets-fg", misses: "text-misses-fg", fail: "text-fail-fg", masked: "text-masked",
};
export const textClass = (role: TextRole | DataRole) => TEXT_CLASS[role];
/** The Tailwind background class of a data role, for its status dot. */
const DOT_CLASS: Record<DataRole, string> = { recommended: "bg-recommended", meets: "bg-meets", misses: "bg-misses", fail: "bg-fail", masked: "bg-masked" };
export const dotClass = (role: DataRole) => DOT_CLASS[role];
/** The class of a signed amount's text: profit, loss, or the secondary colour at zero or unknown. Given the
 *  `digits` its text is rounded to (none below zero, as `signed`), an amount that reads as zero there takes the zero's colour (#3945). */
export const pnlClass = (n: number | null | undefined, digits?: number) => {
  const r = n == null || digits === undefined || digits < 0 ? n : +n.toFixed(digits);
  return r == null || r === 0 ? "text-fg-muted" : r > 0 ? "text-pnl-up" : "text-pnl-down";
};

let probe: { element: HTMLSpanElement; context: CanvasRenderingContext2D } | null = null;
const hex = (n: number) => Math.round(n).toString(16).padStart(2, "0");

/** A colour role (or a data role at `alpha`) as #rrggbbaa, for canvas libraries that cannot read CSS
 *  variables or light-dark(): resolved against the theme shown now, so read it again when it changes. */
export const canvasColor = (role: ColorRole, alpha = 1) => resolve(v(role), alpha);
/** tint() as #rrggbbaa, for a canvas label that sits on a level's own colour. */
export const canvasTint = (role: ColorRole, pct: number) => resolve(tint(role, pct));

// Resolved values by theme shown, colour and alpha: resolving reads the page's style and a pixel back.
const resolved = new Map<string, string>();
let dark: MediaQueryList | null = null;

function resolve(css: string, alpha = 1): string {
  dark ??= matchMedia("(prefers-color-scheme: dark)");
  const key = `${document.documentElement.getAttribute("data-theme") ?? (dark.matches ? "dark" : "light")} ${alpha} ${css}`;
  let found = resolved.get(key);
  if (found === undefined) resolved.set(key, (found = read(css, alpha)));
  return found;
}

function read(css: string, alpha: number): string {
  if (!probe) {
    const element = document.createElement("span");
    element.style.display = "none";
    document.body.appendChild(element);
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    probe = { element, context: canvas.getContext("2d", { willReadFrequently: true })! };
  }
  probe.element.style.color = css;
  const { context } = probe;
  context.clearRect(0, 0, 1, 1);
  context.fillStyle = getComputedStyle(probe.element).color;
  context.fillRect(0, 0, 1, 1);
  const [r = 0, g = 0, b = 0, a = 255] = context.getImageData(0, 0, 1, 1).data;
  return `#${hex(r)}${hex(g)}${hex(b)}${hex(a * alpha)}`;
}

import { useEffect, useRef, type ButtonHTMLAttributes, type InputHTMLAttributes, type KeyboardEvent, type ReactNode } from "react";
import { Icon } from "../icons/Icon";
import { Kbd } from "./primitives";

// The app's form controls (Live, paper dialogs, the phone): a labelled text field and a button.
// Fields and buttons share one height, 28px, IntelliJ's control height.
/** A control's label above it: its own line, 6px clear of the control (the label's bottom margin
 *  collapses with the control's 4px top margin), while a hint under the control stays 4px close. */
export const FieldLabel = ({ children }: { children: ReactNode }) => <span className="mb-1.5 block text-dense text-fg-muted">{children}</span>;

type FieldProps ={ label: string; hint?: ReactNode; value: string; onValue: (value: string) => void; suggest?: string }
  & Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">;

/**
 * A labelled text field. A `suggest`ion shows as the placeholder; Tab, while the field is empty or
 * holds the suggestion's start, types the rest in (0.4 s at most, at once under reduced motion)
 * instead of moving on, and Tab again moves on.
 */
export function TextField({ label, hint, value, onValue, suggest, placeholder, ...input }: FieldProps) {
  const typing = useRef<number | null>(null);
  const stop = () => { if (typing.current != null) clearInterval(typing.current); typing.current = null; };
  useEffect(() => stop, []);
  const fillable = suggest != null && value !== suggest && suggest.startsWith(value);
  const fill = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== "Tab" || e.shiftKey || !fillable) return;
    e.preventDefault(); stop();
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { onValue(suggest); return; }
    const step = Math.max(1, Math.ceil((suggest.length - value.length) / 14));
    let at = value.length;
    typing.current = window.setInterval(() => {
      at = Math.min(suggest.length, at + step);
      onValue(suggest.slice(0, at));
      if (at === suggest.length) stop();
    }, 28);
  };
  return (
    <label className="block space-y-1">
      <FieldLabel>{label}</FieldLabel>
      {/* The box turns blue while the input has focus. */}
      <span className="relative flex h-(--form-h) items-center rounded-control border border-line-strong bg-island focus-within:border-focus has-[[aria-invalid=true]]:border-fail">
        <input {...input} value={value} placeholder={placeholder ?? suggest} onKeyDown={fill} onChange={(e) => { stop(); onValue(e.target.value); }}
          className={`peer h-full min-w-0 flex-1 bg-transparent px-2 outline-none placeholder:text-fg-ghost ${fillable ? "pr-(--field-key)" : ""}`} />
        {fillable && <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 right-1.5 hidden items-center peer-focus:flex"><Kbd>Tab</Kbd></span>}
      </span>
      {hint != null && <span className="block text-small text-fg-faint">{hint}</span>}
    </label>
  );
}

/** A form-height button (--form-h): `primary` (the one that commits) is filled blue, pale while it cannot be pressed;
 *  the others are outlined. */
export function FormButton({ children, icon, primary = false, className = "", ...rest }: { children: ReactNode; icon?: Parameters<typeof Icon>[0]["name"]; primary?: boolean } & ButtonHTMLAttributes<HTMLButtonElement>) {
  const look = primary
    ? "border-transparent bg-primary text-primary-fg hover:bg-primary-hover active:bg-primary-pressed disabled:bg-primary-disabled disabled:text-primary-disabled-fg"
    : "border-line-strong hover:bg-hover active:bg-pressed disabled:text-fg-ghost disabled:hover:bg-transparent disabled:active:bg-transparent";
  return (
    <button type="button" {...rest}
      className={`inline-flex h-(--form-h) min-w-18 shrink-0 items-center justify-center gap-1.5 rounded-control border px-3 transition-colors disabled:cursor-default ${look} ${className}`}>
      {icon && <Icon name={icon} />}{children}
    </button>
  );
}

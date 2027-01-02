import type { ButtonHTMLAttributes, ReactNode } from "react";

const HEIGHT = { text: "", inline: "h-5", form: "h-(--form-h)" } as const;

/** A borderless text action (a link to another version, "Locate in graph") in the link blue, so it reads
 *  apart from the text around it, with the hover fill of icon buttons; `active` makes it a toggle shown
 *  pressed while on, as IconButton's; `quiet` keeps it in the text colour until hovered (a heading that is also a link). Its `size` is the line's
 *  (`text`), a readout's 20px (`inline`) or a form control's (`form`). It is the action of a header, readout or information row, where a
 *  bordered FormButton (a form's or a dialog footer's) would be too heavy. */
export function TextButton({ children, active, quiet = false, size = "text", className = "", ...rest }: { children: ReactNode; active?: boolean; quiet?: boolean; size?: keyof typeof HEIGHT } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" aria-pressed={active}
            className={`inline-flex ${HEIGHT[size]} items-center gap-1 rounded-control px-1 ${quiet ? "text-fg hover:text-link hover:underline" : "text-link"} transition-colors hover:bg-hover active:bg-pressed disabled:cursor-default disabled:text-fg-ghost disabled:hover:bg-transparent aria-disabled:cursor-default aria-disabled:text-fg-ghost aria-disabled:hover:bg-transparent aria-disabled:active:bg-transparent ${active ? "bg-pressed" : ""} ${className}`} {...rest}>
      {children}
    </button>
  );
}

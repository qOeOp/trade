// The remote host's start passphrase, asked for each first start and each notification change of an execution-only
// Live control (docs/plans/remote-execution-ssh-20261220.zh.md §6): typed into a masked field the browser neither
// fills nor saves, handed to the one request, and never kept by this page.

const make = <K extends keyof HTMLElementTagNameMap>(tag: K, className: string, text = "") => Object.assign(document.createElement(tag), { className, textContent: text });
const BUTTON = "h-(--form-h) min-w-18 rounded-control border px-3";

/** The passphrase the user typed, or null when they cancelled. `host`: which machine takes it, a name and value a line, to
 *  be compared before typing. */
export function askPassphrase(purpose: string, host: readonly (readonly [string, string])[]): Promise<string | null> {
  return new Promise((resolve) => {
    // It can open over a dialog of the page's own, which turns pointer events off for the body.
    const dialog = make("dialog", "pointer-events-auto m-auto w-[520px] max-w-[calc(100vw-24px)] rounded-popup border border-popup-border bg-popup p-4 text-dense text-fg shadow-popup backdrop:bg-scrim");
    dialog.setAttribute("aria-label", purpose);
    const form = make("form", "space-y-4");
    form.method = "dialog";
    const facts = make("dl", "space-y-1");
    for (const [name, value] of host) {
      const row = make("div", "flex gap-3");
      row.append(make("dt", "w-24 shrink-0 text-fg-muted", name), make("dd", "min-w-0 wrap-anywhere", value));
      facts.append(row);
    }
    const label = make("label", "flex flex-col gap-1.5 text-fg-muted", "The passphrase set on that machine");
    const input = make("input", "h-(--form-h) w-full rounded-control border border-line-strong bg-island px-2 text-fg outline-none focus:border-focus");
    Object.assign(input, { type: "password", autocomplete: "off", spellcheck: false, required: true, name: "trade-exec-passphrase" });
    label.append(input);
    const buttons = make("div", "flex justify-end gap-2");
    const send = make("button", `${BUTTON} border-transparent bg-primary text-primary-fg hover:bg-primary-hover active:bg-primary-pressed`, "Send");
    const cancel = make("button", `${BUTTON} border-line-strong hover:bg-hover active:bg-pressed`, "Cancel");
    cancel.type = "button";
    buttons.append(cancel, send);
    form.append(make("h2", "text-ui font-semibold", purpose), facts, label, buttons);
    dialog.append(form);
    let answer: string | null = null;
    form.addEventListener("submit", () => { answer = input.value; });
    cancel.addEventListener("click", () => dialog.close());
    // A page dialog under it would take a press, a focus or Escape here for one outside itself, and close.
    for (const name of ["pointerdown", "focusin"]) dialog.addEventListener(name, (event) => event.stopPropagation());
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { event.stopPropagation(); event.preventDefault(); dialog.close(); } };
    window.addEventListener("keydown", escape, true);
    dialog.addEventListener("close", () => { window.removeEventListener("keydown", escape, true); input.value = ""; dialog.remove(); resolve(answer || null); });
    document.body.append(dialog);
    dialog.showModal();
  });
}

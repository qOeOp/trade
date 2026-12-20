// The remote host's start passphrase, asked for each first start and each notification change of an execution-only
// Live control (docs/plans/remote-execution-ssh-20261220.zh.md §6): typed into a masked field the browser neither
// fills nor saves, handed to the one request, and never kept by this page.

/** The passphrase the user typed, or null when they cancelled. */
export function askPassphrase(purpose: string): Promise<string | null> {
  return new Promise((resolve) => {
    const dialog = document.createElement("dialog");
    dialog.setAttribute("aria-label", "Remote host passphrase");
    dialog.className = "border border-line bg-bg p-3 text-dense text-fg";
    const form = document.createElement("form");
    form.method = "dialog";
    const label = document.createElement("label");
    label.className = "flex flex-col gap-1";
    label.textContent = `${purpose} Type the passphrase set on the remote host.`;
    const input = document.createElement("input");
    Object.assign(input, { type: "password", autocomplete: "off", spellcheck: false, required: true, name: "trade-exec-passphrase" });
    input.className = "border border-line bg-bg px-1";
    label.append(input);
    const buttons = document.createElement("div");
    buttons.className = "mt-2 flex gap-2";
    const send = Object.assign(document.createElement("button"), { type: "submit", textContent: "Send" });
    const cancel = Object.assign(document.createElement("button"), { type: "button", textContent: "Cancel" });
    buttons.append(send, cancel);
    form.append(label, buttons);
    dialog.append(form);
    let answer: string | null = null;
    form.addEventListener("submit", () => { answer = input.value; });
    cancel.addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => { input.value = ""; dialog.remove(); resolve(answer || null); });
    document.body.append(dialog);
    dialog.showModal();
  });
}

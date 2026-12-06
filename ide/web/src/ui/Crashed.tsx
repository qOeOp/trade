import { Component, type ErrorInfo, type ReactNode } from "react";
import { TextButton } from "./TextButton";

type Props = { reset: unknown; name?: string; children: ReactNode };
type State = { error: Error | null; stack: string; reset: unknown };

/** A reset that names a region's identity in parts (a view, a run, a symbol) is the same while each part is. */
const same = (a: unknown, b: unknown): boolean =>
  Array.isArray(a) && Array.isArray(b) ? a.length === b.length && a.every((x, i) => Object.is(x, b[i])) : Object.is(a, b);

/** A render that throws below shows what threw instead of React unmounting everything and leaving the bare
 *  background. Without a `name` it is the page's last resort: where it threw, and a way to load the page again.
 *  With one it is a region's (a tool window, an editor page, the Live canvas): the region's name, the error and
 *  a Retry, while the rest of the window keeps working. A new `reset` (the next view the ledger sends, or
 *  the region showing another run, version or symbol) draws it again, since the data that threw may be gone. */
export class Crashed extends Component<Props, State> {
  state: State = { error: null, stack: "", reset: this.props.reset };

  static getDerivedStateFromError(error: unknown): Partial<State> {
    return { error: error instanceof Error ? error : new Error(String(error)) };
  }

  static getDerivedStateFromProps(props: Props, state: State): Partial<State> | null {
    return same(props.reset, state.reset) ? null : { error: null, stack: "", reset: props.reset };
  }

  componentDidCatch(_error: unknown, info: ErrorInfo): void {
    this.setState({ stack: info.componentStack ?? "" });
  }

  render(): ReactNode {
    const { error, stack } = this.state, { name } = this.props;
    if (!error) return this.props.children;
    if (name) return (
      <div role="alert" className="grid h-full place-items-center p-6">
        <div className="grid max-w-md gap-2 text-center text-dense">
          <p className="font-semibold text-fg">{name} stopped drawing</p>
          <p className="break-words text-fg-muted">{error.name}: {error.message}</p>
          <p><TextButton onClick={() => this.setState({ error: null, stack: "" })}>Retry</TextButton></p>
        </div>
      </div>
    );
    return (
      <div role="alert" className="grid h-full place-items-center overflow-y-auto p-6">
        <div className="grid max-w-3xl gap-3 text-value">
          <p className="text-fg">The page stopped drawing: {error.name}: {error.message}</p>
          <p className="text-fg-muted">It draws again when the ledger sends a new view. <TextButton onClick={() => window.location.reload()}>Reload the page</TextButton></p>
          <pre className="max-h-80 overflow-auto whitespace-pre-wrap font-mono text-small text-fg-faint">{`${error.stack ?? ""}\n${stack}`.trim()}</pre>
        </div>
      </div>
    );
  }
}

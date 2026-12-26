// Live as the page holds it: the control of its own server, or of each registered remote machine, apart (state/livePlace.ts),
// and their runs together (state/liveTrading.ts).
import type { Place } from "../lib/place";
import { LIVE_UNAVAILABLE, type LiveTradingActions, type LiveTradingView } from "./liveTrading";

/** `read` is false, and the view's reason `LIVE_READING`, until the first read of Live has answered or failed, so that
 *  state is not taken for a failed read. */
export type LivePlace = { machine: Place; view: LiveTradingView; actions: LiveTradingActions; read: boolean };
/** `places`: each control on its own; one, this server's, where Live is not remote. */
export type LiveState = Omit<LivePlace, "machine"> & { places: readonly LivePlace[] };

/** The state of `machine`'s Live alone; with none chosen among several, why the page needs one. */
export function liveAt(state: LiveState, machine: Place): LivePlace {
  const found = state.places.find((place) => place.machine === machine);
  if (found) return found;
  const reason = !state.read ? "LIVE_READING" : state.places.length ? "EXEC_MACHINE_CHOICE" : state.view.reason;
  return { machine: null, read: state.read, actions: {}, view: { ...LIVE_UNAVAILABLE, reason, notice: null } };
}

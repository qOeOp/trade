// Live as the page holds it: the control of its own server, or of each registered remote machine, apart (state/livePlace.ts),
// and their runs together (state/liveTrading.ts).
import type { Place } from "../lib/place";
import { LIVE_UNAVAILABLE, type LiveTradingActions, type LiveTradingView } from "./liveTrading";

/** `read` is false, and the view's reason `LIVE_READING`, until the first read of Live has answered or failed, so that
 *  state is not taken for a failed read. */
export type LivePlace = { machine: Place; view: LiveTradingView; actions: LiveTradingActions; read: boolean };
/** `places`: each control on its own; one, this server's, where Live is not remote. */
export type LiveState = Omit<LivePlace, "machine"> & { places: readonly LivePlace[] };

const absent = (place: LivePlace) => place.view.reason === "EXEC_LIVE_ABSENT", again = (place: LivePlace) => place.view.reason === "EXEC_MACHINE_READING";
/** Whether every place has said what Live runs it has: only then is "no Live run" known. */
export const allListed = ({ places, read }: LiveState) => read && places.every((place) => place.read && (place.view.availability === "ready" || absent(place) || place.view.reason === "LIVE_NOT_CONFIGURED"));
/** Whether a place was asked and does not say what its Live does. */
export const silent = (place: LivePlace) => place.read && place.view.availability !== "ready" && !absent(place) && !again(place);
/** What the other places (`fleet`) say of the real account beside `machine`: their runs, the machines that do not answer (`unread`) and
 *  those not read yet, or not since the page's
 *  server started again (`awaited`). One that runs no Live trades nothing. */
export function besides(places: readonly LivePlace[], machine: Place) {
  const others = places.filter((place) => place.machine !== machine), named = (some: (place: LivePlace) => boolean) => others.flatMap((place) => place.machine && some(place) ? [place.machine] : []);
  return { fleet: named(() => true), elsewhere: others.flatMap((place) => absent(place) ? [] : place.view.runs), awaited: named((place) => !place.read || again(place)),
    unread: named(silent) };
}

/** The state of `machine`'s Live alone; with none chosen among several, why the page needs one. */
export function liveAt(state: LiveState, machine: Place): LivePlace {
  const found = state.places.find((place) => place.machine === machine);
  if (found) return found;
  const reason = !state.read ? "LIVE_READING" : state.places.length ? "EXEC_MACHINE_CHOICE" : state.view.reason;
  return { machine: null, read: state.read, actions: {}, view: { ...LIVE_UNAVAILABLE, reason, notice: null } };
}

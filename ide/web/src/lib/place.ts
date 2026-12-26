// Which computer a run is on: this one (null) or a registered remote machine, by its name (paper/machines.py). Each
// computer numbers its own runs, so the page knows a run by its machine and its ID together.

export type Place = string | null;
export const HERE = "This computer";
export const placeName = (place: Place | undefined) => place ?? HERE;

/** A Live run's ID as the page says it, with its machine. */
export const placedText = (key: string) => { const { machine, id } = placeOf(key); return machine ? `${id} on ${machine}` : id; };

/** A run's identity on the page: `7` on this computer, `box/7` on the machine `box` (a machine's name has no slash). */
export const placed = (machine: Place | undefined, id: string | number) => machine ? `${machine}/${id}` : String(id);
/** The machine and the ID of an identity `placed` made. */
export function placeOf(key: string): { machine: Place; id: string } {
  const at = key.indexOf("/");
  return at < 0 ? { machine: null, id: key } : { machine: key.slice(0, at), id: key.slice(at + 1) };
}

// What the page reads from its own server and keeps for the session, by key. A key is read once at each `version` (the
// commit or row its answer depends on; none when the key names it): while another version is read the last answer
// stays, and an answer for a version since left is dropped. A read that was refused or failed is shown, and asked again
// each time a part of the page that reads it is shown again, so it is no lasting answer.
import { useEffect } from "react";
import type { Unread } from "../lib/transport";
import { atom, useAtom } from "./atom";

type Got<T> = { kind: "ready"; body: T } | Unread;
/** Being read; read; or, as lib/transport.ts has it, refused by the product or not to be had, with why. */
export type Read<T> = { kind: "reading" } | Got<T>;
/** A key's answer, the version it was last asked at, and whether that one is still being read (`newer`) while an
 *  earlier version's answer stays. */
type Held<T> = { version: string | null; read: Read<T>; newer: boolean };
const NONE = { version: null, read: { kind: "reading" }, newer: false } as const;

/** A store of its own for one kind of read; `get` answers one of its addresses. */
export function reads<T>(get: (url: string, key: string) => Promise<Got<T>>) {
  const all = atom<ReadonlyMap<string, Held<T>>>(new Map());
  const put = (key: string, held: Held<T>) => all.set(new Map(all.get()).set(key, held));

  async function ask(key: string, url: string, version: string): Promise<void> {
    const had = all.get().get(key), kept = had?.read.kind === "ready";
    if (had?.version === version && (kept || had.read.kind === "reading")) return;
    put(key, { version, read: kept ? had.read : NONE.read, newer: kept });
    const read = await get(url, key);
    if (all.get().get(key)?.version === version) put(key, { version, read, newer: false });
  }

  /** What is held of `key`, read by no call here. */
  const useHeld = (key: string | null): Held<T> => useAtom(all).get(key ?? "") ?? NONE;
  /** What is held of `key`, read at `url` when the calling component mounts and when any of the three changes; without a
   *  key or an address nothing is read. */
  function useRead(key: string | null, url: string | null, version = ""): Held<T> {
    const held = useHeld(key);
    useEffect(() => { if (key && url) void ask(key, url, version); }, [key, url, version]);
    return held;
  }
  return { useRead, useHeld };
}

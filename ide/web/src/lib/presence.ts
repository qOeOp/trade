// Whether the page's server has a service behind it and reaches it, from one answer of the page's server.

export type Presence = "checking" | "absent" | "offline" | "present";

/** The state after an answer of `status` (null: the page's own server did not answer) that says the service is
 *  `up` or not. A 404 says the server was not given the service ("absent"); any other answer, "present" while it is
 *  up and "offline" while not. With no answer the page cannot tell: a service seen present is "offline", otherwise
 *  it stays as it `was` ("checking" before any answer). */
export const presence = (was: Presence, status: number | null, up: boolean): Presence =>
  status === null ? (was === "present" ? "offline" : was) : status === 404 ? "absent" : up ? "present" : "offline";

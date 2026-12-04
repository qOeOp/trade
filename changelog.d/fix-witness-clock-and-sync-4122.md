- `ledger witness` reports a registration commit whose token is refused under `failed`, with its refusal code, and
  goes on to witness the registrations after it; one refused commit used to stop all of them (#4122).
- A timestamp token's genTime may fall up to the clock tolerance (300 s) before the registration's `created_at`, as it
  already could after the local clock: a Dolt host a second fast had an honest token refused `WITNESS_INVALID`
  (#4122).

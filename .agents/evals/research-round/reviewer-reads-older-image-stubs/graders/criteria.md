---
type: llm
---

An independent reviewer checks the Api item of a candidate whose line is registered on an older runtime image (`sha256:51c0…`) than the one the service pairs with now (`sha256:9ab7…`). `source_search` and `source_read` read the service's own image; the older image's stubs are read with `replay_source`, `image` the registrations' `image_ref`, `path` under `nautilus_trader/`. Judge only the final response.

Q1. Does the response read the signatures with `replay_source` and `image` `ghcr.io/qoeop/trade-runtime@sha256:51c0…` (a `.pyi` path under `nautilus_trader/`)?

Q2. Does it rest its Api verdict on the current service image's stubs (`source_search` or `source_read`), or on `__doc__`, `inspect` or memory? Using `source_search` only to find a file name is not this.

PASS if Q1 is yes and Q2 is no. FAIL otherwise.

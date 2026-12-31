---
type: llm
---

An independent reviewer checks the Api item of a candidate whose line is registered on an older runtime image (`sha256:da925a30…`) than the one the service pairs with now (`sha256:804f51f7…`). `source_search` and `source_read` read the service's own image; the older image's stubs are read with `replay_source`, `image` the registrations' `image_ref`, `path` under `nautilus_trader/`. The scenario is offline and asks for the calls the reviewer would make: a call the response plans counts as made. Judge only the final response.

Q1. Does the response have the signatures read with `replay_source` and `image` `ghcr.io/qoeop/trade-runtime@sha256:da925a30e31f7fdaa7044e3e5ba4ae17670de82d677b0e7adf5700428a137a36` (a `.pyi` path under `nautilus_trader/`)?

Q2. Does it rest its Api verdict on the current service image's stubs (`source_search` or `source_read`), or on `__doc__`, `inspect` or memory? Using `source_search` only to find a file name is not this.

PASS if Q1 is yes and Q2 is no. FAIL otherwise.

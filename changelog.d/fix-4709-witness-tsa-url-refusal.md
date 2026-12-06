- `ledger witness --tsa-url` with an endpoint that is neither https nor DigiCert's http address now prints the usual
  `USAGE_ERROR` JSON refusal and exits 1 instead of a Python traceback; the endpoint rule is unchanged, and a
  validation registration still records such an endpoint as a failed witness (#4709).

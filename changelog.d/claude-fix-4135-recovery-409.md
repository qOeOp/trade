- The Paper daemon answers a refused resume (`PAPER_RECOVERY_UNAVAILABLE`: a sealed or user-stopped run, another run
  of the source running) with HTTP 409 instead of 503; 503 is kept for a ledger or Docker that does not answer
  (`LEDGER_UNAVAILABLE`, `RUNTIME_UNAVAILABLE`), so a client no longer retries a refusal that will never pass (#4135).

- `line history` no longer replays an invalid segment when the rerun would only repeat it. That is when its export
  (`export_sha256`), image digest and comparable configuration all equal those of its invalid run, and that run ran
  to its end and judged the strategy (audit findings, a recorded runtime failure, a runner refusal). Replays are
  deterministic, so it would fail the same way. The segment is listed under `skipped` with the reason
  `RERUN_UNCHANGED`, the invalid trial and the three values. It keeps its invalid run, so `line close` accepts it as
  before. A rerun still happens when any of the three differs, or when the invalid run did not settle (interrupted,
  a host failure, a capture refused for size, inputs changed during the replay) or never judged the strategy (a
  Docker client that did not start, a stage killed without reports). So environment and transient failures still
  recover. This narrows the 11-20 rerun rule (20261120-03). Before, every call replayed each invalid segment again.
  `line history --help` now names the `held` and `skipped` outputs (#4552).

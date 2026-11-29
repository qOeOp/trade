- product-doctor's probe and recheck trees are detached worktrees instead of `git archive` copies, so product code and
  tests that call git (source hygiene, the checkout checks) run there as in a checkout; a stopped command still
  removes them. A probe's verdict compares whole
  readings by digest, not the first 400 characters a row shows. `run` gives a `bash -c` or `zsh -c` script pipefail, so
  a pipe through `tail` no longer hides a failed command (a writer `head` or `grep -q` stops fails it too). `run`, `unexamined` and `probe --refutes` say in their help
  and refusal how identical output, not-examined rows and run-recorded claims are counted.

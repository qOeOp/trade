- A replay whose process is killed outright (SIGKILL, which Antigravity's Stop sends to the whole process group, or
  any signal `line history`'s worker threads cannot catch) no longer leaves its stage containers running and its
  trial with neither a capture nor a run. Each replay starts a small watch in a session of its own; when the replay's
  process ends without sealing, the watch stops the trial's containers by name and seals the capture as interrupted,
  so a research registration can be retried with `retry_of` and a closing history test reruns the segment without
  an orphaned container (#4559). A trial killed before its first process record is written stays as before.

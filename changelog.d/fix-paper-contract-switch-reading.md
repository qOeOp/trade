- The Runs page's Paper chart reads a contract's bars while that contract's stream has not answered, instead of saying
  "Waiting for the first <contract> bar". Picking another contract of a running run resumes the stream from the lines
  the page holds, and a long journal's first batch comes only once the daemon has read it whole (about 12 s for a
  209-contract pool after 2.5 days), so a run with thousands of bars read as if it had none (#4654).

- Paper (fix): the runner logs a running checkpoint deferral only once it has lasted 60 s without a published
  checkpoint, then once per reason, and says when publishing resumes; a deferral the next attempt clears no longer
  fills the Paper page's runner log with one identical line a minute (#5037).
